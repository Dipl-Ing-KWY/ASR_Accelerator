#!/usr/bin/env python3
"""Validate P1-006 and emit immutable full-work vectors for PS PL replay."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERIFY = ROOT / "scripts/verification/run_p1_006_reference.py"
BLOCKS = (("out", 1, 1, 38920, 32, 2432, 192),
          ("ffn3", 2, 1, 10248, 32, 640, 192))
WORK_COUNT = 96
TILE_BYTES = 256
AGGREGATE_BYTES = 32 * 192 * 4


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def generate_array16(candidate: Path, validation_path: Path, out: Path) -> None:
    """Generate the full 48-work diagnostic from the independently replayed 16x16 candidate."""
    out.mkdir(parents=True, exist_ok=False)
    manifest_path = candidate / "manifest.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    require(manifest.get("scope") == "opt_in_navigator_16x16_candidate" and
            manifest.get("state") == "REFERENCE_READY" and manifest.get("deployable") is False,
            "candidate is not the frozen non-deployable 16x16 reference")

    validation_bytes = validation_path.read_bytes()
    validation = json.loads(validation_bytes)
    require(validation.get("task_id") == "P4-006" and validation.get("status") == "PASS" and
            validation.get("deployable") is False,
            "independent P4-006 software replay did not PASS")
    require(validation.get("manifest_sha256") == sha(manifest_bytes),
            "independent replay is for another candidate manifest")

    control_path = candidate / "control_profile.json"
    control_bytes = control_path.read_bytes()
    control = json.loads(control_bytes)
    require(control.get("deployable") is False, "M6 profile must remain non-deployable")
    profile_rows = {(row.get("block_id"), row.get("shape_id"), row.get("work_id")): row
                    for row in control.get("works", [])}
    require(len(profile_rows) == 48, "16x16 M6 profile must contain exactly 48 works")

    report_blocks = validation.get("software", {})
    records = {"out": [], "ffn3": []}
    chunks = []
    meta_blocks = []
    for name, block_id, shape_id, packet_bytes, k in (
            ("p1", 1, 1, 77832, 2432), ("p2", 2, 1, 20488, 640)):
        report_name = "out" if name == "p1" else "ffn3"
        block = next((item for item in manifest.get("blocks", [])
                      if item.get("name") == name), None)
        require(block is not None and block.get("work_count") == 24 and
                block.get("projection_id") == block_id,
                f"candidate manifest has an invalid {name} block")
        report_block = report_blocks.get(report_name, {})
        require(report_block.get("status") == "PASS" and report_block.get("work_count") == 24 and
                report_block.get("tx_packet_bytes_each") == packet_bytes and
                report_block.get("rx_golden_bytes_each") == 1024,
                f"independent replay did not validate all {report_name} work packets")

        directory = candidate / name
        schedule_path = directory / "schedule.json"
        tx_path = directory / "input_packets.bin"
        gold_path = directory / "output_packets.bin"
        schedule_bytes, tx_stream, gold_stream = (p.read_bytes() for p in
                                                   (schedule_path, tx_path, gold_path))
        declared = manifest.get("generated_files", {})
        for rel, payload in ((f"{name}/schedule.json", schedule_bytes),
                             (f"{name}/input_packets.bin", tx_stream),
                             (f"{name}/output_packets.bin", gold_stream)):
            file_record = declared.get(rel, {})
            require(file_record.get("sha256") == sha(payload) and file_record.get("bytes") == len(payload),
                    f"candidate file identity mismatch: {rel}")
        require(block.get("schedule_sha256") == sha(schedule_bytes) and
                block.get("input_packets_sha256") == sha(tx_stream) and
                block.get("output_packets_sha256") == sha(gold_stream),
                f"manifest block hashes do not bind {name} data")

        schedule = json.loads(schedule_bytes)
        require(schedule.get("gemm") == {"m": 32, "k": k, "n": 192} and
                schedule.get("tile") == {"m": 16, "k": 64, "n": 16} and
                schedule.get("axis_bytes") == 8,
                f"{name} schedule shape/tile/AXIS profile mismatch")
        works = schedule.get("works", [])
        require(len(works) == 24 and len(gold_stream) == 24 * 1024,
                f"{name} schedule or golden stream must contain 24 tiles")

        aggregate = bytearray(AGGREGATE_BYTES)
        written = bytearray(AGGREGATE_BYTES)
        for work_id, work in enumerate(works):
            require(work.get("work_id") == work_id and work.get("input_bytes") == packet_bytes and
                    work.get("output_bytes") == 1024,
                    f"{name} work {work_id} identity/length mismatch")
            control_row = profile_rows.get((block_id, shape_id, work_id))
            require(control_row is not None and
                    (control_row.get("expect_in_bytes"), control_row.get("expect_out_bytes"),
                     control_row.get("m0"), control_row.get("n0"), control_row.get("m_valid"),
                     control_row.get("n_valid"), control_row.get("k_total")) ==
                    (packet_bytes, 1024, work.get("m0"), work.get("n0"),
                     work.get("m_valid"), work.get("n_valid"), k),
                    f"{name} work {work_id} differs from M6 control profile")
            tx_offset, tx_slot_bytes = work.get("tx_slot_offset"), work.get("tx_slot_bytes")
            require(type(tx_offset) is int and type(tx_slot_bytes) is int and tx_offset >= 0 and
                    packet_bytes <= tx_slot_bytes and tx_offset + tx_slot_bytes <= len(tx_stream),
                    f"{name} work {work_id} TX slot range invalid")
            tx = tx_stream[tx_offset:tx_offset + packet_bytes]
            golden = gold_stream[work_id * 1024:(work_id + 1) * 1024]
            require(len(tx) == packet_bytes and len(golden) == 1024,
                    f"{name} work {work_id} packet is truncated")

            copy_plan = work.get("copy_plan", [])
            require(len(copy_plan) == work.get("m_valid") == 16,
                    f"{name} work {work_id} copy plan row count mismatch")
            for local_row, copy in enumerate(copy_plan):
                src, dst, length = copy.get("src"), copy.get("dst"), copy.get("length")
                expected_src = local_row * work["n_valid"] * 4
                expected_dst = ((work["m0"] + local_row) * 192 + work["n0"]) * 4
                expected_len = work["n_valid"] * 4
                require((src, dst, length) == (expected_src, expected_dst, expected_len) and
                        src >= 0 and length > 0 and src + length <= 1024 and
                        dst >= 0 and dst + length <= AGGREGATE_BYTES,
                        f"{name} work {work_id} copy plan mismatch")
                require(not any(written[dst:dst + length]),
                        f"{name} work {work_id} copy plan overlaps an earlier row")
                aggregate[dst:dst + length] = golden[src:src + length]
                written[dst:dst + length] = b"\1" * length
            require(work["m0"] + work["m_valid"] <= 32 and
                    work["n0"] + work["n_valid"] <= 192,
                    f"{name} work {work_id} coordinates exceed the logical output")

            tx_image_offset = sum(map(len, chunks))
            chunks.append(tx)
            golden_image_offset = sum(map(len, chunks))
            chunks.append(golden)
            records[report_name].append({
                "block": block_id, "shape": shape_id, "work": work_id,
                "input_bytes": packet_bytes, "output_bytes": 1024,
                "tx_offset": tx_image_offset, "golden_offset": golden_image_offset,
                "m0": work["m0"], "n0": work["n0"],
                "m_valid": work["m_valid"], "n_valid": work["n_valid"],
                "tx_sha256": sha(tx), "golden_sha256": sha(golden),
            })
        require(all(written), f"{name} copy plan does not cover its aggregate")
        aggregate_offset = sum(map(len, chunks))
        aggregate_bytes = bytes(aggregate)
        (out / f"{report_name}_aggregate_expected.bin").write_bytes(aggregate_bytes)
        chunks.append(aggregate_bytes)
        meta_blocks.append({
            "name": report_name, "block": block_id, "shape": shape_id,
            "work_count": 24, "input_bytes_per_work": packet_bytes,
            "output_bytes_per_work": 1024,
            "tx_stream_sha256": sha(tx_stream), "tile_stream_sha256": sha(gold_stream),
            "aggregate_offset": aggregate_offset, "aggregate_bytes": len(aggregate_bytes),
            "aggregate_sha256": sha(aggregate_bytes), "schedule_sha256": sha(schedule_bytes),
        })

    image = b"".join(chunks)
    firmware_name = "asr/navigator_16x16_projection_full_replay_v1.bin"
    image_path = out / "navigator_16x16_projection_full_replay_v1.bin"
    image_path.write_bytes(image)
    (out / "software_result.json").write_bytes(validation_bytes)
    (out / "control_profile.json").write_bytes(control_bytes)
    metadata = {
        "schema_version": 1, "deployable": False,
        "scope": "one_full_16x16_projection_diagnostic_per_module_invocation",
        "array_side": 16, "m_rows": 32, "n_cols": 192, "tile_bytes": 1024,
        "firmware": firmware_name, "firmware_bytes": len(image),
        "firmware_sha256": sha(image), "manifest_sha256": sha(manifest_bytes),
        "validation_sha256": sha(validation_bytes), "control_profile_sha256": sha(control_bytes),
        "generator_sha256": sha(Path(__file__).read_bytes()), "blocks": meta_blocks,
        "records": records,
    }
    (out / "projection_full_replay_vectors.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8", newline="\n")

    header = [
        "/* Generated by generate_projection_full_replay_vectors.py; do not edit. */",
        "#ifndef ASR_PROJECTION_FULL_REPLAY_VECTORS_GENERATED_H",
        "#define ASR_PROJECTION_FULL_REPLAY_VECTORS_GENERATED_H",
        f'#define ASR_P4_FULL_REPLAY_FW_NAME "{firmware_name}"',
        f'#define ASR_P4_FULL_REPLAY_FW_SHA256 "{metadata["firmware_sha256"]}"',
        f'#define ASR_P4_FULL_REPLAY_MANIFEST_SHA256 "{metadata["manifest_sha256"]}"',
        f'#define ASR_P4_FULL_REPLAY_VALIDATION_SHA256 "{metadata["validation_sha256"]}"',
        f'#define ASR_P4_FULL_REPLAY_CONTROL_PROFILE_SHA256 "{metadata["control_profile_sha256"]}"',
        f"#define ASR_P4_FULL_REPLAY_FW_BYTES {len(image)}u",
        "#define ASR_P4_FULL_ARRAY_SIDE 16u", "#define ASR_P4_FULL_M_ROWS 32u",
        "#define ASR_P4_FULL_N_COLS 192u", "#define ASR_P4_FULL_TILE_BYTES 1024u",
        "#define ASR_P4_FULL_OUT_K 2432u", "#define ASR_P4_FULL_FFN3_K 640u",
    ]
    for block_meta in meta_blocks:
        prefix = "OUT" if block_meta["name"] == "out" else "FFN3"
        for field, suffix in (("aggregate_offset", "AGGREGATE_OFFSET"),
                              ("aggregate_bytes", "AGGREGATE_BYTES")):
            header.append(f"#define ASR_P4_FULL_{prefix}_{suffix} {block_meta[field]}u")
        header.append(f'#define ASR_P4_FULL_{prefix}_AGGREGATE_SHA256 "{block_meta["aggregate_sha256"]}"')
    for name in ("out", "ffn3"):
        prefix = "OUT" if name == "out" else "FFN3"
        header.append(f"#define ASR_P4_FULL_{prefix}_WORK_COUNT {len(records[name])}u")
        header.append(f"static const struct asr_full_replay_record asr_p4_full_{name}_records[] = {{")
        for record in records[name]:
            header.append("    {%du, %du, %du, %du, %du, %du, %du, %du, %du, %du, %du}," % (
                record["block"], record["shape"], record["work"], record["input_bytes"],
                record["output_bytes"], record["tx_offset"], record["golden_offset"],
                record["m0"], record["n0"], record["m_valid"], record["n_valid"]))
        header.extend(["};", ""])
    header.extend(["#endif", ""])
    (out / "asr_projection_full_replay_vectors_generated.h").write_text(
        "\n".join(header), encoding="ascii", newline="\n")
    print(json.dumps({key: metadata[key] for key in
                      ("scope", "firmware_bytes", "firmware_sha256", "manifest_sha256",
                       "validation_sha256", "generator_sha256", "blocks")}, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--array16", action="store_true",
                        help="generate a 16x16 diagnostic from a P4-006 software replay")
    parser.add_argument("--candidate-dir", type=Path,
                        help="16x16 candidate directory (with --array16)")
    parser.add_argument("--validation", type=Path,
                        help="independent P4-006 software_result.json (with --array16)")
    parser.add_argument("--bundle", type=Path, help="frozen P1-006 bundle for legacy 8x8 mode")
    parser.add_argument("--control-profile", type=Path,
                        help="M6 control profile for legacy 8x8 mode")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--python", default=sys.executable,
                        help="Python executable with P1-006 validation dependencies")
    args = parser.parse_args()
    out = args.output_dir.resolve()
    if args.array16:
        if args.candidate_dir is None or args.validation is None:
            parser.error("--array16 requires --candidate-dir and --validation")
        if args.bundle is not None or args.control_profile is not None:
            parser.error("--array16 cannot be combined with --bundle/--control-profile")
        generate_array16(args.candidate_dir.resolve(), args.validation.resolve(), out)
        return
    if args.candidate_dir is not None or args.validation is not None:
        parser.error("--candidate-dir/--validation require --array16")
    if args.bundle is None or args.control_profile is None:
        parser.error("legacy 8x8 mode requires --bundle and --control-profile")
    bundle = args.bundle.resolve()
    out.mkdir(parents=True, exist_ok=False)

    validation = out / "p1_006_validation.json"
    with (out / "p1_006_validation.log").open("wb") as log:
        subprocess.run([args.python, str(VERIFY), "--bundle", str(bundle), "--output", str(validation)],
                       cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    validation_bytes = validation.read_bytes()
    validation_record = json.loads(validation_bytes)
    require(validation_record.get("status") == "PASS", "independent P1-006 validation failed")

    manifest_path = bundle / "manifest.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    require(manifest.get("state") == "REFERENCE_READY" and manifest.get("deployable") is False,
            "bundle is not the frozen non-deployable P1-006 reference")
    require(validation_record.get("manifest_sha256") == sha(manifest_bytes),
            "validation result is for another P1-006 manifest")
    blocks = {block.get("name"): block for block in manifest.get("blocks", [])}
    declared_files = manifest.get("files", {})
    control_profile_path = args.control_profile.resolve()
    control_profile_bytes = control_profile_path.read_bytes()
    control_profile = json.loads(control_profile_bytes)
    require(control_profile.get("deployable") is False and
            control_profile.get("projection_bundle_sha256") == sha(manifest_bytes),
            "M6 control profile does not bind this P1-006 bundle")
    control_works = {(row.get("block_id"), row.get("shape_id"), row.get("work_id")): row
                     for row in control_profile.get("works", [])}
    require(len(control_works) == 2 * WORK_COUNT,
            "M6 control profile must contain exactly 192 works")
    records = {name: [] for name, *_ in BLOCKS}
    chunks = []
    meta_blocks = []

    for name, block_id, shape_id, packet_bytes, rows, k, cols in BLOCKS:
        block = blocks.get(name)
        require(block is not None, f"missing P1-006 block {name}")
        require(block.get("work_count") == WORK_COUNT and
                block.get("input_packet_bytes") == packet_bytes,
                f"unexpected {name} work count or packet length")
        require(block.get("staging", {}).get("logical_output_bytes") == AGGREGATE_BYTES,
                f"unexpected {name} aggregate length")
        directory = bundle / name
        schedule_path = directory / "schedule.json"
        tx_path = directory / "input_packets.bin"
        gold_path = directory / "output_packets.bin"
        schedule_bytes, tx_stream, gold_stream = (p.read_bytes() for p in
                                                   (schedule_path, tx_path, gold_path))
        for rel, payload in ((f"{name}/schedule.json", schedule_bytes),
                             (f"{name}/input_packets.bin", tx_stream),
                             (f"{name}/output_packets.bin", gold_stream)):
            declared = declared_files.get(rel, {})
            require(declared.get("sha256") == sha(payload) and declared.get("bytes") == len(payload),
                    f"P1-006 file identity mismatch: {rel}")
        schedule = json.loads(schedule_bytes)
        require(schedule.get("gemm") == {"m": rows, "k": k, "n": cols},
                f"{name} schedule GEMM mismatch")
        work_rows = schedule.get("works", [])
        require(len(work_rows) == WORK_COUNT, f"{name} schedule must contain 96 works")
        require(len(gold_stream) == WORK_COUNT * TILE_BYTES,
                f"{name} output packet stream length mismatch")

        aggregate = bytearray(AGGREGATE_BYTES)
        written = bytearray(AGGREGATE_BYTES)
        for expected_id, work in enumerate(work_rows):
            work_id = work.get("work_id")
            require(type(work_id) is int and work_id == expected_id,
                    f"{name} work IDs must be contiguous from 0 through 95")
            input_bytes, output_bytes = work.get("input_bytes"), work.get("output_bytes")
            require(input_bytes == packet_bytes and output_bytes == TILE_BYTES,
                    f"{name} work {work_id} descriptor length mismatch")
            profile_row = control_works.get((block_id, shape_id, work_id))
            require(profile_row is not None and
                    (profile_row.get("expect_in_bytes"), profile_row.get("expect_out_bytes"),
                     profile_row.get("m0"), profile_row.get("n0"),
                     profile_row.get("m_valid"), profile_row.get("n_valid"),
                     profile_row.get("k_total")) ==
                    (input_bytes, output_bytes, work.get("m0"), work.get("n0"),
                     work.get("m_valid"), work.get("n_valid"), k),
                    f"{name} work {work_id} differs from the generated M6 control table")
            tx_offset, tx_slot_bytes = work.get("tx_slot_offset"), work.get("tx_slot_bytes")
            require(type(tx_offset) is int and type(tx_slot_bytes) is int and
                    tx_offset >= 0 and input_bytes <= tx_slot_bytes and
                    tx_offset + tx_slot_bytes <= len(tx_stream),
                    f"{name} work {work_id} TX slot range invalid")
            tile_offset = work_id * TILE_BYTES
            tx = tx_stream[tx_offset:tx_offset + input_bytes]
            golden = gold_stream[tile_offset:tile_offset + TILE_BYTES]
            require(len(tx) == input_bytes and len(golden) == TILE_BYTES,
                    f"{name} work {work_id} vector truncated")
            copy_plan = work.get("copy_plan", [])
            require(len(copy_plan) == work.get("m_valid"),
                    f"{name} work {work_id} copy plan row count mismatch")
            for local_row, copy in enumerate(copy_plan):
                src, dst, length = copy.get("src"), copy.get("dst"), copy.get("length")
                expected_src = local_row * work["n_valid"] * 4
                expected_dst = ((work["m0"] + local_row) * cols + work["n0"]) * 4
                expected_len = work["n_valid"] * 4
                require((src, dst, length) == (expected_src, expected_dst, expected_len),
                        f"{name} work {work_id} copy plan mismatch")
                require(src >= 0 and length > 0 and src + length <= TILE_BYTES and
                        dst >= 0 and dst + length <= AGGREGATE_BYTES,
                        f"{name} work {work_id} copy range invalid")
                require(not any(written[dst:dst + length]),
                        f"{name} work {work_id} copy plan overlaps prior rows")
                aggregate[dst:dst + length] = golden[src:src + length]
                written[dst:dst + length] = b"\1" * length
            require(work.get("m0", -1) + work.get("m_valid", 0) <= rows and
                    work.get("n0", -1) + work.get("n_valid", 0) <= cols,
                    f"{name} work {work_id} coordinates outside aggregate")
            tx_offset_in_image = sum(map(len, chunks))
            chunks.append(tx)
            golden_offset_in_image = sum(map(len, chunks))
            chunks.append(golden)
            records[name].append({
                "block": block_id, "shape": shape_id, "work": work_id,
                "input_bytes": input_bytes, "output_bytes": output_bytes,
                "tx_offset": tx_offset_in_image, "golden_offset": golden_offset_in_image,
                "m0": work["m0"], "n0": work["n0"],
                "m_valid": work["m_valid"], "n_valid": work["n_valid"],
                "tx_sha256": sha(tx), "golden_sha256": sha(golden),
            })
        require(all(written), f"{name} copy plan does not cover the full aggregate")
        output_manifest = declared_files[f"{name}/output_packets.bin"]
        require(sha(gold_stream) == output_manifest["sha256"], f"{name} full output stream hash mismatch")
        aggregate_offset = sum(map(len, chunks))
        aggregate_bytes = bytes(aggregate)
        (out / f"{name}_aggregate_expected.bin").write_bytes(aggregate_bytes)
        chunks.append(aggregate_bytes)
        meta_blocks.append({
            "name": name, "block": block_id, "shape": shape_id,
            "work_count": WORK_COUNT, "input_bytes_per_work": packet_bytes,
            "output_bytes_per_work": TILE_BYTES,
            "tx_stream_sha256": sha(tx_stream), "tile_stream_sha256": sha(gold_stream),
            "aggregate_offset": aggregate_offset, "aggregate_bytes": len(aggregate_bytes),
            "aggregate_sha256": sha(aggregate_bytes),
            "schedule_sha256": sha(schedule_bytes),
        })

    image = b"".join(chunks)
    image_path = out / "p4_005_projection_full_replay_v1.bin"
    image_path.write_bytes(image)
    metadata = {
        "schema_version": 1, "deployable": False,
        "scope": "one_full_projection_diagnostic_per_module_invocation",
        "firmware": "asr/p4_005_projection_full_replay_v1.bin",
        "firmware_bytes": len(image), "firmware_sha256": sha(image),
        "manifest_sha256": sha(manifest_bytes),
        "validation_sha256": sha(validation_bytes),
        "control_profile_sha256": sha(control_profile_bytes),
        "generator_sha256": sha(Path(__file__).read_bytes()),
        "blocks": meta_blocks, "records": records,
    }
    (out / "projection_full_replay_vectors.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8", newline="\n")

    header = [
        "/* Generated by generate_projection_full_replay_vectors.py; do not edit. */",
        "#ifndef ASR_PROJECTION_FULL_REPLAY_VECTORS_GENERATED_H",
        "#define ASR_PROJECTION_FULL_REPLAY_VECTORS_GENERATED_H",
        '#define ASR_P4_FULL_REPLAY_FW_NAME "asr/p4_005_projection_full_replay_v1.bin"',
        f'#define ASR_P4_FULL_REPLAY_FW_SHA256 "{metadata["firmware_sha256"]}"',
        f'#define ASR_P4_FULL_REPLAY_MANIFEST_SHA256 "{metadata["manifest_sha256"]}"',
        f'#define ASR_P4_FULL_REPLAY_VALIDATION_SHA256 "{metadata["validation_sha256"]}"',
        f'#define ASR_P4_FULL_REPLAY_CONTROL_PROFILE_SHA256 "{metadata["control_profile_sha256"]}"',
        f"#define ASR_P4_FULL_REPLAY_FW_BYTES {len(image)}u",
        "#define ASR_P4_FULL_ARRAY_SIDE 8u", "#define ASR_P4_FULL_M_ROWS 32u",
        "#define ASR_P4_FULL_N_COLS 192u", "#define ASR_P4_FULL_TILE_BYTES 256u",
        "#define ASR_P4_FULL_OUT_K 2432u", "#define ASR_P4_FULL_FFN3_K 640u",
    ]
    for block_meta in meta_blocks:
        prefix = "OUT" if block_meta["name"] == "out" else "FFN3"
        for field, suffix in (("aggregate_offset", "AGGREGATE_OFFSET"),
                              ("aggregate_bytes", "AGGREGATE_BYTES")):
            header.append(f"#define ASR_P4_FULL_{prefix}_{suffix} {block_meta[field]}u")
        header.append(f'#define ASR_P4_FULL_{prefix}_AGGREGATE_SHA256 "{block_meta["aggregate_sha256"]}"')
    for name, *_ in BLOCKS:
        prefix = "OUT" if name == "out" else "FFN3"
        header.append(f"#define ASR_P4_FULL_{prefix}_WORK_COUNT {len(records[name])}u")
        header.append(f"static const struct asr_full_replay_record asr_p4_full_{name}_records[] = {{")
        for record in records[name]:
            header.append("    {%du, %du, %du, %du, %du, %du, %du, %du, %du, %du, %du}," % (
                record["block"], record["shape"], record["work"],
                record["input_bytes"], record["output_bytes"],
                record["tx_offset"], record["golden_offset"], record["m0"], record["n0"],
                record["m_valid"], record["n_valid"]))
        header.extend(["};", ""])
    header.extend(["#endif", ""])
    (out / "asr_projection_full_replay_vectors_generated.h").write_text(
        "\n".join(header), encoding="ascii", newline="\n")
    print(json.dumps({key: metadata[key] for key in
                      ("scope", "firmware_bytes", "firmware_sha256", "manifest_sha256",
                       "validation_sha256", "generator_sha256", "blocks")}, indent=2))


if __name__ == "__main__":
    main()
