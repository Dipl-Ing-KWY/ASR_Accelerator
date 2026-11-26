#!/usr/bin/env python3
"""Independent oracle for a live MIC -> S2MM SG -> CPU_ONLY stdout trace.

Inputs are captured separately because dmesg, adapter diagnostics and stdout
have different transports. Their timestamps must all use CLOCK_MONOTONIC ns on
the Navigator. The recognizer's own monotonic_us remains process relative and
is checked only for internal ordering.
"""
import argparse
import json
import re
import sys
from pathlib import Path


class EvidenceError(Exception):
    pass


def fail(message):
    raise EvidenceError(message)


def parse_fields(line, prefix):
    if not line.startswith(prefix + " "):
        fail(f"unexpected marker: {line}")
    fields = {}
    for item in line[len(prefix) + 1:].split():
        if "=" not in item:
            fail(f"malformed marker field: {item}")
        key, value = item.split("=", 1)
        if not key or key in fields or not value:
            fail(f"duplicate/empty marker field: {key}")
        fields[key] = value
    return fields


def uint(fields, key):
    value = fields.get(key, "")
    if not re.fullmatch(r"[0-9]+", value):
        fail(f"{key} must be an unsigned decimal integer")
    return int(value)


def hexuint(fields, key):
    value = fields.get(key, "")
    if not re.fullmatch(r"0[xX][0-9a-fA-F]+", value):
        fail(f"{key} must be hexadecimal")
    return int(value, 16)


def read_markers(path, prefix):
    records = []
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        marker_at = line.find(prefix + " ")
        if marker_at < 0:
            continue  # dmesg/runner context is allowed around owned markers.
        line = line[marker_at:]
        head, _, rest = line.partition(" ")
        event, _, tail = rest.partition(" ")
        records.append((event, parse_fields(head + " " + tail, prefix)))
    return records


def read_field_lines(path, prefix):
    records = []
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        marker_at = line.find(prefix + " ")
        if marker_at < 0:
            continue
        records.append(parse_fields(line[marker_at:], prefix))
    return records


def exactly_one(records, event):
    matches = [fields for name, fields in records if name == event]
    if len(matches) != 1:
        fail(f"expected exactly one {event}, got {len(matches)}")
    return matches[0]


def check_kernel(path, expected_periods, period_samples):
    rows = read_markers(path, "ASR_MIC")
    config = exactly_one(rows, "CONFIG")
    arm = exactly_one(rows, "ARM")
    start = exactly_one(rows, "START")
    closed = exactly_one(rows, "SOURCE_CLOSED")
    dma_stop = exactly_one(rows, "DMA_STOP")
    stop = exactly_one(rows, "STOP")
    if config.get("mode") != "CPU_ONLY":
        fail("CONFIG must prove mode=CPU_ONLY")
    if config.get("source") != "mic" or config.get("route") != "es8388-s2mm-sg":
        fail("CONFIG must prove source=mic route=es8388-s2mm-sg")
    if uint(config, "periods") != expected_periods or uint(start, "periods") != expected_periods:
        fail("configured/started SG period count differs from requested count")
    if uint(config, "period_samples") != period_samples:
        fail("unexpected samples per SG period")
    epoch = uint(config, "epoch")
    if epoch == 0 or uint(start, "epoch") != epoch:
        fail("capture epoch missing, zero or inconsistent")
    t_config, t_arm, t_start = uint(config, "t_ns"), uint(arm, "t_ns"), uint(start, "t_ns")
    t_closed, t_stop = uint(closed, "t_ns"), uint(stop, "t_ns")
    t_dma_stop = uint(dma_stop, "t_ns")
    if not (0 < t_config <= t_arm <= t_start < t_closed <= t_dma_stop <= t_stop):
        fail("CONFIG/ARM/START/SOURCE_CLOSED/DMA_STOP/STOP chronology is invalid")
    if uint(arm, "periods") != expected_periods:
        fail("DMA was not armed with the full expected period count")
    arm_cr, arm_sr, tail = hexuint(arm, "cr"), hexuint(arm, "sr"), hexuint(arm, "tail")
    if not (arm_cr & 1) or (arm_cr & 4) or not (arm_cr & (1 << 13)) or (arm_cr >> 24) == 0:
        fail("S2MM was not armed in expected run/IRQ/delay state")
    if arm_sr & (1 | 2 | 0x770) or not (arm_sr & 8):
        fail("S2MM armed status is halted, idle, erroneous or not SG")
    if not (0 < tail < 0x40000000) or tail % 64:
        fail("S2MM tail descriptor is outside aligned HP1 descriptor range")
    stop_cr, stop_sr = hexuint(dma_stop, "cr"), hexuint(dma_stop, "sr")
    if (uint(dma_stop, "rc") != 0 or uint(dma_stop, "poll") != 0 or
            stop_cr & (1 | 4) or (stop_sr & (1 | 8)) != (1 | 8) or stop_sr & 0x770):
        fail("DMA_STOP lacks halted SG channel/no-error readback")
    last_open = uint(closed, "last_open_ns")
    if not (t_start < last_open <= t_closed):
        fail("SOURCE_CLOSED lacks a valid conservative physical-stop bound")
    if uint(stop, "safe") != 1 or uint(stop, "result") != 0:
        fail("STOP lacks successful safe-stop proof")

    periods = {}
    for event, fields in rows:
        if event != "PERIOD":
            continue
        seq = uint(fields, "seq")
        if seq in periods:
            fail(f"duplicate SG period seq={seq}")
        if seq >= expected_periods or uint(fields, "bytes") != period_samples * 4:
            fail(f"invalid SG period identity/length seq={seq}")
        if uint(fields, "valid") != 1:
            fail(f"SG period did not complete healthy seq={seq}")
        t = uint(fields, "t_ns")
        if not (t_start <= t <= t_dma_stop):
            fail(f"SG period outside capture interval seq={seq}")
        periods[seq] = t
    if sorted(periods) != list(range(expected_periods)):
        fail("SG completed-period sequence is incomplete or not zero-based")
    if any(periods[i] > periods[i + 1] for i in range(expected_periods - 1)):
        fail("SG period completion timestamps regress")
    return dict(epoch=epoch, start=t_start, closed=t_closed, last_open=last_open, stop=t_stop,
                periods=periods, samples=expected_periods * period_samples)


