#!/usr/bin/env python3
"""Verify that P6-003 MIC close returns before deferred DMA drain."""
import argparse
import re
import sys
from pathlib import Path


class EvidenceError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def fields_for(line, event):
    marker = f"ASR_MIC {event} "
    pos = line.find(marker)
    require(pos >= 0, f"malformed {event} marker")
    out = {}
    for part in line[pos + len(marker):].split():
        require("=" in part, f"malformed {event} field {part!r}")
        key, value = part.split("=", 1)
        require(key and value and key not in out, f"duplicate/empty {event} field {key!r}")
        out[key] = value
    return out


def number(row, key, signed=False):
    value = row.get(key, "")
    pattern = r"-?[0-9]+" if signed else r"[0-9]+"
    require(re.fullmatch(pattern, value) is not None, f"{key} must be {'signed' if signed else 'unsigned'} decimal")
    return int(value)


def hex_number(row, key):
    value = row.get(key, "")
    require(re.fullmatch(r"0[xX][0-9a-fA-F]+", value) is not None, f"{key} must be hexadecimal")
    return int(value, 16)


def one(events, name):
    rows = events.get(name, [])
    require(len(rows) == 1, f"expected one ASR_MIC {name}, got {len(rows)}")
    return rows[0]


def parse_close(path):
    lines = [line.split() for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    require(len(lines) == 2, "close.tsv must contain exactly before_close and after_close")
    require(lines[0][0] == "before_close" and len(lines[0]) == 2, "first close.tsv row must be before_close <uptime_seconds>")
    require(lines[1][0] == "after_close" and len(lines[1]) == 2, "second close.tsv row must be after_close <uptime_seconds>")
    try:
        before, after = float(lines[0][1]), float(lines[1][1])
    except ValueError:
        raise EvidenceError("close.tsv timestamps must be numeric uptime seconds")
    require(0 <= before <= after, "close.tsv timestamps must not regress")
    require(after - before < 3.0, "file close did not return within the 3 second experiment bound")
    return before, after


def check_stop_trace(events, source_closed_ns, dma_stop_ns):
    stages = ("provider_terminate", "provider_drain", "halt_readback",
              "irq_sync", "callback_drain")
    expected = [(stage, edge) for stage in stages for edge in ("begin", "end")]
    seen = [(row.get("stage"), row.get("edge")) for row in events]
    require(seen == expected, f"unexpected deferred-stop stage sequence {seen}")
    times = [source_closed_ns]
    for row in events:
        require(number(row, "rc", signed=True) == 0,
                f"deferred-stop stage {row['stage']} did not succeed")
        times.append(number(row, "t_ns"))
    times.append(dma_stop_ns)
    require(times == sorted(times), "deferred-stop stage timestamps are out of order")


def verify(root, *, require_stop_trace=False):
    root = Path(root)
    lines = (root / "kernel.log").read_text(encoding="utf-8").splitlines()
    events = {}
    for line in lines:
        for event in ("CONFIG", "ARM", "START", "READER_CLOSED", "PERIOD", "SOURCE_CLOSED", "DMA_STOP", "STOP", "STOP_STAGE"):
            if f"ASR_MIC {event} " in line:
                events.setdefault(event, []).append(fields_for(line, event))
    config, arm, start = one(events, "CONFIG"), one(events, "ARM"), one(events, "START")
    reader_closed = one(events, "READER_CLOSED")
    source_closed, dma_stop, stop = one(events, "SOURCE_CLOSED"), one(events, "DMA_STOP"), one(events, "STOP")
    require(config.get("mode") == "CPU_ONLY" and config.get("source") == "mic" and
            config.get("route") == "es8388-s2mm-sg", "capture is not the expected real MIC S2MM path")
    require(number(config, "periods") == 224 and number(arm, "periods") == 224 and
            number(start, "periods") == 224, "capture was not armed for the 224-period live fixture")
    times = {name: number(row, "t_ns") for name, row in
             (("config", config), ("arm", arm), ("start", start), ("reader_closed", reader_closed),
              ("source_closed", source_closed), ("dma_stop", dma_stop), ("stop", stop))}
    require(0 < times["config"] <= times["arm"] <= times["start"] <= times["reader_closed"] <=
            times["source_closed"] <= times["dma_stop"] <= times["stop"],
            "CONFIG/ARM/START/READER_CLOSED/SOURCE_CLOSED/DMA_STOP/STOP chronology is invalid")
    require(number(stop, "safe") == 1 and number(stop, "result", signed=True) == 0,
            "STOP must prove successful safe cleanup with result=0")

    cr, sr = hex_number(dma_stop, "cr"), hex_number(dma_stop, "sr")
    require(number(dma_stop, "rc", signed=True) == 0 and number(dma_stop, "poll", signed=True) == 0,
            "DMA_STOP terminate/poll did not succeed")
    require(not (cr & (1 | 4)) and (sr & (1 | 8)) == (1 | 8) and not (sr & (0x770 | 0x7000)),
            "DMA_STOP lacks halted SG/no-error/no-pending-interrupt readback")
    if require_stop_trace or "STOP_STAGE" in events:
        check_stop_trace(events.get("STOP_STAGE", []), times["source_closed"], times["dma_stop"])

    periods = events.get("PERIOD", [])
    seqs = []
    period_times = []
    for row in periods:
        seq = number(row, "seq")
        require(number(row, "valid") == 1 and number(row, "bytes") == 16384,
                f"period {seq} is not a valid full period")
        t = number(row, "t_ns")
        require(times["start"] <= t <= times["dma_stop"], f"period callback {seq} occurred after DMA_STOP or outside capture")
        seqs.append(seq)
        period_times.append(t)
    require(len(seqs) == 224, "finite drain must complete all 224 actual periods")
    require(len(seqs) == len(set(seqs)) and sorted(seqs) == list(range(224)),
            "completed period callbacks must be unique and cover sequences 0 through 223")
    require(any(t > times["reader_closed"] for t in period_times),
            "no HP1 period callback was observed after userspace closed the reader")
    last_open = number(source_closed, "last_open_ns")
    require(times["start"] < last_open <= times["source_closed"],
            "SOURCE_CLOSED lacks a valid last-open physical-source bound")

    before, after = parse_close(root / "close.tsv")
    require((times["reader_closed"] / 1e9) >= before - 1.0 and
            (times["reader_closed"] / 1e9) <= after + 1.0,
            "READER_CLOSED timestamp is inconsistent with the userspace close interval")

    maps_before = [x.rstrip() for x in (root / "maps-before.txt").read_text(encoding="utf-8").splitlines() if "dma-coherent" in x.split()]
    maps_after = [x.rstrip() for x in (root / "maps-after.txt").read_text(encoding="utf-8").splitlines() if "dma-coherent" in x.split()]
    require(maps_before, "maps-before.txt contains no dma-coherent mappings")
    require(maps_before == maps_after, "dma-coherent vmalloc mappings did not return exactly to baseline")

    state = (root / "state.txt").read_text(encoding="utf-8").splitlines()
    require(set(state) == {"module_held_after_close=1", "module_present=0", "device_present=0"},
            "state.txt must prove module held after close and eventual module/device absence")
    digest = (root / "module.sha256").read_text(encoding="utf-8").split()
    require(digest and re.fullmatch(r"[0-9a-fA-F]{64}", digest[0]) is not None,
            "module.sha256 must contain the tested module SHA-256")

    return f"PASS: MIC_CLOSE_DRAIN periods={len(seqs)} close_s={after-before:.3f} maps_restored=1 module_absent=1"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence_dir", help="directory containing kernel.log and close/resource evidence")
    parser.add_argument("--require-stop-trace", action="store_true",
                        help="require the ordered stop-stage markers emitted by instrumented builds")
    args = parser.parse_args()
    try:
        print(verify(args.evidence_dir, require_stop_trace=args.require_stop_trace))
    except (EvidenceError, OSError) as exc:
        print(f"FAIL: MIC_CLOSE_DRAIN {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
