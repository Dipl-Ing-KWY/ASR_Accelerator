#!/usr/bin/env python3
"""Independent W4A8 oracle, nibble packing, exhaustive helper and real RTL replay.

Weights are requantized independently per output column over the complete K:
scale=max(abs(W8))/7 (scale=1 for an all-zero column), round to nearest with
ties away from zero, then clip to symmetric [-7, 7]. Dot products use Python
integers (equivalent to exact INT64 for these bounded tensors). Packed bytes
store the first signed nibble in bits [3:0], then the second in [7:4].
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import onnx
from onnx import numpy_helper

ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = ROOT / "model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01"
CAPTURE = ROOT / "reports/P1-005/20261123-dual-projection/raw/capture_final.npz"
TABLE = ROOT / "model/prepared/20261123-p1-005-dual-reference/logical_work_table.json"
ARITH = ROOT / "model/prepared/20261123-p1-005-dual-reference/arithmetic_record.json"
RTL = ROOT / "pl/rtl/compute"
TB = ROOT / "pl/tb/compute/tb_projection_replay.sv"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def round_away(x: np.ndarray) -> np.ndarray:
    return np.sign(x) * np.floor(np.abs(x) + 0.5)


def signed_nibble(n: int) -> int:
    return n - 16 if n & 8 else n


def pack_nibbles(weights: np.ndarray) -> bytes:
    flat = [int(v) & 15 for v in weights.reshape(-1)]
    if len(flat) % 2:
        flat.append(0)
    return bytes(flat[i] | (flat[i + 1] << 4) for i in range(0, len(flat), 2))


def unpack_nibbles(blob: bytes, count: int) -> np.ndarray:
    vals = []
    for byte in blob:
        vals.extend((signed_nibble(byte & 15), signed_nibble(byte >> 4)))
    return np.asarray(vals[:count], dtype=np.int8)


def exhaustive_helper(out: Path) -> dict:
    source = RTL / "m8_w4_broadcast_array.sv"
    if not source.exists():
        return {"status": "BLOCKED", "reason": "W4 helper RTL not present yet", "expected_source": str(source)}
    iv = shutil.which("iverilog")
    vv = shutil.which("vvp")
    if not iv or not vv:
        return {"status": "BLOCKED", "reason": "iverilog/vvp not on PATH"}
    tb = out / "tb_m8_w4_pair_exhaustive.sv"
    tb.write_text('''`timescale 1ns/1ps
module tb_m8_w4_pair_exhaustive;
  reg clk=0; reg signed [8:0] a; reg signed [3:0] w0,w1;
  wire signed [12:0] p0,p1; integer ai,x,y,checks;
  m8_w4_pair_product dut(.clk(clk),.a(a),.w0(w0),.w1(w1),.p0(p0),.p1(p1));
  initial begin checks=0;
    for(ai=-255;ai<=255;ai=ai+1) for(x=-8;x<=7;x=x+1) for(y=-8;y<=7;y=y+1) begin
      a=ai; w0=x; w1=y; #1;
      if($signed(p0)!==ai*x || $signed(p1)!==ai*y)
        $fatal(1,"mismatch a=%0d w0=%0d w1=%0d p0=%0d p1=%0d",ai,x,y,$signed(p0),$signed(p1));
      checks=checks+1;
    end
    if(checks!=130816) $fatal(1,"check count %0d",checks);
    $display("PASS exhaustive m8_w4_pair_product checks=%0d",checks); $finish;
  end
endmodule
''', encoding="ascii")
    exe = out / "w4_pair_exhaustive.vvp"
    cmd = [iv, "-g2012", "-s", "tb_m8_w4_pair_exhaustive", "-o", str(exe), str(tb), str(source)]
    comp = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (out / "helper_compile.log").write_text(comp.stdout, encoding="utf-8")
    if comp.returncode:
        return {"status": "FAIL", "phase": "compile", "exit": comp.returncode, "command": cmd}
    run = subprocess.run([vv, str(exe)], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (out / "helper_simulation.log").write_text(run.stdout, encoding="utf-8")
    ok = run.returncode == 0 and "PASS exhaustive m8_w4_pair_product checks=130816" in run.stdout
    return {"status": "PASS" if ok else "FAIL", "checks": 130816, "compile_command": cmd,
            "simulation_command": [vv, str(exe)], "exit": run.returncode}


def make_vectors(out: Path, model_path: Path, capture_path: Path, table_path: Path,
                 rows: int, cols: int, slice_k: int) -> tuple[dict, list[dict]]:
    reference = json.loads((ROOT / "configs/model_preparation/fixed_projection_reference.json").read_text())
    work_table = json.loads(table_path.read_text())
    onnx_model = onnx.load(model_path)
    initial = {x.name: numpy_helper.to_array(x) for x in onnx_model.graph.initializer}
    nodes = {n.name: n for n in onnx_model.graph.node}
    cap = np.load(capture_path)
    projections = []
    for key, node_name in (("out", "/out/MatMul_quant"), ("ffn", "/feed_forward3/out_proj/MatMul_quant")):
        b = initial[nodes[node_name].input[1]].astype(np.int8)
        a = cap[f"{key}_a"]
        za = int(cap[f"{key}_za"])
        if b.ndim != 2 or a.dtype != np.uint8 or b.dtype != np.int8:
            raise ValueError(f"unexpected capture/model dtypes for {node_name}")
        m, k, n = int(np.prod(a.shape[:-1])), a.shape[-1], b.shape[1]
        if b.shape[0] != k or m % rows or n % cols:
            raise ValueError(f"shape not divisible by tile for {node_name}: {a.shape}, {b.shape}")
        flat_a = a.reshape(m, k)
        maxima = np.max(np.abs(b.astype(np.int16)), axis=0).astype(np.float64)
        scales = np.where(maxima == 0, 1.0, maxima / 7.0)
        q = np.clip(round_away(b.astype(np.float64) / scales[None, :]), -7, 7).astype(np.int8)
        reconstructed = q.astype(np.float64) * scales[None, :]
        error = reconstructed - b.astype(np.float64)
        blob = pack_nibbles(q)
        decoded = unpack_nibbles(blob, q.size).reshape(q.shape)
        if len(blob) != (q.size + 1) // 2 or not np.array_equal(decoded, q):
            raise AssertionError("INT4 packed weight round-trip/size failed")
        golden = (flat_a.astype(np.int64) - za) @ q.astype(np.int64)
        ref_golden = (flat_a.astype(np.int64) - za) @ b.astype(np.int64)
        block = next((x for x in work_table["blocks"] if x.get("node") == node_name), None)
        if block is None:
            raise ValueError(f"work table does not bind {node_name}")
        if list(b.shape) != block["b_shape"] or list(a.shape) != block["a_shape"]:
            raise ValueError(f"work table shape mismatch for {node_name}")
        (out / f"{key}_weights_w4_nibble_low_first.bin").write_bytes(blob)
        projections.append({"key": key, "node": node_name, "a": flat_a, "b8": b, "q4": q,
                            "golden": golden, "golden_w8": ref_golden, "za": za,
                            "scales": scales, "packed_weight_bytes": len(blob),
                            "weight_elements": int(q.size), "shape": [m, k, n],
                            "max_abs_requant_error": float(np.max(np.abs(error))),
                            "mean_abs_requant_error": float(np.mean(np.abs(error))),
                            "rms_requant_error": float(np.sqrt(np.mean(error * error)))})
    # Opposite corners from each projection exercise real activations and weights
    # at both ends of the model's logical matrices while keeping replay bounded.
    schedule = []
    for bi, p in enumerate(projections):
        m, k, n = p["shape"]
        coords = [(0, 0), (m-rows, n-cols)]
        for m0, n0 in coords:
            schedule.append((bi, m0, n0))
    stim = out / "vectors.txt"
    with stim.open("w", encoding="ascii", newline="\n") as f:
        f.write(f"{len(schedule)}\n")
        for wi, (bi, m0, n0) in enumerate(schedule):
            p = projections[bi]
            _, k, _ = p["shape"]
            slices = [(k0, min(slice_k, k-k0)) for k0 in range(0, k, slice_k)]
            tag = wi + 1
            f.write(f"{tag} {m0} {n0} {p['za']} {len(slices)}\n")
            for v in p["golden"][m0:m0+rows, n0:n0+cols].reshape(-1):
                f.write(f"{int(v)}\n")
            for sid, (k0, kv) in enumerate(slices):
                f.write(f"{sid} {k0} {kv} {int(sid == len(slices)-1)}\n")
                for kk in range(k0, k0+kv):
                    av = sum(int(p["a"][m0+r, kk]) << (8*r) for r in range(rows))
                    bv = sum((int(p["q4"][kk, n0+c]) & 255) << (8*c) for c in range(cols))
                    f.write(f"{av:08x} {bv:08x}\n")
    for p in projections:
        p.pop("a"); p.pop("b8"); p.pop("q4"); p.pop("golden"); p.pop("golden_w8"); p.pop("scales")
    return {"status": "PASS", "tile": [rows, cols], "schedule_count": len(schedule),
            "element_checks_per_mode": len(schedule)*rows*cols,
            "packing_order": "first K-major/column-major flattened nibble in low 4 bits, next in high 4 bits",
            "requantization": "per output column over complete K; scale=max(abs(W8))/7 (all-zero => 1); nearest ties away from zero; symmetric clip [-7,7]",
            "projections": projections}, schedule


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--model", type=Path, default=MODEL_DIR / "model.int8.onnx")
    ap.add_argument("--capture", type=Path, default=CAPTURE)
    ap.add_argument("--table", type=Path, default=TABLE)
    ap.add_argument("--rows", type=int, default=16)
    ap.add_argument("--cols", type=int, default=16)
    ap.add_argument("--slice-k", type=int, default=64)
    ap.add_argument("--dsp-rows", type=int, default=12, help="map the first rows to DSP; paired mode applies dual W4 only there")
    ap.add_argument("--modes", type=int, nargs="+", choices=(1, 2), default=(1, 2))
    ap.add_argument("--w4-extra-pipeline", action="store_true", help="register corrected W4 products before accumulation")
    ap.add_argument("--w4-tile-pipeline", action="store_true", help="prevalidate W4 descriptors one cycle before handshake")
    ap.add_argument("--helper-only", action="store_true")
    args = ap.parse_args()
    out = args.output_dir.resolve()
    if out.exists() and any(out.iterdir()):
        raise ValueError("output-dir must be fresh")
    out.mkdir(parents=True, exist_ok=True)
    report = {"task_id": "P4-001", "status": "IN_PROGRESS", "scope": "W4A8 host oracle and RTL behavioral verification only",
              "code_snapshot": {"git_head": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, capture_output=True).stdout.strip(),
                                "verified_file_sha256": {str(p.relative_to(ROOT).as_posix()): sha(p) for p in
                                    (Path(__file__), TB, RTL/"compute_engine_top.sv", RTL/"systolic_array.sv", RTL/"m8_w4_broadcast_array.sv") if p.exists()}},
              "spec": {"m8_impl": str((ROOT/"docs/spec/implementation/08_COMPUTE_ENGINE_IMPL.md").relative_to(ROOT).as_posix()),
                       "test_plan": str((ROOT/"docs/verification/TEST_PLAN.md").relative_to(ROOT).as_posix())},
              "command": sys.argv, "inputs": {str(x): sha(x) for x in (args.model,args.capture,args.table,ARITH)},
              "weight_modes": {}, "acceptance": {"software_reference": "N/A" if args.helper_only else "NOT_RUN",
                           "nibble_pack_roundtrip": "N/A" if args.helper_only else "NOT_RUN",
                           "helper_exhaustive": "NOT_RUN",
                           **{f"rtl_mode_{mode}": "N/A" if args.helper_only or mode not in args.modes else "NOT_RUN" for mode in (1,2)},
                           "synthesis": "N/A", "board": "N/A"}}
    helper = exhaustive_helper(out)
    report["helper_exhaustive"] = helper
    report["acceptance"]["helper_exhaustive"] = helper["status"]
    if not args.helper_only:
        oracle, schedule = make_vectors(out, args.model, args.capture, args.table, args.rows, args.cols, args.slice_k)
        report["oracle"] = oracle
        report["acceptance"]["software_reference"] = "PASS"
        report["acceptance"]["nibble_pack_roundtrip"] = "PASS"
        mode_results = {}
        for mode in args.modes:
            iv, vv = shutil.which("iverilog"), shutil.which("vvp")
            module = RTL / "m8_w4_broadcast_array.sv"
            if not (iv and vv and module.exists()):
                mode_results[str(mode)] = {"status": "BLOCKED", "reason": "W4 RTL/simulator missing"}
                continue
            exe = out / f"replay_w4_mode{mode}.vvp"
            params = [f"-Ptb_projection_replay.M_ROWS={args.rows}", f"-Ptb_projection_replay.N_COLS={args.cols}",
                      f"-Ptb_projection_replay.MAX_SLICE_K={args.slice_k}", f"-Ptb_projection_replay.MAX_TOTAL_K=4096",
                      f"-Ptb_projection_replay.ACC_WIDTH=32", f"-Ptb_projection_replay.WEIGHT_MODE={mode}",
                      f"-Ptb_projection_replay.DSP_ROWS={args.dsp_rows}",
                      f"-Ptb_projection_replay.W4_EXTRA_PIPELINE={int(args.w4_extra_pipeline)}",
                      f"-Ptb_projection_replay.W4_TILE_PIPELINE={int(args.w4_tile_pipeline)}",
                      "-Ptb_projection_replay.MAC_PIPELINE=1", "-Ptb_projection_replay.BROADCAST_OPERANDS=1"]
            sources = [TB, RTL/"compute_engine_top.sv", RTL/"systolic_array.sv", module]
            cmd = [iv,"-g2012","-s","tb_projection_replay",*params,"-o",str(exe),*[str(s) for s in sources]]
            comp = subprocess.run(cmd,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            (out/f"compile_w4_mode{mode}.log").write_text(comp.stdout,encoding="utf-8")
            if comp.returncode:
                mode_results[str(mode)] = {"status":"FAIL","phase":"compile","exit":comp.returncode,"command":cmd}
                continue
            simcmd = [vv,str(exe),"+STIM="+str((out/"vectors.txt").resolve()).replace("\\","/"),"+STEADY"]
            run = subprocess.run(simcmd,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            (out/f"simulation_w4_mode{mode}.log").write_text(run.stdout,encoding="utf-8")
            ok = run.returncode == 0 and f"PASS projection replay works={len(schedule)}" in run.stdout
            mode_results[str(mode)] = {"status":"PASS" if ok else "FAIL","compile_command":cmd,"simulation_command":simcmd,
                                       "compile_exit":comp.returncode,"simulation_exit":run.returncode,
                                       "dsp_rows":args.dsp_rows,"pair_multiply_instances_expected":args.dsp_rows*(args.cols//2) if mode == 2 else 0}
            if mode == 2:
                pair_ref_occurrences = exe.read_bytes().count(b"pair_multiply")
                mode_results[str(mode)]["pair_multiply_hierarchy_string_occurrences"] = pair_ref_occurrences
                mode_results[str(mode)]["pair_multiply_instances_inferred"] = pair_ref_occurrences // 2
                if pair_ref_occurrences % 2 or mode_results[str(mode)]["pair_multiply_instances_inferred"] != args.dsp_rows*(args.cols//2):
                    mode_results[str(mode)]["status"] = "FAIL"
            report["acceptance"][f"rtl_mode_{mode}"] = mode_results[str(mode)]["status"]
        report["weight_modes"] = mode_results
    report["status"] = "PASS" if all(v in ("PASS","N/A") for v in report["acceptance"].values()) else \
                        "BLOCKED" if any(v in ("BLOCKED","NOT_RUN") for v in report["acceptance"].values()) else "FAIL"
    report["tool_sha256"] = {str(Path(shutil.which(n)).resolve()): sha(Path(shutil.which(n)).resolve()) for n in ("iverilog","vvp") if shutil.which(n)}
    report["evidence_files"] = {p.name: {"path": str(p.relative_to(ROOT).as_posix()), "bytes": p.stat().st_size, "sha256": sha(p)}
                                for p in sorted(out.iterdir()) if p.is_file() and p.name != "result.json"}
    (out/"result.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    lines = ["# P4-001 W4A8 verification", "", f"Status: **{report['status']}**", "",
             f"Snapshot commit: `{report['code_snapshot']['git_head']}`", "", "## Acceptance status", ""]
    lines.extend(f"- {key}: **{value}**" for key, value in report["acceptance"].items())
    lines += ["", "## Commands and evidence", "", f"- Command: `{' '.join(sys.argv)}`",
              f"- Result manifest: `{(out/'result.json').relative_to(ROOT).as_posix()}`",
              "- Full compiler/simulator output and generated vectors are in this run directory.",
              "- Synthesis and board status: N/A (behavioral verification scope).", ""]
    (out/"summary.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(report,indent=2))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
