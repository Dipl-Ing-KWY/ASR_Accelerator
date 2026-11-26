#!/usr/bin/env python3
"""Independently verify full 8x8 or 16x16 projection board logs.

The oracle is the locked P1-006 schedule and per-tile Golden stream. The
checker rebuilds the logical 32x192 aggregate from the schedule copy plan, so
the aggregate record is not checked against the unrelated concatenated-tile
digest. This script only reads files; it never accesses or controls a board.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BUNDLE = ROOT / "model/prepared/20261123-navigator-8x8-reference"
EXPECTED_BUNDLE_MANIFEST_SHA256 = "ad58e50dc22b4897a67967891cf25d81377b791c6397ebb6269431a634c075fd"
EXPECTED_16_MANIFEST_SHA256 = "d4afa7c038084c2c2b71b955e566345b5a9cbb35e16668cfb4b65be5bdc4dbde"
PROJECTIONS = {
    "out": {"block": 1, "input_bytes": 38920, "output_bytes": 256},
    "ffn3": {"block": 2, "input_bytes": 10248, "output_bytes": 256},
}
PROJECTIONS_16 = {
    "out": {"block": 1, "input_bytes": 77832, "output_bytes": 1024},
    "ffn3": {"block": 2, "input_bytes": 20488, "output_bytes": 1024},
}
PREFIX = "ASR_P6_002_FULL_REPLAY"
RUN = r"(?P<run>[A-Za-z0-9_-]{8,32})"
WORK_RE = re.compile(
    rf"^{PREFIX} {RUN} WORK projection=(?P<projection>out|ffn3) index=(?P<index>\d+) "
    r"block=(?P<block>\d+) shape=(?P<shape>\d+) work_id=(?P<work_id>\d+) "
    r"in=(?P<in_bytes>\d+) out=(?P<out_bytes>\d+) tx=(?P<tx>\d+) "
    r"rx=(?P<rx>\d+) m6=(?P<m6>\d+) golden=(?P<golden>\d+) "
    r"guards=(?P<guards>\d+) aggregate=(?P<aggregate>\d+) pass=(?P<pass>\d+)$"
)
AGG_RE = re.compile(
    rf"^{PREFIX} {RUN} AGGREGATE projection=(?P<projection>out|ffn3) works=(?P<works>\d+) "
    r"bytes=(?P<bytes>\d+) sha256=(?P<sha256>[0-9a-f]{64}) "
    r"golden_sha256=(?P<golden_sha256>[0-9a-f]{64}) golden=(?P<golden>\d+) pass=(?P<pass>\d+)$"
)
STOP_RE = re.compile(
    rf"^{PREFIX} {RUN} FINAL_STOP projection=(?P<projection>out|ffn3) works=(?P<works>\d+) "
    r"mm2s_halted=(?P<mm2s>\d+) s2mm_halted=(?P<s2mm>\d+) "
    r"callbacks_drained=(?P<callbacks>\d+) irq_drained=(?P<irq>\d+) "
    r"m6_reset=(?P<m6_reset>\d+) buffers_freed=(?P<buffers>\d+) "
    r"channels_released=(?P<channels>\d+) firmware_released=(?P<firmware>\d+) pass=(?P<pass>\d+)$"
)
PASS_RE = re.compile(rf"^{PREFIX} {RUN} PASS$")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def load_reference(bundle: Path, projection: str, array_side: int = 8) -> dict:
    config = (PROJECTIONS_16 if array_side == 16 else PROJECTIONS)[projection]
    count = 96 if array_side == 8 else 24
    tile_bytes = config["output_bytes"]
    manifest_path = bundle / "manifest.json"
    manifest_sha = EXPECTED_16_MANIFEST_SHA256 if array_side == 16 else EXPECTED_BUNDLE_MANIFEST_SHA256
    if sha256_file(manifest_path) != manifest_sha:
        raise ValueError("P1-006 bundle manifest hash mismatch")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("state") != "REFERENCE_READY" or manifest.get("deployable") is not False:
        raise ValueError("unexpected P1-006 reference bundle status")
    subdir = f"p{config['block']}" if array_side == 16 else projection
    schedule_name = f"{subdir}/schedule.json"
    golden_name = f"{subdir}/output_packets.bin"
    schedule_path, golden_path = bundle / schedule_name, bundle / golden_name
    files = manifest["generated_files" if array_side == 16 else "files"]
    for name, path in ((schedule_name, schedule_path), (golden_name, golden_path)):
        meta = files[name]
        if path.stat().st_size != meta["bytes"] or sha256_file(path) != meta["sha256"]:
            raise ValueError(f"{projection}: locked input identity mismatch for {name}")
    schedule_rows = json.loads(schedule_path.read_text(encoding="utf-8"))["works"]
    tiles = golden_path.read_bytes()
    if len(schedule_rows) != count or len(tiles) != count * tile_bytes:
        raise ValueError(f"{projection}: expected exactly {count} schedule rows and 24,576 Golden bytes")

    # Independently execute the documented row-copy mapping from each tile
    # into the row-major 32x192 output tensor.
    aggregate = bytearray(32 * 192 * 4)
    written = bytearray(len(aggregate))
    for work_id, row in enumerate(schedule_rows):
        if row.get("work_id") != work_id or row.get("output_bytes") != tile_bytes:
            raise ValueError(f"{projection}: schedule work IDs or tile lengths are invalid")
        if row.get("input_bytes") != config["input_bytes"]:
            raise ValueError(f"{projection}[{work_id}]: schedule input length is invalid")
        copies = row.get("copy_plan")
        if not isinstance(copies, list) or len(copies) != row.get("m_valid"):
            raise ValueError(f"{projection}[{work_id}]: copy plan row count mismatch")
        tile = tiles[work_id * tile_bytes:(work_id + 1) * tile_bytes]
        for local_row, copy in enumerate(copies):
            src = local_row * row["n_valid"] * 4
            dst = ((row["m0"] + local_row) * 192 + row["n0"]) * 4
            length = row["n_valid"] * 4
            if (copy.get("src"), copy.get("dst"), copy.get("length")) != (src, dst, length):
                raise ValueError(f"{projection}[{work_id}]: copy plan differs from the locked layout")
            if src < 0 or length <= 0 or src + length > len(tile) or dst < 0 or dst + length > len(aggregate):
                raise ValueError(f"{projection}[{work_id}]: copy range is invalid")
            if any(written[dst:dst + length]):
                raise ValueError(f"{projection}[{work_id}]: aggregate copy plan overlaps")
            aggregate[dst:dst + length] = tile[src:src + length]
            written[dst:dst + length] = b"\1" * length
    if not all(written):
        raise ValueError(f"{projection}: copy plan does not cover every aggregate byte")
    expected = bytes(aggregate)
    return {"schedule": schedule_rows, "aggregate": expected, "aggregate_sha256": sha256_bytes(expected)}


def verify_log(log: Path, projection: str, bundle: Path, array_side: int = 8) -> str:
    expected = load_reference(bundle, projection, array_side)
    config = (PROJECTIONS_16 if array_side == 16 else PROJECTIONS)[projection]
    count = len(expected["schedule"])
    works: list[int] = []
    aggregate = None
    stop = None
    success = None
    run_id = None
    lines = log.read_text(encoding="utf-8").splitlines()
    for line_no, line in enumerate(lines, 1):
        if not line.startswith(PREFIX + " "):
            if line.startswith("ASR_P") and any(token in line for token in ("FULL_REPLAY", "P6_002")):
                raise ValueError(f"line {line_no}: malformed or unexpected P6-002 record")
            continue
        match = WORK_RE.fullmatch(line)
        kind = "WORK"
        if not match:
            match = AGG_RE.fullmatch(line)
            kind = "AGGREGATE"
        if not match:
            match = STOP_RE.fullmatch(line)
            kind = "FINAL_STOP"
        if not match:
            match = PASS_RE.fullmatch(line)
            kind = "PASS"
        if not match:
            raise ValueError(f"line {line_no}: malformed P6-002 full replay record")
        values = match.groupdict()
        this_run = values.pop("run")
        if run_id is None:
            run_id = this_run
        if this_run != run_id:
            raise ValueError(f"line {line_no}: mixed run IDs")
        if kind == "WORK":
            if values["projection"] != projection:
                raise ValueError(f"line {line_no}: wrong projection")
            index = int(values["index"])
            if index != len(works):
                raise ValueError(f"line {line_no}: missing, duplicate, or reordered work index {index}")
            if index >= count:
                raise ValueError(f"line {line_no}: work index out of range")
            row = expected["schedule"][index]
            required = {
                "block": config["block"], "shape": 1, "work_id": row["work_id"],
                "in_bytes": config["input_bytes"], "out_bytes": config["output_bytes"],
                "tx": 1, "rx": 1, "m6": 1, "golden": 1, "guards": 1,
                "aggregate": 1, "pass": 1,
            }
            for key, value in required.items():
                if int(values[key]) != value:
                    raise ValueError(f"line {line_no}: {projection}[{index}] {key} mismatch")
            works.append(index)
        elif kind == "AGGREGATE":
            if aggregate is not None or values["projection"] != projection:
                raise ValueError(f"line {line_no}: duplicate or wrong-projection aggregate")
            if len(works) != count:
                raise ValueError(f"line {line_no}: aggregate arrived before all {count} work records")
            if (int(values["works"]) != count or int(values["bytes"]) != len(expected["aggregate"]) or
                    values["sha256"] != expected["aggregate_sha256"] or
                    values["golden_sha256"] != expected["aggregate_sha256"] or
                    values["golden"] != "1" or values["pass"] != "1"):
                raise ValueError(f"line {line_no}: aggregate count, hash, Golden, or status mismatch")
            aggregate = values
        elif kind == "FINAL_STOP":
            if stop is not None or values["projection"] != projection:
                raise ValueError(f"line {line_no}: duplicate or wrong-projection final stop")
            if aggregate is None:
                raise ValueError(f"line {line_no}: final stop arrived before aggregate validation")
            required = {"works": count, "mm2s": 1, "s2mm": 1, "callbacks": 1,
                        "irq": 1, "m6_reset": 1, "buffers": 1, "channels": 1,
                        "firmware": 1, "pass": 1}
            if any(int(values[k]) != v for k, v in required.items()):
                raise ValueError(f"line {line_no}: final stop did not prove complete safe cleanup")
            stop = values
        else:
            if success is not None or stop is None:
                raise ValueError(f"line {line_no}: duplicate PASS or PASS before final stop")
            success = True
    if run_id is None:
        raise ValueError("no P6-002 diagnostic records found")
    if works != list(range(count)):
        raise ValueError(f"expected all work indices 0..{count - 1} exactly once")
    if aggregate is None:
        raise ValueError("missing aggregate record")
    if stop is None:
        raise ValueError("missing safe FINAL_STOP record")
    if success is None:
        raise ValueError("missing terminal PASS record")
    return run_id


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-log", type=Path, required=True)
    parser.add_argument("--ffn3-log", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, default=BUNDLE)
    parser.add_argument("--array-side", type=int, choices=(8, 16), default=8)
    args = parser.parse_args()
    try:
        out_run = verify_log(args.out_log, "out", args.bundle, args.array_side)
        ffn3_run = verify_log(args.ffn3_log, "ffn3", args.bundle, args.array_side)
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    works = 96 if args.array_side == 8 else 24
    print(f"PASS: P6-002 full replay out={out_run}, ffn3={ffn3_run}; {works} works each, canonical Golden hashes and safe stops verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