def check_ingest(path, capture, expected_periods, period_samples):
    rows = read_field_lines(path, "MIC_INGEST")
    by_seq = {}
    cumulative_out = []
    total_out = 0
    previous_output = 0
    for fields in rows:
        seq = uint(fields, "seq")
        if seq in by_seq:
            fail(f"duplicate MIC_INGEST seq={seq}")
        if seq >= expected_periods or uint(fields, "input_frames") != period_samples:
            fail(f"unexpected MIC_INGEST sequence/frames seq={seq}")
        if uint(fields, "epoch") != capture["epoch"]:
            fail("MIC_INGEST epoch mismatch")
        t = uint(fields, "t_ns")
        if t < capture["periods"][seq]:
            fail(f"MIC_INGEST precedes completed SG period seq={seq}")
        out_frames = uint(fields, "output_frames")
        cumulative_frames = uint(fields, "total_output_frames")
        if out_frames == 0 or cumulative_frames <= previous_output:
            fail(f"MIC_INGEST produced no frontend output seq={seq}")
        if cumulative_frames != previous_output + out_frames:
            fail(f"MIC_INGEST cumulative frontend count mismatch seq={seq}")
        total_out = cumulative_frames
        previous_output = cumulative_frames
        by_seq[seq] = (t, total_out)
        cumulative_out.append((seq, t, out_frames, total_out))
    if sorted(by_seq) != list(range(expected_periods)):
        fail("MIC_INGEST sequence is incomplete")
    if any(by_seq[i][0] > by_seq[i + 1][0] for i in range(expected_periods - 1)):
        fail("MIC_INGEST timestamps regress")
    eof_rows = read_field_lines(path, "MIC_EOF")
    if len(eof_rows) != 1:
        fail(f"expected exactly one MIC_EOF, got {len(eof_rows)}")
    eof = eof_rows[0]
    eof_time = uint(eof, "t_ns")
    if eof_time <= max(capture["stop"], by_seq[expected_periods - 1][0]):
        fail("MIC_EOF precedes final ingest or safe DMA stop")
    if uint(eof, "total_output_frames") != total_out + uint(eof, "flush_frames"):
        fail("MIC_EOF tail flush count is inconsistent")
    if uint(eof, "total_output_frames") != (capture["samples"] + 2) // 3:
        fail("MIC_EOF does not match the 48 kHz to 16 kHz sample count")
    if total_out == 0:
        fail("MIC_INGEST produced no frontend samples")
    return cumulative_out, uint(eof, "total_output_frames"), eof_time


