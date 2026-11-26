#!/usr/bin/env python3
"""Independently check the third real projection and replay it through M6/M7/M8."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import onnx
from onnx import numpy_helper

ROOT = Path(__file__).resolve().parents[2]
LEGACY = ROOT / "model/prepared/20261123-navigator-8x8-reference"
MODEL = ROOT / "model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/model.int8.onnx"
CANDIDATE = ROOT / "build/tests/third_projection_generator_run3"
NODE = "/feed_forward3/out_proj_1/MatMul_quant"
OLD_NODE = "/feed_forward3/out_proj/MatMul_quant"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def get_initializer(model, node_name):
    matches = [n for n in model.graph.node if n.name == node_name]
    if len(matches) != 1 or len(matches[0].input) < 2:
        raise ValueError(f"ONNX node not unique or missing B input: {node_name}")
    names = {x.name: x for x in model.graph.initializer}
    name = matches[0].input[1]
    if name not in names:
        raise ValueError(f"B is not a frozen ONNX initializer: {node_name} -> {name}")
    return name, numpy_helper.to_array(names[name])


def integer_oracle(a, za, b):
    if a.shape != (32, 640) or a.dtype != np.uint8:
        raise ValueError(f"A must be uint8[32,640], got {a.dtype}{a.shape}")
    if np.asarray(za).shape != () or np.asarray(za).dtype != np.uint8:
        raise ValueError("Za must be a uint8 scalar")
    if b.shape != (640, 192) or b.dtype != np.int8:
        raise ValueError(f"B must be int8[640,192], got {b.dtype}{b.shape}")
    return (a.astype(np.int64) - int(za)) @ b.astype(np.int64)


def decode_packet(packet: bytes, za: int, k_total: int):
    expected = 8 + ((k_total + 63) // 64) * (8 * 64 + 64 * 8)
    if len(packet) != expected:
        raise ValueError(f"packet length {len(packet)} != {expected}")
    if packet[:1] != bytes([za]) or packet[1:8] != b"\0" * 7:
        raise ValueError("PARAM bytes differ from dynamic Za plus seven zero pad bytes")
    k = 0
    a_slices, b_slices = [], []
    cursor = 8
    while k < k_total:
        av = np.frombuffer(packet[cursor:cursor + 512], dtype=np.uint8).reshape(8, 64)
        cursor += 512
        bv = np.frombuffer(packet[cursor:cursor + 512], dtype=np.int8).reshape(64, 8)
        cursor += 512
        a_slices.append(av)
        b_slices.append(bv)
        k += 64
    return a_slices, b_slices


def validate_schedule(schedule, packed, golden, a, za, b, y_oracle):
    if schedule["gemm"] != {"m": 32, "k": 640, "n": 192}:
        raise ValueError(f"candidate GEMM shape unexpected: {schedule['gemm']}")
    if schedule["tile"] != {"m": 8, "k": 64, "n": 8} or schedule.get("axis_bytes") != 8:
        raise ValueError("candidate must retain the frozen 8x8, K64, AXIS64 layout")
    works = schedule["works"]
    if len(works) != 96:
        raise ValueError(f"expected 96 packed work records, got {len(works)}")
    seen = set()
    expected_coords = [(m0, n0) for m0 in range(0, 32, 8) for n0 in range(0, 192, 8)]
    if [(w["m0"], w["n0"]) for w in works] != expected_coords:
        raise ValueError("work order must be row-major 8x8 tiles over [32,192]")
    if len(golden) != 96 * 256:
        raise ValueError(f"output Golden size must be 24576 bytes, got {len(golden)}")
    total_a, total_b = 0, 0
    for ordinal, work in enumerate(works):
        wid = work["work_id"]
        if wid in seen or wid != ordinal:
            raise ValueError("work IDs must be unique and table-ordered 0..95")
        seen.add(wid)
        m0, n0, mv, nv = (work[x] for x in ("m0", "n0", "m_valid", "n_valid"))
        if mv != 8 or nv != 8 or m0 % 8 or n0 % 8 or m0 + mv > 32 or n0 + nv > 192:
            raise ValueError(f"illegal work coordinates for {wid}")
        txoff, inbytes = work["tx_slot_offset"], work["input_bytes"]
        outoff, outbytes = ordinal * work["output_bytes"], work["output_bytes"]
        if inbytes != 10248 or outbytes != 256:
            raise ValueError(f"work {wid} has unexpected lengths {inbytes}/{outbytes}")
        if (txoff < 0 or txoff + inbytes > len(packed) or outoff < 0 or outoff + outbytes > len(golden)
                or txoff % 64 or work.get("tx_slot_bytes") != 10304):
            raise ValueError(f"work {wid} byte offsets exceed packed payloads")
        packet = packed[txoff:txoff + inbytes]
        if work.get("slice_count") != 10:
            raise ValueError(f"work {wid} must have ten K=64 slices")
        segs = work["segments"]
        if len(segs) != 21 or segs[0].get("role") != "PARAM" or segs[0].get("byte_offset") != 0:
            raise ValueError(f"work {wid} has unexpected packed segment table")
        for sid in range(10):
            aseg, bseg = segs[1 + 2 * sid], segs[2 + 2 * sid]
            if (aseg.get("role"), aseg.get("slice_id"), aseg.get("byte_offset"), aseg.get("k0")) != ("A", sid, 8 + 1024 * sid, 64 * sid):
                raise ValueError(f"work {wid} A segment {sid} offset/order mismatch")
            if (bseg.get("role"), bseg.get("slice_id"), bseg.get("byte_offset"), bseg.get("k0")) != ("B", sid, 520 + 1024 * sid, 64 * sid):
                raise ValueError(f"work {wid} B segment {sid} offset/order mismatch")
        a_slices, b_slices = decode_packet(packet, int(za), 640)
        for sid in range(10):
            k0 = sid * 64
            # Compare every valid physical byte against independent raw A and frozen ONNX B.
            if not np.array_equal(a_slices[sid], a[m0:m0 + 8, k0:k0 + 64]):
                raise ValueError(f"work {wid} A slice {sid} does not decode to raw capture")
            if not np.array_equal(b_slices[sid], b[k0:k0 + 64, n0:n0 + 8]):
                raise ValueError(f"work {wid} B slice {sid} does not decode to ONNX initializer")
        got = np.frombuffer(golden[outoff:outoff + outbytes], dtype="<i4").reshape(8, 8)
        expected = y_oracle[m0:m0 + 8, n0:n0 + 8].astype(np.int32)
        if not np.array_equal(got, expected):
            raise ValueError(f"work {wid} output Golden differs from independent int64 oracle")
        total_a += 1
        total_b += 10
    if len({(w["m0"], w["n0"]) for w in works}) != 96:
        raise ValueError("work table has duplicate tile coordinates")
    return {"works_decoded": total_a, "k_slices_decoded": total_b,
            "payload_bytes": len(packed), "golden_bytes": len(golden)}


def make_profile(candidate_schedule, legacy_bundle):
    profile = json.loads((ROOT / "configs/verification/m6_control_synthetic.json").read_text())
    profile["works"] = []
    for name, block_id, source in (("out", 1, legacy_bundle / "out/schedule.json"),
                                   ("ffn3", 2, legacy_bundle / "ffn3/schedule.json"),
                                   ("ffn3_next", 3, candidate_schedule)):
        schedule = json.loads(source.read_text())
        for w in schedule["works"]:
            profile["works"].append({
                "name": f"{name.upper()}_{w['work_id']}", "block_id": block_id,
                "shape_id": 1, "work_id": w["work_id"],
                "expect_in_bytes": w["input_bytes"], "expect_out_bytes": w["output_bytes"],
                "m0": w["m0"], "n0": w["n0"], "m_valid": w["m_valid"],
                "n_valid": w["n_valid"], "k_total": schedule["gemm"]["k"]})
    profile.pop("vectors", None)
    profile.pop("verification", None)
    profile.update(profile_id="third-projection-offline-candidate-v1", task_id="P4-007",
                   status="offline", purpose="M6/M7/M8 third projection candidate RTL verification",
                   deployable=False, projection_bundle_sha256=hashlib.sha256(
                       candidate_schedule.read_bytes()).hexdigest())
    profile["constants"].update(BUILD_ID=0xF6000007, CONFIG_ID=0xF6000307,
                                MAX_IN_PACKET_BYTES=max(w["expect_in_bytes"] for w in profile["works"]),
                                MAX_OUT_PACKET_BYTES=max(w["expect_out_bytes"] for w in profile["works"]))
    for key in ("BUILD_ID", "CONFIG_ID"):
        profile["registers"][key]["reset"] = profile["constants"][key]
    return profile


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--candidate-dir", type=Path, default=CANDIDATE)
    ap.add_argument("--legacy-bundle", type=Path, default=LEGACY)
    ap.add_argument("--model", type=Path, default=MODEL)
    ap.add_argument("--capture", type=Path, help="defaults to <candidate-dir>/capture.npz")
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--full", action="store_true", help="include all 96 third-projection work items in RTL replay")
    args = ap.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    runlog = []
    try:
        candidate = args.candidate_dir.resolve()
        capture_path = (args.capture or (candidate / "capture.npz")).resolve()
        schedule_path = candidate / "ffn3_next/schedule.json"
        packed_path = candidate / "ffn3_next/input_packets.bin"
        golden_path = candidate / "ffn3_next/output_packets.bin"
        manifest_path = candidate / "manifest.json"
        for p in (schedule_path, packed_path, golden_path, manifest_path, args.model, capture_path,
                  args.legacy_bundle / "out/schedule.json", args.legacy_bundle / "ffn3/schedule.json"):
            if not p.is_file():
                raise FileNotFoundError(p)
        manifest = json.loads(manifest_path.read_text())
        model_hash = sha(args.model)
        expected_hash = manifest.get("source_model_sha256")
        if expected_hash is None:
            expected_hash = manifest.get("source_model", manifest.get("model", {})).get("sha256")
        if expected_hash and expected_hash != model_hash:
            raise ValueError("frozen ONNX source hash does not match candidate manifest")
        model = onnx.load(args.model)
        new_weight_name, b = get_initializer(model, NODE)
        old_weight_name, old_b = get_initializer(model, OLD_NODE)
        if b.shape == old_b.shape and np.array_equal(b, old_b):
            raise ValueError("third projection weight is identical to legacy FFN3 same-shape weight")
        if manifest.get("capture", {}).get("sha256") != sha(capture_path):
            raise ValueError("capture.npz hash does not match candidate manifest")
        for relative, p in (("ffn3_next/schedule.json", schedule_path),
                            ("ffn3_next/input_packets.bin", packed_path),
                            ("ffn3_next/output_packets.bin", golden_path)):
            entry = manifest.get("generated_files", {}).get(relative, {})
            if entry.get("sha256") != sha(p) or entry.get("bytes") != p.stat().st_size:
                raise ValueError(f"candidate manifest hash/size mismatch: {relative}")
        capture = np.load(capture_path)
        a, za, source_y = capture["ffn3_next_a"], capture["ffn3_next_za"], capture["ffn3_next_y"]
        if a.shape == (32, 1, 640):
            a = a.reshape(32, 640)
        if source_y.shape == (32, 1, 192):
            source_y = source_y.reshape(32, 192)
        if source_y.shape != (32, 192) or source_y.dtype != np.int32:
            raise ValueError("captured source Y must be int32[32,1,192] or int32[32,192]")
        y_oracle = integer_oracle(a, za, b)
        if not np.array_equal(source_y.astype(np.int64), y_oracle):
            raise ValueError("source Y differs from independent int64 A+Za/B oracle")
        wrong_weight_y = integer_oracle(a, za, old_b)
        wrong_weight_differences = int(np.count_nonzero(wrong_weight_y != y_oracle))
        if wrong_weight_differences == 0:
            raise ValueError("using legacy same-shape FFN3 B unexpectedly matches candidate Y")
        schedule = json.loads(schedule_path.read_text())
        packed, golden = packed_path.read_bytes(), golden_path.read_bytes()
        data_result = validate_schedule(schedule, packed, golden, a, za, b, y_oracle)

        # Make only selected RTL fixtures: first, interior, last of new route, plus legacy block 2.
        legacy_schedule = json.loads((args.legacy_bundle / "ffn3/schedule.json").read_text())
        legacy_packet = (args.legacy_bundle / "ffn3/input_packets.bin").read_bytes()
        legacy_gold = (args.legacy_bundle / "ffn3/output_packets.bin").read_bytes()
        rtl_work_ids = list(range(96)) if args.full else [0, 47, 95]
        cases = [(3, wid, packed, golden, schedule["works"][wid]) for wid in rtl_work_ids]
        cases.append((2, 0, legacy_packet, legacy_gold, legacy_schedule["works"][0]))
        pkt_bytes, gold_bytes, rows = bytearray(), bytearray(), []
        for block, wid, pblob, gblob, w in cases:
            po, go = len(pkt_bytes), len(gold_bytes)
            pkt = pblob[w["tx_slot_offset"]:w["tx_slot_offset"] + w["input_bytes"]]
            grd = gblob[wid * w["output_bytes"]:wid * w["output_bytes"] + w["output_bytes"]]
            pkt_bytes.extend(pkt); gold_bytes.extend(grd)
            rows.append((block, wid, 700 + len(rows), po, len(pkt), go, len(grd)))
        (out / "packet.hex").write_text("".join(f"{v:02x}\n" for v in pkt_bytes), encoding="ascii")
        (out / "gold.hex").write_text("".join(f"{v:02x}\n" for v in gold_bytes), encoding="ascii")
        (out / "cases.txt").write_text("".join("%d %d %d %d %d %d %d\n" % row for row in rows), encoding="ascii")
        profile_path = out / "control_profile.json"
        generated = out / "generated"
        profile_gen = ROOT / "scripts/model_preparation/generate_projection_control_profile.py"
        profile_gen_cmd = [sys.executable, str(profile_gen), "--bundle", str(args.legacy_bundle.resolve()),
                           "--third-candidate", str(candidate), "--output", str(profile_path)]
        prof = subprocess.run(profile_gen_cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, check=False)
        (out / "profile_derivation.log").write_text(prof.stdout, encoding="utf-8")
        runlog.append({"argv": profile_gen_cmd, "exit_code": prof.returncode, "output": prof.stdout})
        if prof.returncode:
            raise RuntimeError("candidate M6 projection table derivation failed")
        profile = json.loads(profile_path.read_text())
        candidate_rows = [w for w in profile["works"] if w["block_id"] == 3]
        if len(candidate_rows) != 96:
            raise ValueError("generated profile does not contain exactly 96 block_id=3 work rows")
        for i, (actual, expected) in enumerate(zip(candidate_rows, schedule["works"])):
            fields = {"work_id": i, "shape_id": 1, "expect_in_bytes": expected["input_bytes"],
                      "expect_out_bytes": expected["output_bytes"], "m0": expected["m0"],
                      "n0": expected["n0"], "m_valid": expected["m_valid"],
                      "n_valid": expected["n_valid"], "k_total": 640}
            if actual["block_id"] != 3 or any(actual.get(k) != v for k, v in fields.items()):
                raise ValueError(f"generated M6 profile work row {i} differs from independent schedule oracle")
        if profile["constants"]["BUILD_ID"] != 0xF6000007 or profile["constants"]["CONFIG_ID"] != 0xF6000307:
            raise ValueError("third candidate control profile has unexpected build/config identity")

        cmd_gen = [sys.executable, str(ROOT / "scripts/model_preparation/generate_m6_control_profile.py"),
                   "--profile", str(profile_path), "--output-dir", str(generated)]
        gen = subprocess.run(cmd_gen, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, check=False)
        (out / "profile_generation.log").write_text(gen.stdout, encoding="utf-8")
        runlog.append({"argv": cmd_gen, "exit_code": gen.returncode, "output": gen.stdout})
        if gen.returncode:
            raise RuntimeError("M6 candidate control profile generation failed")

        iv = shutil.which("iverilog"); vvp = shutil.which("vvp")
        if not iv or not vvp:
            raise RuntimeError("Icarus Verilog and vvp are required for RTL test")
        sources = [args.legacy_bundle.resolve() / "reference_constants.sv",
                   generated / "m6_control_params_pkg.sv", ROOT / "pl/tb/integration/tb_third_projection.sv"]
        sources += [ROOT / "pl/rtl/dataflow" / f"{s}.sv" for s in
                    ("m7_projection_feed", "tile_ram", "operand_reader", "result_store", "axis_tx_packer", "m7_projection_work")]
        sources += [ROOT / "pl/rtl/compute" / f"{s}.sv" for s in ("compute_engine_top", "systolic_array")]
        sources += [ROOT / "pl/rtl/control" / f"{s}.sv" for s in
                    ("axil_frontend", "register_file", "control_counters", "work_validator", "work_sequencer", "event_irq", "accelerator_control_top")]
        sources.append(ROOT / "pl/rtl/integration/navigator_projection_core.sv")
        compile_cmd = [iv, "-g2012", "-s", "tb_third_projection", "-o", str(out / "simulation.vvp"), *map(str, sources)]
        comp = subprocess.run(compile_cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, check=False)
        (out / "compile.log").write_text(comp.stdout, encoding="utf-8")
        runlog.append({"argv": compile_cmd, "exit_code": comp.returncode, "output": comp.stdout})
        if comp.returncode:
            raise RuntimeError("RTL compilation failed")
        sim_cmd = [vvp, str(out / "simulation.vvp"), "+packet=" + str(out / "packet.hex"),
                   "+gold=" + str(out / "gold.hex"), "+cases=" + str(out / "cases.txt")]
        sim = subprocess.run(sim_cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, check=False)
        (out / "simulation.log").write_text(sim.stdout, encoding="utf-8")
        runlog.append({"argv": sim_cmd, "exit_code": sim.returncode, "output": sim.stdout})
        marker = f"PASS third projection route block3 works={len(rtl_work_ids)} and legacy block2"
        if sim.returncode or marker not in sim.stdout:
            raise RuntimeError("RTL simulation failed")
        result = {"status": "PASS", "candidate": NODE, "model_sha256": model_hash,
                  "new_initializer": new_weight_name, "new_weight_sha256": hashlib.sha256(b.tobytes()).hexdigest(),
                  "legacy_initializer": old_weight_name, "legacy_weight_sha256": hashlib.sha256(old_b.tobytes()).hexdigest(),
                  "raw_capture_sha256": sha(capture_path), "schedule_sha256": sha(schedule_path),
                  "packed_sha256": sha(packed_path), "golden_sha256": sha(golden_path),
                  "independent_data_check": data_result, "rtl_cases": rows,
                  "wrong_weight_negative": {"source_y_mismatches": wrong_weight_differences,
                                            "total_elements": int(y_oracle.size)},
                  "rtl_scope": (f"real M6/M7/M8; block3 works={len(rtl_work_ids)} and existing block2 work 0; no board"),
                  "full_rtl_replay": args.full,
                  "commands": runlog, "source_sha256": {str(p): sha(p) for p in [Path(__file__), *sources]},
                  "python": sys.version, "platform": platform.platform(), "iverilog": subprocess.run([iv,"-V"],text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT).stdout.splitlines()[0]}
        (out / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result))
    except Exception as exc:
        (out / "failure.log").write_text(str(exc) + "\n" + json.dumps(runlog, indent=2), encoding="utf-8")
        raise


if __name__ == "__main__":
    main()
