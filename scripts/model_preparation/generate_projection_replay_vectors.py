#!/usr/bin/env python3
"""Validate a P1-006 bundle and emit the fixed P4-005 first-work replay image."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERIFY = ROOT / "scripts/verification/run_p1_006_reference.py"
LEGACY_FW = "p4_005_projection_replay_v1.bin"
ARRAY16_FW = "navigator_16x16_projection_replay_v1.bin"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--python", default=sys.executable, help="Python executable with P1-006 dependencies")
    parser.add_argument("--array16-validation", type=Path, help="independent 16x16 software verification result")
    args = parser.parse_args()
    bundle = args.bundle.resolve()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)

    validation = out / "p1_006_validation.json"
    array16 = args.array16_validation is not None
    validation_log = out / "p1_006_validation.log"
    if array16:
        validation.write_bytes(args.array16_validation.read_bytes())
        validation_log.write_text(f"Independent 16x16 check: {args.array16_validation}\n", encoding="utf-8")
    else:
        with validation_log.open("wb") as log:
            subprocess.run(
                [args.python, str(VERIFY), "--bundle", str(bundle), "--output", str(validation)],
                cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True,
            )
    verified = json.loads(validation.read_text(encoding="utf-8"))
    if verified.get("status") != "PASS":
        raise ValueError("independent P1-006 verification did not pass")

    manifest_path = bundle / "manifest.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    validation_manifest = verified.get("manifest_sha256")
    if array16 and (manifest.get("scope") != "opt_in_navigator_16x16_candidate" or
                    validation_manifest != sha256(manifest_bytes)):
        raise ValueError("16x16 validation must bind this candidate manifest")
    rx_bytes = 1024 if array16 else 256
    expected = {
        "out": (1, 1, 0, 77832 if array16 else 38920, rx_bytes),
        "ffn3": (2, 1, 0, 20488 if array16 else 10248, rx_bytes),
    }
    chunks = []
    records = []
    layout = {}
    cursor = 0
    for name in ("out", "ffn3"):
        block_id, shape_id, work_id, tx_len, rx_len = expected[name]
        candidate_name = f"p{block_id}" if array16 else name
        block = next((item for item in manifest["blocks"] if item["name"] == candidate_name), None)
        if block is None:
            raise ValueError(f"missing P1-006 block: {name}")
        if not array16 and block["input_packet_bytes"] != tx_len:
            raise ValueError(f"unexpected input packet size for {name}")
        directory = bundle / candidate_name
        if array16:
            for filename, key in (("schedule.json", "schedule_sha256"),
                                  ("input_packets.bin", "input_packets_sha256"),
                                  ("output_packets.bin", "output_packets_sha256")):
                if sha256((directory / filename).read_bytes()) != block[key]:
                    raise ValueError(f"unvalidated candidate contents: {candidate_name}/{filename}")
        schedule = json.loads((directory / "schedule.json").read_text(encoding="utf-8"))
        works = schedule.get("works", [])
        if not works or works[0].get("work_id") != work_id:
            raise ValueError(f"missing work zero for {name}")
        first = works[0]
        if (first.get("input_bytes"), first.get("output_bytes")) != (tx_len, rx_len):
            raise ValueError(f"work-zero dimensions mismatch for {name}")
        packet_file = (directory / "input_packets.bin").read_bytes()
        gold_file = (directory / "output_packets.bin").read_bytes()
        tx_off = first.get("tx_slot_offset")
        if not isinstance(tx_off, int) or tx_off < 0:
            raise ValueError(f"invalid TX slot for {name}")
        tx = packet_file[tx_off : tx_off + tx_len]
        gold_off = work_id * rx_len
        gold = gold_file[gold_off : gold_off + rx_len]
        if len(tx) != tx_len or len(gold) != rx_len:
            raise ValueError(f"truncated first-work vectors for {name}")
        chunks.extend((tx, gold))
        layout[f"{name}_tx_offset"] = cursor
        layout[f"{name}_golden_offset"] = cursor + tx_len
        cursor += tx_len + rx_len
        records.append(
            {
                "name": name,
                "block": block_id,
                "shape": shape_id,
                "work": work_id,
                "input_bytes": tx_len,
                "output_bytes": rx_len,
                "tx_sha256": sha256(tx),
                "golden_sha256": sha256(gold),
            }
        )

    image = b"".join(chunks)
    image_path = out / (ARRAY16_FW if array16 else LEGACY_FW)
    image_path.write_bytes(image)
    metadata = {
        "schema_version": 1,
        "deployable": False,
        "firmware": "asr/" + image_path.name,
        "firmware_bytes": len(image),
        "firmware_sha256": sha256(image),
        "manifest_sha256": sha256(manifest_bytes),
        "p1_006_validation_sha256": sha256(validation.read_bytes()),
        "vectors": records,
        "layout": layout,
    }
    (out / "projection_replay_vectors.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    header = [
        "/* Generated by generate_projection_replay_vectors.py; do not edit. */",
        "#ifndef ASR_PROJECTION_REPLAY_VECTORS_GENERATED_H",
        "#define ASR_PROJECTION_REPLAY_VECTORS_GENERATED_H",
        f'#define ASR_P4_REPLAY_FW_NAME "{metadata["firmware"]}"',
        f'#define ASR_P4_REPLAY_FW_SHA256 "{metadata["firmware_sha256"]}"',
        f'#define ASR_P4_REPLAY_MANIFEST_SHA256 "{metadata["manifest_sha256"]}"',
        f'#define ASR_P4_REPLAY_VALIDATION_SHA256 "{metadata["p1_006_validation_sha256"]}"',
        f'#define ASR_P4_OUT_TX_SHA256 "{records[0]["tx_sha256"]}"',
        f'#define ASR_P4_OUT_GOLD_SHA256 "{records[0]["golden_sha256"]}"',
        f'#define ASR_P4_FFN3_TX_SHA256 "{records[1]["tx_sha256"]}"',
        f'#define ASR_P4_FFN3_GOLD_SHA256 "{records[1]["golden_sha256"]}"',
        f'#define ASR_P4_OUT_TX_OFFSET {layout["out_tx_offset"]}u',
        f'#define ASR_P4_OUT_TX_BYTES {records[0]["input_bytes"]}u',
        f'#define ASR_P4_OUT_GOLD_OFFSET {layout["out_golden_offset"]}u',
        f'#define ASR_P4_OUT_GOLD_BYTES {rx_bytes}u',
        f'#define ASR_P4_FFN3_TX_OFFSET {layout["ffn3_tx_offset"]}u',
        f'#define ASR_P4_FFN3_TX_BYTES {records[1]["input_bytes"]}u',
        f'#define ASR_P4_FFN3_GOLD_OFFSET {layout["ffn3_golden_offset"]}u',
        f'#define ASR_P4_FFN3_GOLD_BYTES {rx_bytes}u',
        f'#define ASR_P4_REPLAY_FW_BYTES {len(image)}u',
        "#endif",
    ]
    (out / "asr_projection_replay_vectors_generated.h").write_text(
        "\n".join(header) + "\n", encoding="ascii", newline="\n"
    )
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
