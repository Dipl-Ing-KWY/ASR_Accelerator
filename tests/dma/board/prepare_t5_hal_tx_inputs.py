#!/usr/bin/env python3
"""Reconstruct HAL matrices from hash-locked P1-006 W8 input packets."""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EXPECTED_MANIFEST = "d4afa7c038084c2c2b71b955e566345b5a9cbb35e16668cfb4b65be5bdc4dbde"
ORACLE = ROOT / "reports/P4-003/20261129-throughput-t5-20261128T235649Z/raw/t5_panel_oracle.py"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_asset(path: Path, expected: dict, ledger_hashes: dict) -> bytes:
    data = path.read_bytes()
    relative = path.relative_to(expected["root"]).as_posix()
    metadata = expected["manifest"]["generated_files"].get(relative)
    if not metadata or metadata.get("bytes") != len(data) or metadata.get("sha256") != sha(data):
        raise ValueError(f"P1-006 manifest mismatch: {relative}")
    frozen_key = str(path.resolve())
    if ledger_hashes.get(frozen_key) != sha(data):
        raise ValueError(f"T0a independent ledger mismatch: {relative}")
    return data


def matrix_inputs(root: Path, node: str, ledger_hashes: dict, manifest: dict):
    schedule_path = root / node / "schedule.json"
    packets_path = root / node / "input_packets.bin"
    output_path = root / node / "output_packets.bin"
    context = {"root": root, "manifest": manifest}
    schedule = json.loads(verify_asset(schedule_path, context, ledger_hashes))
    packets = verify_asset(packets_path, context, ledger_hashes)
    verify_asset(output_path, context, ledger_hashes)
    m, k, n = (schedule["gemm"][key] for key in ("m", "k", "n"))
    a, b = bytearray(m * k), bytearray(k * n)
    a_seen, b_seen = bytearray(m * k), bytearray(k * n)
    za_values = set()
    for work in schedule["works"]:
        start, end = work["tx_slot_offset"], work["tx_slot_offset"] + work["input_bytes"]
        packet = packets[start:end]
        if len(packet) != work["input_bytes"] or len(packet) < 8:
            raise ValueError(f"{node} work {work['work_id']}: invalid frozen packet extent")
        za_values.add(packet[0])
        if any(packet[1:8]):
            raise ValueError(f"{node} work {work['work_id']}: PARAM reserved bytes are nonzero")
        for segment in work["segments"][1:]:
            role = segment["role"]
            k0 = segment["k0"]
            dims = segment["valid_dims"]
            if role == "A":
                rows, width = dims
                if rows != work["m_valid"]:
                    raise ValueError(f"{node} work {work['work_id']}: A extent mismatch")
                for r in range(rows):
                    src = segment["byte_offset"] + r * width
                    dst = (work["m0"] + r) * k + k0
                    for col in range(width):
                        value = packet[src + col]
                        if a_seen[dst + col] and a[dst + col] != value:
                            raise ValueError(f"{node}: repeated A tile differs across N works")
                        a[dst + col], a_seen[dst + col] = value, 1
            elif role == "B":
                height, cols = dims
                if cols != work["n_valid"]:
                    raise ValueError(f"{node} work {work['work_id']}: B extent mismatch")
                for r in range(height):
                    src = segment["byte_offset"] + r * cols
                    dst = (k0 + r) * n + work["n0"]
                    for col in range(cols):
                        value = packet[src + col]
                        if b_seen[dst + col] and b[dst + col] != value:
                            raise ValueError(f"{node}: repeated B tile differs across M works")
                        b[dst + col], b_seen[dst + col] = value, 1
            else:
                raise ValueError(f"{node} work {work['work_id']}: unexpected segment role {role}")
    if len(za_values) != 1 or not all(a_seen) or not all(b_seen):
        raise ValueError(f"{node}: packet inputs do not cover one complete A/B matrix and Za")
    return bytes(a), bytes(b), next(iter(za_values))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True,
                        help="frozen T0a input/GOLDEN ledger.json")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--oracle", type=Path, default=ORACLE,
                        help="independent frozen T5 panel oracle script")
    args = parser.parse_args()
    try:
        root = args.bundle.resolve()
        manifest_path = root / "manifest.json"
        manifest_bytes = manifest_path.read_bytes()
        manifest_sha = sha(manifest_bytes)
        if manifest_sha != EXPECTED_MANIFEST:
            raise ValueError(f"P1-006 manifest SHA-256 mismatch: {manifest_sha}")
        manifest = json.loads(manifest_bytes)
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        ledger_hashes = baseline["inputs_and_golden_sha256"]
        args.out.mkdir(parents=True, exist_ok=False)
        source = {"p1": matrix_inputs(root, "p1", ledger_hashes, manifest),
                  "p2": matrix_inputs(root, "p2", ledger_hashes, manifest)}
        for node, (a, b, za) in source.items():
            (args.out / f"{node}.a.bin").write_bytes(a)
            (args.out / f"{node}.b.bin").write_bytes(b)
            (args.out / f"{node}.za.txt").write_text(f"{za}\n", encoding="ascii")
        oracle_dir = args.out / "oracle"
        command = [sys.executable, str(args.oracle.resolve()), "--bundle", str(root), "--baseline",
                   str(args.baseline.resolve()), "--out", str(oracle_dir)]
        result = subprocess.run(command, capture_output=True, text=True)
        (args.out / "oracle-command.log").write_text(
            "$ " + " ".join(command) + "\n" + result.stdout + result.stderr,
            encoding="utf-8")
        if result.returncode:
            raise ValueError(f"independent frozen T5 oracle failed; see {args.out / 'oracle-command.log'}")
        ledger = json.loads((oracle_dir / "ledger.json").read_text(encoding="utf-8"))
        if (ledger["input_sha256"], ledger["golden_sha256"], ledger["tx_bytes"], ledger["rx_bytes"]) != (
                "ccfe2b85f94f8248a55e5154ba9cef44398d4ecc7c253c47509f2848e10c5132",
                "ccee74d3d9602aa19ad8ab93e8d9a5aae26aa00b1383a71a09da26738a6db487",
                1278336, 49152):
            raise ValueError("fresh P1-006-derived panel oracle differs from frozen expected ledger")
        meta = {"p1_006_manifest_sha256": manifest_sha,
                "t0a_ledger_sha256": sha(args.baseline.read_bytes()),
                "frozen_panel_oracle": {key: ledger[key] for key in
                                         ("input_sha256", "golden_sha256", "tx_bytes", "rx_bytes",
                                          "fill_count", "hit_count")},
                "oracle_command": command}
        (args.out / "reference-identity.json").write_text(json.dumps(meta, indent=2) + "\n",
                                                          encoding="utf-8")
        print(json.dumps(meta, indent=2))
        return 0
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
