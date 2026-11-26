#!/usr/bin/env python3
"""Replay captured original-model projections through the real M8 RTL."""
import argparse, hashlib, json, subprocess, sys, shutil
from pathlib import Path
import numpy as np
import onnx
from onnx import numpy_helper

ROOT = Path(__file__).resolve().parents[2]
REFERENCE_CONFIG = ROOT / "configs/model_preparation/fixed_projection_reference.json"
SIMULATION_PROFILE = ROOT / "configs/verification/m8_systolic_synthetic.json"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(table, reference, config):
    if (
        table.get("scope") != "m8_logical_simulation"
        or table.get("deployable") is not False
    ):
        raise ValueError("table scope/deployable")
    p = table["profile"]
    expected_profile = {
        key: config[key]
        for key in ("max_slice_k", "max_total_k", "acc_width", "arith_cfg")
    }
    expected_profile.update({key: config["synthesis"][key] for key in ("rows", "cols")})
    if p != expected_profile:
        raise ValueError("table profile mismatch")
    for key, path in (
        ("reference_config", REFERENCE_CONFIG),
        ("simulation_profile", SIMULATION_PROFILE),
    ):
        if (
            table[key]["sha256"] != sha(path)
            or table[key]["path"] != path.relative_to(ROOT).as_posix()
        ):
            raise ValueError(f"{key} identity/hash mismatch")
    blocks = table["blocks"]
    if len(blocks) != len(reference["blocks"]):
        raise ValueError("node count")
    rows, cols = p["rows"], p["cols"]
    for block, expected in zip(blocks, reference["blocks"]):
        if any(
            block[k] != expected[k] for k in ("node", "a_shape", "b_shape", "y_shape")
        ):
            raise ValueError("node identity/shape")
        ash, bsh, ysh = expected["a_shape"], expected["b_shape"], expected["y_shape"]
        m, k, n = int(np.prod(ash[:-1])), bsh[0], bsh[1]
        if (
            ash[-1] != k
            or int(np.prod(ysh[:-1])) != m
            or ysh[-1] != n
            or m % rows
            or n % cols
        ):
            raise ValueError("unsupported logical dimensions")
        if (
            block["gemm"] != dict(m=m, k=k, n=n)
            or block["a_signed"] is not False
            or block["b_signed"] is not True
            or block["weights_zero_point"] != 0
        ):
            raise ValueError("math contract")
        pos = 0
        for i, item in enumerate(block["slices"]):
            if (
                item["slice_id"] != i
                or item["k0"] != pos
                or not 0 < item["k_valid"] <= p["max_slice_k"]
                or item["first_k"] != (i == 0)
                or item["last_k"] != (i == len(block["slices"]) - 1)
            ):
                raise ValueError("slice schedule")
            pos += item["k_valid"]
        if pos != k or k > p["max_total_k"]:
            raise ValueError("K coverage")
        seen = set()
        for i, work in enumerate(block["works"]):
            coord = (work["m0"], work["n0"])
            if (
                work["work_id"] != i
                or coord in seen
                or coord[0] % rows
                or coord[1] % cols
                or not (0 <= coord[0] < m and 0 <= coord[1] < n)
                or work["m_valid"] != rows
                or work["n_valid"] != cols
            ):
                raise ValueError("work coverage/id")
            seen.add(coord)
        if seen != {(mi, ni) for mi in range(0, m, rows) for ni in range(0, n, cols)}:
            raise ValueError("incomplete work coverage")
    return blocks


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("table", "capture", "model", "output-dir"):
        p.add_argument("--" + arg, type=Path, required=True)
    p.add_argument("--full", action="store_true")
    p.add_argument("--rows", type=int, help="override the physical M tile for this replay")
    p.add_argument("--cols", type=int, help="override the physical N tile for this replay")
    p.add_argument("--dsp-rows", type=int, help="optional synthesis-only DSP_ROWS override")
    p.add_argument("--steady", action="store_true", help="remove directed input/output stalls for cycle measurement")
    args = p.parse_args()
    out = args.output_dir
    if out.exists() and any(out.iterdir()):
        raise ValueError("output directory must be fresh")
    out.mkdir(parents=True, exist_ok=True)
    table = json.loads(args.table.read_text(encoding="utf-8"))
    reference = json.loads(REFERENCE_CONFIG.read_text(encoding="utf-8"))
    config = json.loads(SIMULATION_PROFILE.read_text(encoding="utf-8"))
    blocks = validate(table, reference, config)
    # The work table records a logical schedule for its original physical
    # profile.  An explicit override re-tiles the same frozen tensors without
    # trusting that schedule, so candidate array shapes are independently
    # enumerated from the matrix dimensions below.
    rows = args.rows if args.rows is not None else table["profile"]["rows"]
    cols = args.cols if args.cols is not None else table["profile"]["cols"]
    if rows <= 0 or cols <= 0:
        raise ValueError("rows and cols must be positive")
    if (
        hashlib.sha256(args.model.read_bytes()).hexdigest()
        != table["source_model_sha256"]
    ):
        raise ValueError("source model hash mismatch")
    model = onnx.load(args.model)
    initial = {x.name: numpy_helper.to_array(x) for x in model.graph.initializer}
    nodes = {n.name: n for n in model.graph.node}
    cap = np.load(args.capture)
    operands = []
    for block, key in zip(blocks, ["out", "ffn"]):
        ash, bsh, ysh = map(
            tuple, (block["a_shape"], block["b_shape"], block["y_shape"])
        )
        m, k, n = (block["gemm"][x] for x in ("m", "k", "n"))
        a, za, y = (cap[f"{key}_{k}"] for k in ("a", "za", "y"))
        b = initial[nodes[block["node"]].input[1]]
        if (
            a.shape != ash
            or a.dtype != np.uint8
            or za.shape != ()
            or za.dtype != np.uint8
            or y.shape != ysh
            or y.dtype != np.int32
            or b.shape != bsh
            or b.dtype != np.int8
        ):
            raise ValueError("capture dtype/shape")
        oracle = (a.astype(np.int64) - int(za)) @ b.astype(np.int64)
        if not np.array_equal(oracle, y.astype(np.int64)):
            raise ValueError("capture/oracle mismatch")
        operands.append((a.reshape(m, k), int(za), b, oracle.reshape(m, n)))
    # Alternate nodes; repeat first /out tile after FFN without reset.
    retiles = []
    use_candidate_tiles = args.rows is not None or args.cols is not None
    for block in blocks:
        if not use_candidate_tiles:
            retiles.append(block["works"])
            continue
        m, n = block["gemm"]["m"], block["gemm"]["n"]
        if m % rows or n % cols:
            raise ValueError("candidate tile does not divide real output shape")
        retiles.append([
            {"work_id": wi, "m0": mi, "n0": ni}
            for wi, (mi, ni) in enumerate(
                ((mi, ni) for mi in range(0, m, rows) for ni in range(0, n, cols))
            )
        ])
    if len(retiles[0]) != len(retiles[1]):
        raise ValueError("incompatible re-tiled work counts")
    works = retiles[0]
    corners = {
        (0, 0),
        (0, blocks[0]["gemm"]["n"] - cols),
        (blocks[0]["gemm"]["m"] - rows, 0),
        (blocks[0]["gemm"]["m"] - rows, blocks[0]["gemm"]["n"] - cols),
    }
    ids = (
        list(range(len(works)))
        if args.full
        else [w["work_id"] for w in works if (w["m0"], w["n0"]) in corners]
    )
    schedule = [(i, j) for j in ids for i in (0, 1)] + [(0, 0)]
    stim = out / "vectors.txt"
    with stim.open("w", encoding="ascii", newline="\n") as f:
        f.write(f"{len(schedule)}\n")
        for bi, wi in schedule:
            block = blocks[bi]
            w = retiles[bi][wi]
            a, za, b, oracle = operands[bi]
            m, n = w["m0"], w["n0"]
            tag = bi * len(works) + w["work_id"]
            f.write(f'{tag} {m} {n} {za} {len(block["slices"])}\n')
            for x in oracle[m : m + rows, n : n + cols].flat:
                f.write(f"{int(x)}\n")
            for s in block["slices"]:
                f.write(
                    f'{s["slice_id"]} {s["k0"]} {s["k_valid"]} {int(s["last_k"])}\n'
                )
                for k in range(s["k0"], s["k0"] + s["k_valid"]):
                    av = sum(int(a[m + r, k]) << (8 * r) for r in range(rows))
                    bv = sum((int(b[k, n + c]) & 255) << (8 * c) for c in range(cols))
                    f.write(f"{av:08x} {bv:08x}\n")
    exe = out / "replay.vvp"
    iverilog = shutil.which("iverilog")
    vvp = shutil.which("vvp")
    if not iverilog or not vvp:
        raise RuntimeError("iverilog and vvp must be on PATH")
    sources = [
        ROOT / "pl/tb/compute/tb_projection_replay.sv",
        ROOT / "pl/rtl/compute/compute_engine_top.sv",
        ROOT / "pl/rtl/compute/systolic_array.sv",
    ]
    profile = table["profile"]
    params = {
        "M_ROWS": rows,
        "N_COLS": cols,
        "MAX_SLICE_K": "max_slice_k",
        "MAX_TOTAL_K": "max_total_k",
        "ACC_WIDTH": "acc_width",
    }
    cmd = [iverilog, "-g2012", "-s", "tb_projection_replay"]
    cmd += [
        f"-Ptb_projection_replay.{param}={value if isinstance(value, int) else profile[value]}"
        for param, value in params.items()
    ]
    if args.dsp_rows is not None:
        cmd.append(f"-Ptb_projection_replay.DSP_ROWS={args.dsp_rows}")
    cmd += ["-o", str(exe)] + [str(source) for source in sources]
    compile_run = subprocess.run(
        cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    (out / "compile.log").write_text(compile_run.stdout, encoding="utf-8")
    if compile_run.returncode:
        raise RuntimeError("RTL compile failed")
    compile_command = cmd
    cmd = [vvp, str(exe), "+STIM=" + str(stim.resolve()).replace("\\", "/")]
    if args.steady:
        cmd.append("+STEADY")
    run = subprocess.run(
        cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    (out / "simulation.log").write_text(run.stdout, encoding="utf-8")
    if (
        run.returncode
        or f"PASS projection replay works={len(schedule)}" not in run.stdout
    ):
        raise RuntimeError("simulation failed: " + run.stdout[-2000:])
    result = {
        "status": "PASS",
        "schedule_count": len(schedule),
        "tile_shape": [rows, cols],
        "candidate_parameter_overrides": {
            "M_ROWS": rows,
            "N_COLS": cols,
            **({"DSP_ROWS": args.dsp_rows} if args.dsp_rows is not None else {}),
        },
        "full": args.full,
        "steady": args.steady,
        "scope": "logical M8 only; no DMA or ROM",
        "inputs": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                args.table,
                args.capture,
                args.model,
                REFERENCE_CONFIG,
                SIMULATION_PROFILE,
            )
        },
        "command": sys.argv,
        "simulation_command": cmd,
        "compile_command": compile_command,
        "compile_exit": compile_run.returncode,
        "simulation_exit": run.returncode,
        "output_elements_checked": len(schedule) * rows * cols,
        "sha256": {
            str(x): hashlib.sha256(x.read_bytes()).hexdigest()
            for x in [Path(__file__), *sources, Path(iverilog), Path(vvp)]
        },
        "iverilog_version": subprocess.run(
            [iverilog, "-V"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        ).stdout.splitlines()[0],
    }
    (out / "result.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
