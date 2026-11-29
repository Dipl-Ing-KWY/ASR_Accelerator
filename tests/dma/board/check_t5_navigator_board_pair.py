#!/usr/bin/env python3
"""Read-only host checker for paired T3-overlap and T5 panel-cache board runs.

The checker derives tile Golden and row-major aggregate bytes from the locked
P1-006 16x16 schedule. It validates board-side per-work RX lengths, the three
completion indicators, result/guard claims, aggregate digest and safe stop.
Board logs do not contain a raw RX payload dump; per-work byte equality is
therefore the board diagnostic's golden assertion, while the aggregate digest
is independently checked against the software schedule oracle.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
from pathlib import Path


EXPECTED_16_MANIFEST_SHA256 = "d4afa7c038084c2c2b71b955e566345b5a9cbb35e16668cfb4b65be5bdc4dbde"
PREFIX = "ASR_P6_002_FULL_REPLAY"
PROFILES = {
    "overlap-out": {"mode": "overlap", "projection": "out", "block": 1, "input": 77832},
    "overlap-ffn3": {"mode": "overlap", "projection": "ffn3", "block": 2, "input": 20488},
    "panel-out": {"mode": "panel", "projection": "out", "block": 1, "input": 77832},
    "panel-ffn3": {"mode": "panel", "projection": "ffn3", "block": 2, "input": 20488},
}
IDENTITIES = {
    "overlap": {"fixture": "f6001000", "ip": "4d365359", "abi": "80000001", "build": "f6000010", "config": "f6000310"},
    "panel": {"fixture": "f6051000", "ip": "4d365359", "abi": "80000002", "build": "f6050001", "config": "f6050301"},
}
WORK_LINE = re.compile(
    rf"^{PREFIX} (?P<run>[A-Za-z0-9_-]{{1,64}}) WORK projection=(?P<projection>out|ffn3) "
    r"index=(?P<index>\d+) block=(?P<block>\d+) shape=(?P<shape>\d+) work_id=(?P<work_id>\d+) "
    r"in=(?P<input>\d+) out=(?P<output>\d+) "
    r"tx=(?P<tx>\d+) rx=(?P<rx>\d+) m6=(?P<m6>\d+) golden=(?P<golden>\d+) "
    r"guards=(?P<guards>\d+) aggregate=(?P<aggregate>\d+) pass=(?P<pass>\d+)$"
)
WORK_COMPLETE = re.compile(r"WORK_COMPLETE (?P<fields>.*)$")
COMPLETE = re.compile(r" COMPLETE (?P<fields>.*)$")
AGG = re.compile(
    rf"^{PREFIX} (?P<run>[A-Za-z0-9_-]{{1,64}}) AGGREGATE projection=(?P<projection>out|ffn3) "
    r"works=(?P<works>\d+) bytes=(?P<bytes>\d+) sha256=(?P<sha>[0-9a-f]{64}) "
    r"golden_sha256=(?P<golden_sha>[0-9a-f]{64}) golden=(?P<golden>\d+) pass=(?P<pass>\d+)$"
)
STOP = re.compile(
    rf"^{PREFIX} (?P<run>[A-Za-z0-9_-]{{1,64}}) FINAL_STOP projection=(?P<projection>out|ffn3) "
    r"works=(?P<works>\d+) mm2s_halted=(?P<mm2s>\d+) s2mm_halted=(?P<s2mm>\d+) "
    r"callbacks_drained=(?P<callbacks>\d+) irq_drained=(?P<irq>\d+) m6_reset=(?P<m6_reset>\d+) "
    r"buffers_freed=(?P<buffers>\d+) channels_released=(?P<channels>\d+) "
    r"firmware_released=(?P<firmware>\d+) pass=(?P<pass>\d+)$"
)
PASS = re.compile(rf"^{PREFIX} (?P<run>[A-Za-z0-9_-]{{1,64}}) PASS$")
IDENTITY = re.compile(r"IDENTITY fixture=(\w+) ip=(\w+) abi=(\w+) build=(\w+) config=(\w+) reset_state=1$")
TABLE = re.compile(r"projection=(out|ffn3) index=(\d+) block=(\d+) shape=(\d+) work=(\d+) cache_cmd=(\d+) job_last=(\d+) m0=(\d+) n0=(\d+) in=(\d+) out=(\d+) pass=(\d+)$")
JOB_GEN = re.compile(r"JOB_GEN job_id=(\d+) value=([0-9a-f]{16}) lo=([0-9a-f]{8}) hi=([0-9a-f]{8}) writes=1 readback=1 pass=1$")
RESET_JOB_GEN = re.compile(r"RESET_JOB_GEN lo=([0-9a-f]{8}) hi=([0-9a-f]{8})$")
M6_CYCLES = re.compile(r"M6_CYCLES tag=(\d+) cycles=(\d+) complete_ns=(\d+) lo=([0-9a-f]{8}) hi=([0-9a-f]{8})$")
BOOT_ID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
LIFECYCLE_STATES = ("initial", "overlap-before", "overlap-after", "panel-before", "panel-after", "restored")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fields(line: str) -> dict[str, str]:
    return dict(re.findall(r"([a-z][a-z0-9_]*)=([^ ]+)", line))


def parse_sha256sum(path: Path) -> dict[str, str]:
    rows = {}
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        m = re.fullmatch(r"([0-9a-f]{64})\s+\*?(.+)", line)
        if not m:
            raise ValueError(f"{path}:{line_no}: malformed sha256sum line")
        name = Path(m.group(2)).name
        if name in rows:
            raise ValueError(f"{path}:{line_no}: duplicate filename in sha256sum")
        rows[name] = m.group(1)
    return rows


def verify_package_sums(path: Path, package: Path) -> None:
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        m = re.fullmatch(r"([0-9a-f]{64})\s+\*?(.+)", line)
        if not m:
            raise ValueError(f"{path}:{line_no}: malformed package SHA256SUMS line")
        rel = Path(m.group(2))
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError(f"{path}:{line_no}: package checksum path escapes package")
        if sha((package / rel).read_bytes()) != m.group(1):
            raise ValueError(f"package SHA256SUMS mismatch: {package / rel}")


def verify_package_hashes(campaign: Path, t3_kit: Path | None, t5_package: Path | None) -> dict:
    expected_files = {
        "overlap.image.sha256", "overlap.software.sha256",
        "panel.image.sha256", "panel.software.sha256",
    }
    present = {name for name in expected_files if (campaign / name).is_file()}
    if not present:
        if t3_kit or t5_package:
            return {"status": "NOT_RUN", "reason": "campaign has no image/software checksum records"}
        return {"status": "NOT_PROVIDED", "reason": "synthetic fixtures do not include board package checksum records"}
    if present != expected_files or not t3_kit or not t5_package:
        raise ValueError("real campaign hash evidence requires all four sha256sum records plus --t3-kit and --t5-package")
    t3_manifest = json.loads((t3_kit / "manifest.json").read_text(encoding="utf-8-sig"))
    t5_manifest = json.loads((t5_package / "manifest.json").read_text(encoding="utf-8-sig"))
    t3_files, t5_files = t3_manifest["files"], t5_manifest["files"]
    if t5_manifest.get("deployable") is not False or t5_manifest.get("board_status") != "NOT_RUN" or t5_manifest.get("candidate_userid") != "0xF6051000":
        raise ValueError("T5 delta package manifest does not identify the expected non-deployable fixture")
    pairs = {
        "overlap.image.sha256": {"asr-t3-overlap16.bin": t3_files["overlap16.bin"]},
        "overlap.software.sha256": {"array16.dtbo": t3_files["array16.dtbo"],
                                     "asr_projection_full_replay.ko": t3_files["asr_projection_full_replay.ko"]},
        "panel.image.sha256": {"asr-t5-panel16.bin": t5_files["panel16.bin"]},
        "panel.software.sha256": {"panel16.dtbo": t5_files["panel16.dtbo"],
                                  "asr_projection_full_replay.ko": t5_files["asr_projection_full_replay.ko"]},
    }
    for filename, expected in pairs.items():
        observed = parse_sha256sum(campaign / filename)
        if observed != expected:
            raise ValueError(f"{filename}: loaded image or software package identity differs from bundle manifest")
    verify_package_sums(t3_kit / "SHA256SUMS", t3_kit)
    verify_package_sums(t5_package / "SHA256SUMS", t5_package)
    return {"status": "PASS", "verified_records": sorted(present),
            "t3_manifest": str((t3_kit / "manifest.json").resolve()),
            "t5_manifest": str((t5_package / "manifest.json").resolve())}


def load_reference(bundle: Path, projection: str) -> dict:
    """Rebuild the expected 32x192 output using only schedule copy-plan rows."""
    manifest_path = bundle / "manifest.json"
    if sha(manifest_path.read_bytes()) != EXPECTED_16_MANIFEST_SHA256:
        raise ValueError(f"16x16 source manifest hash mismatch: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("state") != "REFERENCE_READY" or manifest.get("deployable") is not False:
        raise ValueError("source 16x16 bundle is not REFERENCE_READY/deployable=false")
    block = 1 if projection == "out" else 2
    prefix = f"p{block}/"
    generated = manifest["generated_files"]
    schedule_name, golden_name = prefix + "schedule.json", prefix + "output_packets.bin"
    schedule_path, golden_path = bundle / schedule_name, bundle / golden_name
    for name, path in ((schedule_name, schedule_path), (golden_name, golden_path)):
        meta = generated[name]
        data = path.read_bytes()
        if len(data) != meta["bytes"] or sha(data) != meta["sha256"]:
            raise ValueError(f"locked source file identity mismatch: {path}")
    rows = json.loads(schedule_path.read_text(encoding="utf-8"))["works"]
    tiles = golden_path.read_bytes()
    expected_k, expected_slices = (2432, 38) if projection == "out" else (640, 10)
    gemm = json.loads(schedule_path.read_text(encoding="utf-8"))["gemm"]
    if (gemm.get("m"), gemm.get("n"), gemm.get("k")) != (32, 192, expected_k):
        raise ValueError(f"{projection}: source schedule GEMM dimensions differ from W8 contract")
    if len(rows) != 24 or len(tiles) != 24 * 1024:
        raise ValueError(f"{projection}: expected 24 tiles of 1024 bytes")
    result = bytearray(32 * 192 * 4)
    written = bytearray(len(result))
    for work_id, row in enumerate(rows):
        if (row["work_id"], row["output_bytes"], row["input_bytes"]) != (
            work_id, 1024, PROFILES[f"overlap-{projection}"]["input"]
        ):
            raise ValueError(f"{projection}[{work_id}]: fixed schedule ID/length mismatch")
        if row.get("slice_count") != expected_slices:
            raise ValueError(f"{projection}[{work_id}]: K-slice count differs from frozen W8 packet contract")
        if row.get("m0") != 16 * (work_id // 12) or row.get("n0") != 16 * (work_id % 12):
            raise ValueError(f"{projection}[{work_id}]: unexpected row-major work order")
        if (row.get("m_valid"), row.get("n_valid")) != (16, 16):
            raise ValueError(f"{projection}[{work_id}]: expected full 16x16 output tile")
        copies = row.get("copy_plan")
        if not isinstance(copies, list) or len(copies) != 16:
            raise ValueError(f"{projection}[{work_id}]: invalid copy plan")
        tile = tiles[work_id * 1024:(work_id + 1) * 1024]
        for local_row, copy in enumerate(copies):
            src = local_row * 64
            dst = ((row["m0"] + local_row) * 192 + row["n0"]) * 4
            if (copy.get("src"), copy.get("dst"), copy.get("length")) != (src, dst, 64):
                raise ValueError(f"{projection}[{work_id}]: copy plan differs from contract mapping")
            if any(written[dst:dst + 64]):
                raise ValueError(f"{projection}[{work_id}]: overlapping aggregate copy")
            result[dst:dst + 64] = tile[src:src + 64]
            written[dst:dst + 64] = b"\1" * 64
    if not all(written):
        raise ValueError(f"{projection}: schedule copy plan leaves aggregate holes")
    return {"rows": rows, "aggregate": bytes(result), "aggregate_sha256": sha(bytes(result))}


def parse_work_summary(line: str, expected: dict, index: int, profile: dict) -> dict:
    m = WORK_LINE.fullmatch(line)
    if not m:
        raise ValueError(f"malformed WORK record: {line}")
    v = m.groupdict()
    row = expected["rows"][index]
    fill = index in (0, 12)
    in_bytes = profile["input"] if profile["mode"] == "overlap" or fill else 8 + (row["slice_count"] * 1024)
    required = {
        "projection": profile["projection"], "index": index, "block": profile["block"],
        "shape": 1, "work_id": row["work_id"], "input": in_bytes, "output": 1024,
        "tx": 1, "rx": 1, "m6": 1, "golden": 1, "guards": 1,
        "aggregate": 1, "pass": 1,
    }
    for key, want in required.items():
        if (v[key] if key in ("projection",) else int(v[key])) != want:
            raise ValueError(f"{profile['projection']}[{index}] {key}: got {v[key]}, expected {want}")
    return v


def parse_timings(lines: list[str], run_id: str, input_lengths: dict[int, int]) -> dict:
    """Bind raw START/EVENT timestamps to work lengths already proven by completions."""
    starts: dict[int, int] = {}
    epochs: dict[int, str] = {}
    events: dict[int, dict[str, int]] = {}
    event_fields: dict[int, dict[str, dict[str, str]]] = {}
    for line in lines:
        words = line.split()
        if len(words) < 3 or words[:2] != [f"{PREFIX}_TRACE", run_id]:
            continue
        kind = words[2]
        if kind not in ("START", "EVENT"):
            continue
        values = fields(" ".join(words[3:]))
        try:
            tag = int(values["tag"])
            timestamp = int(values["ns"])
        except (KeyError, ValueError) as exc:
            raise ValueError(f"{run_id}: malformed {kind} timing record") from exc
        if tag not in input_lengths or timestamp <= 0:
            raise ValueError(f"{run_id}: timing tag outside completed-work set or invalid timestamp")
        if kind == "START":
            if tag in starts or values.get("status") != "00000001" or not values.get("epoch"):
                raise ValueError(f"{run_id}: duplicate or invalid START")
            starts[tag] = timestamp
            epochs[tag] = values["epoch"]
            continue
        event = values.get("kind")
        if event not in ("PL", "TX", "RX") or event in events.setdefault(tag, {}):
            raise ValueError(f"{run_id}: invalid or duplicate completion event")
        if values.get("epoch") != epochs.get(tag):
            raise ValueError(f"{run_id}[{tag}]: completion event belongs to another epoch or has no START")
        if event in ("TX", "RX"):
            if (values.get("valid"), values.get("result"), values.get("duplicate")) != ("1", "0", "0"):
                raise ValueError(f"{run_id}[{tag}]: DMA timing event reports failure")
        elif (values.get("irq"), values.get("status"), values.get("error"), values.get("out")) != (
            "00000001", "00000002", "00000000", "1024"
        ):
            raise ValueError(f"{run_id}[{tag}]: PL timing event status/output mismatch")
        if event == "PL" and values.get("in") != str(input_lengths[tag]):
            raise ValueError(f"{run_id}[{tag}]: PL IRQ length differs from validated per-work length")
        events[tag][event] = timestamp
        event_fields.setdefault(tag, {})[event] = values
    tags = set(input_lengths)
    if set(starts) != tags or set(events) != tags:
        raise ValueError(f"{run_id}: missing paired START/EVENT timing records")
    samples = []
    for tag in sorted(tags):
        row = events[tag]
        start = starts[tag]
        if set(row) != {"PL", "TX", "RX"} or min(row.values()) < start:
            raise ValueError(f"{run_id}[{tag}]: incomplete or non-monotonic completion timestamps")
        if event_fields[tag]["PL"].get("in") != str(input_lengths[tag]):
            raise ValueError(f"{run_id}[{tag}]: PL IRQ length is unbound")
        samples.append({"tag": tag, "input_bytes": input_lengths[tag], "start_ns": start,
                        "pl_irq_ns": row["PL"], "tx_completion_ns": row["TX"],
                        "rx_completion_ns": row["RX"],
                        "start_to_pl_irq_ns": row["PL"] - start,
                        "start_to_all_completions_ns": max(row.values()) - start})
    metrics = {key: {"sum_ns": sum(row[key] for row in samples),
                     "median_ns": statistics.median(row[key] for row in samples)}
               for key in ("start_to_pl_irq_ns", "start_to_all_completions_ns")}
    return {"work_count": len(samples), "samples": samples, "metrics": metrics}


def verify_lifecycle(campaign: Path) -> dict:
    """Validate runner state snapshots and automatic joint-idle restoration."""
    restore_path = campaign / "restore.result"
    if not restore_path.is_file() or restore_path.read_text(encoding="utf-8").strip() != "RESTORED_JOINT_IDLE":
        raise ValueError("actual campaign lacks restore.result=RESTORED_JOINT_IDLE")
    boot_ids = {}
    for state in LIFECYCLE_STATES:
        path = campaign / f"{state}.txt"
        if not path.is_file():
            raise ValueError(f"actual campaign is missing lifecycle snapshot {path.name}")
        ids = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if BOOT_ID.fullmatch(line.strip())]
        if len(ids) != 1:
            raise ValueError(f"{path.name}: expected exactly one UUID boot ID, found {len(ids)}")
        boot_ids[state] = ids[0].lower()
    if len(set(boot_ids.values())) != 1:
        raise ValueError("actual paired runs/restoration do not share one uninterrupted boot ID")
    return {"status": "PASS", "restore_result": "RESTORED_JOINT_IDLE", "boot_id": next(iter(boot_ids.values())),
            "states": {state: str((campaign / f"{state}.txt").resolve()) for state in LIFECYCLE_STATES}}


def verify_run(folder: Path, key: str, expected: dict, actual_package_mode: bool = False) -> dict:
    profile = PROFILES[key]
    label = ("T5_" if actual_package_mode else
             ("T3_" if profile["mode"] == "overlap" else "T5_")) + profile["mode"]
    expected_tag = f"{label}_{profile['projection']}"
    terminal = (folder / "terminal.log").read_text(encoding="utf-8").splitlines()
    full = (folder / "full.log").read_text(encoding="utf-8").splitlines()
    if any(re.search(r"\b(FAIL|QUARANTINE)\b", line) for line in terminal + full):
        raise ValueError(f"{key}: failure/quarantine marker in raw logs")

    identities, reset_states = [], []
    for line in full:
        if " IDENTITY " in line:
            m = IDENTITY.search(line)
            if not m:
                raise ValueError(f"{key}: malformed board identity record")
            identities.append(m.groups())
        if " RESET_STATE " in line:
            reset_states.append(fields(line))
    identity = IDENTITIES[profile["mode"]]
    if identities != [tuple(identity[k] for k in ("fixture", "ip", "abi", "build", "config"))]:
        raise ValueError(f"{key}: board identity mismatch: {identities}")
    expected_reset_rows = 2
    if len(reset_states) != expected_reset_rows:
        raise ValueError(f"{key}: expected {expected_reset_rows} M6 RESET_STATE records, found {len(reset_states)}")
    for reset in reset_states:
        if (reset.get("ip"), reset.get("abi"), reset.get("build"), reset.get("config")) != (
            identity["ip"], identity["abi"], identity["build"], identity["config"]
        ):
            raise ValueError(f"{key}: reset readback M6 identity mismatch")
        nonzero = {name: value for name, value in reset.items()
                   if name not in {"ip", "abi", "build", "config"} and int(value, 16) != 0}
        if nonzero:
            raise ValueError(f"{key}: RESET_STATE contains nonzero state: {nonzero}")

    summaries, full_summaries = [], []
    aggregates, stops, passes = [], [], []
    trace_work_complete, trace_complete = [], []
    table_records, job_gen_records, reset_job_gen_records, m6_cycle_records = [], [], [], []
    run_id = None
    for line in terminal:
        if line.startswith(PREFIX + " "):
            if " WORK " in line:
                summaries.append(line)
            elif " AGGREGATE " in line:
                aggregates.append(line)
            elif " FINAL_STOP " in line:
                stops.append(line)
            elif line.endswith(" PASS"):
                passes.append(line)
            else:
                raise ValueError(f"{key}: unexpected terminal record: {line}")
    for line in full:
        if line.startswith(PREFIX + " "):
            if " WORK " in line:
                full_summaries.append(line)
            if " AGGREGATE " in line:
                aggregates.append(line)
            elif " FINAL_STOP " in line:
                stops.append(line)
            elif line.endswith(" PASS"):
                passes.append(line)
        if " WORK_COMPLETE " in line:
            trace_work_complete.append(line)
        if " COMPLETE " in line:
            trace_complete.append(line)
        if " TABLE " in line:
            table_records.append(line)
        if " JOB_GEN " in line:
            job_gen_records.append(line)
        if " RESET_JOB_GEN " in line:
            reset_job_gen_records.append(line)
        if " M6_CYCLES " in line:
            m6_cycle_records.append(line)
    if len(summaries) != 24:
        raise ValueError(f"{key}: expected 24 terminal WORK records, found {len(summaries)}")
    if full_summaries != summaries:
        raise ValueError(f"{key}: full trace and terminal WORK summaries differ or are reordered")
    parsed = []
    for i, line in enumerate(summaries):
        if not line.startswith(f"{PREFIX} {expected_tag} "):
            raise ValueError(f"{key}: wrong/mixed run label")
        row = parse_work_summary(line, expected, i, profile)
        if run_id is None:
            run_id = row["run"]
        if row["run"] != run_id:
            raise ValueError(f"{key}: mixed run IDs")
        parsed.append(row)
    # Full trace must independently expose DMA, M6 and actual RX completion per work.
    if len(trace_work_complete) != 24 or len(trace_complete) != 24:
        raise ValueError(f"{key}: need 24 raw WORK_COMPLETE and 24 three-way COMPLETE records")
    if profile["mode"] == "panel":
        if (len(table_records), len(job_gen_records), len(reset_job_gen_records), len(m6_cycle_records)) != (24, 1, 2, 24):
            raise ValueError(f"{key}: T5 must provide 24 TABLE/M6_CYCLES records, one JOB_GEN and two reset-clear records")
        seen_fill = 0
        for i, line in enumerate(table_records):
            marker = re.search(r" TABLE (?P<values>.*)$", line)
            if not marker:
                raise ValueError(f"{key}[{i}]: malformed T5 TABLE record")
            m = TABLE.fullmatch(marker.group("values"))
            if not m:
                raise ValueError(f"{key}[{i}]: malformed T5 TABLE fields")
            proj, index, block, shape, work, cmd, last, m0, n0, in_bytes, out_bytes, passed = m.groups()
            row = expected["rows"][i]
            fill = i in (0, 12)
            want = (profile["projection"], i, profile["block"], 1, row["work_id"],
                    1 if fill else 2, 1 if i == 23 else 0, row["m0"], row["n0"],
                    int(parsed[i]["input"]), 1024, 1)
            got = (proj, int(index), int(block), int(shape), int(work), int(cmd), int(last),
                   int(m0), int(n0), int(in_bytes), int(out_bytes), int(passed))
            if got != want:
                raise ValueError(f"{key}[{i}]: T5 TABLE does not match the frozen row/action/packet contract")
            seen_fill += int(fill)
        gen = JOB_GEN.search(job_gen_records[0])
        reset_gens = [RESET_JOB_GEN.search(line) for line in reset_job_gen_records]
        if not gen or any(not item for item in reset_gens):
            raise ValueError(f"{key}: malformed T5 job generation evidence")
        job_id, value, lo, hi = gen.groups()
        if int(job_id) <= 0 or int(value, 16) == 0 or value != hi + lo:
            raise ValueError(f"{key}: T5 JOB_GEN is zero, inconsistent or unread back")
        if any(item.groups() != ("00000000", "00000000") for item in reset_gens):
            raise ValueError(f"{key}: T5 reset did not clear JOB_GEN")
        if seen_fill != 2:
            raise ValueError(f"{key}: expected exactly two FILL rows")
        cycles = []
        for i, line in enumerate(m6_cycle_records):
            m = M6_CYCLES.search(line)
            if not m:
                raise ValueError(f"{key}[{i}]: malformed/zero M6_CYCLES or unexpected work tag")
            tag, cycle_count, complete_ns, lo, hi = m.groups()
            cycle_count = int(cycle_count)
            if int(tag) != i + 1 or cycle_count <= 0 or int(complete_ns) <= 0 or cycle_count != ((int(hi, 16) << 32) | int(lo, 16)):
                raise ValueError(f"{key}[{i}]: M6_CYCLES tag/count/readback mismatch")
            cycles.append(cycle_count)
    else:
        if any((table_records, job_gen_records, reset_job_gen_records, m6_cycle_records)):
            raise ValueError(f"{key}: T3 overlap log must not carry T5-only TABLE/JOB_GEN/M6_CYCLES records")
        cycles = []
    for i, (line, row) in enumerate(zip(trace_work_complete, parsed)):
        v = fields(line)
        row_spec = expected["rows"][i]
        fill = i in (0, 12)
        in_bytes = profile["input"] if profile["mode"] == "overlap" or fill else 8 + row_spec["slice_count"] * 1024
        for name, want in {"projection": profile["projection"], "tag": i + 1, "work": i, "block": profile["block"],
                           "shape": 1, "in": in_bytes, "out": 1024, "actual": 1024,
                           "armed": 1, "start": 1, "tx": 1, "rx": 1, "m6": 1,
                           "golden": 1, "guards": 1, "pass": 1}.items():
            got = v.get(name)
            if got != str(want):
                raise ValueError(f"{key}[{i}] WORK_COMPLETE {name}: got {got}, expected {want}")
    timing_lengths = {i + 1: int(fields(line)["in"]) for i, line in enumerate(trace_work_complete)}
    timing = parse_timings(full, run_id, timing_lengths)
    for i, line in enumerate(trace_complete):
        v = fields(line)
        # Each matching completion reports real MM2S, S2MM, and M6 terminal state.
        if (v.get("tx_sr"), v.get("rx_sr"), v.get("actual"), v.get("irq"), v.get("irq_state"), v.get("status")) != (
            "00000002", "00000002", "1024", "00000001", "00000002", "00000002"
        ):
            raise ValueError(f"{key}[{i}] incomplete or errored DMA/M6 completion: {v}")
        if int(v.get("in", "-1")) != int(parsed[i]["input"]):
            raise ValueError(f"{key}[{i}] COMPLETE RX/TX byte count differs from profile")
        if (v.get("tag"), v.get("irq_tag"), v.get("out")) != (
            str(i + 1), f"{i + 1:08x}", "1024"
        ):
            raise ValueError(f"{key}[{i}] COMPLETE tag/output identity mismatch")

    if len(aggregates) != 2 or len(stops) != 2 or len(passes) != 2:
        raise ValueError(f"{key}: expected one matching terminal/full aggregate, stop and PASS")
    if aggregates[0] != aggregates[1] or stops[0] != stops[1] or passes[0] != passes[1]:
        raise ValueError(f"{key}: terminal and full summary records differ")
    agg = AGG.fullmatch(aggregates[0]); stop = STOP.fullmatch(stops[0]); ok = PASS.fullmatch(passes[0])
    if not agg or not stop or not ok:
        raise ValueError(f"{key}: malformed aggregate, stop or PASS record")
    a, s = agg.groupdict(), stop.groupdict()
    if a["run"] != run_id or s["run"] != run_id or ok.group("run") != run_id:
        raise ValueError(f"{key}: closing records use different run ID")
    ref = expected["aggregate_sha256"]
    if (a["projection"], int(a["works"]), int(a["bytes"]), a["sha"], a["golden_sha"], a["golden"], a["pass"]) != (
        profile["projection"], 24, 24576, ref, ref, "1", "1"
    ):
        raise ValueError(f"{key}: aggregate count/bytes/hash/GOLDEN mismatch")
    safe = {"works": 24, "mm2s": 1, "s2mm": 1, "callbacks": 1, "irq": 1,
            "m6_reset": 1, "buffers": 1, "channels": 1, "firmware": 1, "pass": 1}
    if s["projection"] != profile["projection"] or any(int(s[k]) != v for k, v in safe.items()):
        raise ValueError(f"{key}: FINAL_STOP missing safe stop/release evidence")
    return {"run_id": run_id, "work_count": 24, "aggregate_sha256": ref,
            "identity": identity, "fill_count": 0 if profile["mode"] == "overlap" else 2,
            "hit_count": 0 if profile["mode"] == "overlap" else 22,
            "tx_bytes": sum(int(w["input"]) for w in parsed), "rx_bytes": 24576,
            "m6_cycles": sum(cycles), "m6_cycles_per_work": cycles,
            "timing": timing}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--campaign-dir", type=Path, required=True,
                    help="contains overlap-out, overlap-ffn3, panel-out, panel-ffn3")
    ap.add_argument("--bundle", type=Path, required=True,
                    help="explicit locked P1-006 16x16 reference bundle; source schedule is never regenerated")
    ap.add_argument("--t3-kit", type=Path, help="optional T3 package manifest used to verify image/software sha256sum records")
    ap.add_argument("--t5-package", type=Path, help="optional T5 delta package manifest used to verify image/software sha256sum records")
    ap.add_argument("--result-json", type=Path, help="optional machine-readable result output")
    args = ap.parse_args()
    try:
        lifecycle_markers = {"restore.result", *(f"{state}.txt" for state in LIFECYCLE_STATES)}
        package_markers = {"overlap.image.sha256", "overlap.software.sha256",
                           "panel.image.sha256", "panel.software.sha256"}
        lifecycle_present = any((args.campaign_dir / name).exists() for name in lifecycle_markers)
        actual_package_mode = bool(args.t3_kit or args.t5_package) or any(
            (args.campaign_dir / name).exists() for name in package_markers
        )
        references = {p: load_reference(args.bundle, p) for p in ("out", "ffn3")}
        result = {key: verify_run(args.campaign_dir / key, key, references[spec["projection"]], actual_package_mode)
                  for key, spec in PROFILES.items()}
        t5_cycles = result["panel-out"]["m6_cycles"] + result["panel-ffn3"]["m6_cycles"]
        result["t5_m6_engineering_window"] = {"cycles": t5_cycles, "limit_cycles": 300000,
             "clock_hz": 100000000, "status": "PASS" if t5_cycles <= 300000 else "NOT_MET",
             "functional_status": "PASS", "timestamp_window_status": "REPORTED_DIAGNOSTIC",
             "arithmetic_golden_status": "PASS",
             "scope": "sum of physical per-work M6_CYCLES over OUT and FFN3; separate from wall-clock timestamp window and arithmetic Golden status"}
        result["package_hashes"] = verify_package_hashes(args.campaign_dir, args.t3_kit, args.t5_package)
        if actual_package_mode:
            result["restoration"] = verify_lifecycle(args.campaign_dir)
        elif lifecycle_present:
            raise ValueError("synthetic fixture must not mix partial actual-package lifecycle evidence")
        else:
            result["restoration"] = {"status": "NOT_PROVIDED",
                                      "reason": "synthetic host fixtures are kept separate from actual board lifecycle evidence"}
        result["timing_scope"] = {
            "status": "PASS", "clock_domain": "diagnostic Linux trace nanoseconds",
            "metrics": "per-work START to PL IRQ and START to the latest of PL/TX/RX completion",
            "dual_profile_sums_ns": {
                mode: {metric: sum(result[f"{mode}-{projection}"]["timing"]["metrics"][metric]["sum_ns"]
                                   for projection in ("out", "ffn3"))
                      for metric in ("start_to_pl_irq_ns", "start_to_all_completions_ns")}
                for mode in ("overlap", "panel")
            },
            "pair_sums_ns": {metric: sum(result[f"{mode}-{projection}"]["timing"]["metrics"][metric]["sum_ns"]
                                         for mode in ("overlap", "panel") for projection in ("out", "ffn3"))
                              for metric in ("start_to_pl_irq_ns", "start_to_all_completions_ns")},
            "separation": "raw diagnostic timestamps are independent of M6_CYCLES and aggregate arithmetic Golden checks"
        }
        result["source"] = {"bundle": str(args.bundle.resolve()), "manifest_sha256": EXPECTED_16_MANIFEST_SHA256,
                            "profile": "P1-006 16x16 schedule / Golden; aggregate independently rebuilt"}
        result["board_payload_scope"] = "raw RX bytes are not present in logs; actual byte count and three completions plus board golden flags are checked"
        if args.result_json:
            args.result_json.parent.mkdir(parents=True, exist_ok=True)
            args.result_json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    for key in PROFILES:
        item = result[key]
        print(f"PASS: {key} run={item['run_id']} works=24 tx={item['tx_bytes']} rx={item['rx_bytes']} "
              f"aggregate={item['aggregate_sha256']} fill={item['fill_count']} hit={item['hit_count']}")
    print("PASS: T3 overlap vs T5 panel pair; each work has TX/RX/M6 completion, RX length, Golden/guards, aggregate and FINAL_STOP")
    print(f"T5 M6_CYCLES: {t5_cycles}/300000 cycles @100MHz; engineering gate {result['t5_m6_engineering_window']['status']} (functional result retained regardless)")
    sums = result["timing_scope"]["dual_profile_sums_ns"]
    pair = result["timing_scope"]["pair_sums_ns"]
    print("Trace timing sums (diagnostic ns; START-to-PL / START-to-all): "
          f"overlap={sums['overlap']['start_to_pl_irq_ns']}/{sums['overlap']['start_to_all_completions_ns']} "
          f"panel={sums['panel']['start_to_pl_irq_ns']}/{sums['panel']['start_to_all_completions_ns']} "
          f"pair={pair['start_to_pl_irq_ns']}/{pair['start_to_all_completions_ns']} (not M6 cycles)")
    print(f"Package hashes: {result['package_hashes']['status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