def check_stdout(path, capture, ingest, final_samples, eof_time, require_live_partials):
    events = []
    for line_no, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        try:
            item = json.loads(raw)
        except json.JSONDecodeError as exc:
            fail(f"stdout line {line_no} is not JSON: {exc}")
        if not isinstance(item, dict):
            fail(f"stdout line {line_no} is not an object")
        if item.get("type") == "interrupted":
            fail("recognizer emitted interrupted")
        if item.get("type") not in ("partial", "final"):
            fail(f"unexpected recognizer event on line {line_no}")
        for key in ("epoch", "generation", "chunk", "samples", "last_sample_index",
                    "monotonic_us", "observed_ns", "text"):
            if key not in item:
                fail(f"stdout line {line_no} missing {key}")
        for key in ("epoch", "generation", "chunk", "samples", "monotonic_us", "observed_ns"):
            if isinstance(item[key], bool) or not isinstance(item[key], int) or item[key] < 0:
                fail(f"stdout line {line_no} invalid integer {key}")
        if item["epoch"] != capture["epoch"] or item["generation"] == 0:
            fail("recognizer epoch/generation invalid")
        if not isinstance(item["text"], str):
            fail(f"stdout line {line_no} text is not a string")
        if item["last_sample_index"] != item["samples"] - 1:
            fail(f"stdout line {line_no} last_sample_index does not match samples")
        events.append(item)
    partials = [e for e in events if e["type"] == "partial"]
    finals = [e for e in events if e["type"] == "final"]
    if len(finals) != 1:
        fail(f"expected exactly one final, got {len(finals)}")
    nonempty = [e for e in partials if e["text"]]
    during_capture = [e for e in nonempty
                      if capture["start"] < e["observed_ns"] < capture["last_open"]]
    changed = [(a, b) for a, b in zip(during_capture, during_capture[1:])
               if a["text"] != b["text"]]
    if require_live_partials and len(during_capture) < 2:
        fail("fewer than two nonempty partials")
    if require_live_partials and not changed:
        fail("no pair of partials has changed text")
    generation = events[0]["generation"]
    if any(e["generation"] != generation for e in events):
        fail("recognizer generation changed within one capture")
    if events[-1]["type"] != "final":
        fail("final event must be last on stdout")
    if any(a["samples"] > b["samples"] or
           a["monotonic_us"] >= b["monotonic_us"] or
           a["observed_ns"] >= b["observed_ns"] or
           (b["type"] == "partial" and a["chunk"] >= b["chunk"]) or
           (b["type"] == "final" and a["chunk"] > b["chunk"])
           for a, b in zip(events, events[1:])):
        fail("recognizer event order/timestamps regress")
    for event in nonempty:
        if event["observed_ns"] <= capture["start"]:
            fail("partial was delivered before capture START")
        if event["observed_ns"] >= eof_time:
            available_frames = final_samples
        else:
            committed = [row for row in ingest if row[1] <= event["observed_ns"]]
            if committed:
                last_seq, _, _, available_frames = max(committed, key=lambda row: row[0])
            else:
                last_seq, available_frames = -1, 0
            inflight_seq = last_seq + 1
            if (inflight_seq < len(ingest) and
                    capture["periods"][inflight_seq] <= event["observed_ns"]):
                available_frames = ingest[inflight_seq][3]
        if event["samples"] > available_frames:
            fail("partial sample watermark exceeds committed plus one in-flight MIC period")
    final = finals[0]
    if (require_live_partials and not final["text"]) or final["observed_ns"] <= max(capture["stop"], eof_time):
        fail("final text is empty or final was not delivered after safe physical stop")
    if final["samples"] != final_samples:
        fail("final sample count does not cover the complete MIC frontend stream")
    if final["samples"] > final_samples:
        fail("final sample watermark exceeds MIC frontend output")
    return len(partials), len(during_capture), len(changed)


def verify(kernel, ingest, stdout, periods, period_samples):
    capture = check_kernel(kernel, periods, period_samples)
    ingested, final_samples, eof_time = check_ingest(ingest, capture, periods, period_samples)
    partial_count, nonempty_count, changed_count = check_stdout(
        stdout, capture, ingested, final_samples, eof_time, periods > 2)
    return (f"PASS: MIC_LIVE_CPU_ONLY periods={periods} input_samples={capture['samples']} "
            f"partials={partial_count} nonempty={nonempty_count} changed_pairs={changed_count}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel-log", required=True)
    parser.add_argument("--ingest-log", required=True)
    parser.add_argument("--stdout-jsonl", required=True)
    parser.add_argument("--periods", required=True, type=int)
    parser.add_argument("--period-samples", type=int, default=4096)
    args = parser.parse_args()
    try:
        if args.periods <= 0 or args.period_samples <= 0:
            fail("period counts must be positive")
        print(verify(args.kernel_log, args.ingest_log, args.stdout_jsonl,
                     args.periods, args.period_samples))
        return 0
    except (EvidenceError, OSError) as exc:
        print(f"FAIL: MIC_LIVE_CPU_ONLY {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
