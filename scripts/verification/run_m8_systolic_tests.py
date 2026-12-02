"""Reproduce the non-deployable M8 systolic arithmetic and timing checks."""

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "configs/verification/m8_systolic_synthetic.json"
RTL = ROOT / "pl/rtl/compute"
TB = ROOT / "pl/tb/compute/tb_systolic.sv"
TCL = ROOT / "scripts/build/synth_m8_systolic.tcl"
TOP = "tb_systolic"


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def tool(name):
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"missing tool: {name}")
    return Path(path).resolve()


def exercise(args, profile, raw, record):
    sources = sorted(RTL.glob("*.sv"))
    replay_tb = ROOT / "pl/tb/compute/tb_projection_replay.sv"
    record["source_sha256"] = {p.relative_to(ROOT).as_posix(): sha256(p) for p in (
        *sources, TB, replay_tb, TCL, Path(__file__).resolve())}

    def run(name, command, marker=None, timeout=120, exit_codes=(0,)):
        argv = [str(item) for item in command]
        path = raw / f"{name}.log"
        print(f"{name}: {path}", flush=True)
        with path.open("wb") as log:
            result = subprocess.run(argv, cwd=raw, stdout=log, stderr=subprocess.STDOUT, timeout=timeout)
        record["steps"].append({"name": name, "command": argv, "cwd": str(raw),
                                "exit_code": result.returncode, "log": f"raw/{path.name}",
                                "sha256": sha256(path)})
        text = path.read_text(encoding="utf-8", errors="replace")
        if (result.returncode not in exit_codes or (marker and not re.search(marker, text, re.MULTILINE))
                or re.search(r"^\s*(?:fatal|error):", text, re.MULTILINE | re.IGNORECASE)):
            raise RuntimeError(f"{name} failed: {path}")

    if not args.synth_only:
        test_params = {
            "MAX_SLICE_K": profile["max_slice_k"],
            "MAX_TOTAL_K": profile["max_total_k"],
            "ACC_WIDTH": profile["acc_width"],
        }
        variants = [(f"m8_{rows}x{cols}_seed_{seed}", dict(test_params, M_ROWS=rows, N_COLS=cols, TEST_SEED=seed))
                    for rows, cols in profile["shapes"] for seed in profile["seeds"]]
        budget = profile["budget_check"]
        variants.append(("m8_total_k_budget", dict(test_params, M_ROWS=budget["rows"],
                         N_COLS=budget["cols"], TEST_SEED=budget["seed"],
                         MAX_SLICE_K=budget["max_slice_k"], MAX_TOTAL_K=budget["max_total_k"])))
        for _, generics in variants:
            generics["MAC_PIPELINE"] = int(args.mac_pipeline)
            generics["BROADCAST_OPERANDS"] = int(args.broadcast_operands)
        if args.simulator == "iverilog":
            compiler, sim = tool("iverilog"), tool("vvp")
            run("iverilog_version", [compiler, "-V"])
        else:
            compiler, elaborator, sim = tool("xvlog"), tool("xelab"), tool("xsim")
            run("xsim_version", [sim, "--version"], marker=r"Vivado Simulator v", exit_codes=(0, 1))
            wrappers = raw / "variant_tops.sv"
            text = ["`timescale 1ns/1ps"]
            # The Windows xelab batch launcher splits generic arguments at '='.
            for name, generics in variants:
                parameters = ", ".join(f".{key}({value})" for key, value in generics.items())
                text.extend((f"module {name};", f"  {TOP} #({parameters}) test();", "endmodule"))
            wrappers.write_text("\n".join(text) + "\n", encoding="utf-8")
            record["xsim_tops_sha256"] = sha256(wrappers)
            run("xvlog", [compiler, "-sv", *sources, TB, wrappers])
        for name, generics in variants:
            if args.simulator == "iverilog":
                output = raw / f"{name}.vvp"
                compile_options = [f"-P{TOP}.{k}={v}" for k, v in generics.items()]
                run(f"{name}_compile", [compiler, "-g2012", "-Wall", "-s", TOP, *compile_options,
                                       "-o", output, *sources, TB])
                run(name, [sim, output], marker=r"^\s*PASS\b")
            else:
                run(f"{name}_elaborate", [elaborator, "--timescale", "1ns/1ps", name, "-s", name])
                run(name, [sim, name, "-runall", "-onerror", "quit"], marker=r"^\s*PASS\b")
        record["simulation_variants"] = len(variants)
        if args.projection_stimulus:
            if args.simulator != "iverilog":
                raise RuntimeError("--projection-stimulus currently requires --simulator iverilog")
            replay_params = {
                "M_ROWS": 16, "N_COLS": 16, "MAX_SLICE_K": 64,
                "MAX_TOTAL_K": 4096, "ACC_WIDTH": 32, "MAC_PIPELINE": int(args.mac_pipeline),
                "BROADCAST_OPERANDS": int(args.broadcast_operands),
            }
            replay = raw / "m8_projection_16x16.vvp"
            compile_options = [f"-Ptb_projection_replay.{k}={v}" for k, v in replay_params.items()]
            run("projection_16x16_compile", [compiler, "-g2012", "-Wall", "-s", "tb_projection_replay",
                                                *compile_options, "-o", replay, *sources, replay_tb])
            run("projection_16x16_out_ffn3_steady", [sim, replay,
                f"+STIM={args.projection_stimulus.resolve()}", "+STEADY"], marker=r"^PASS projection replay works=2")
            record["projection_replay"] = {
                "stimulus": str(args.projection_stimulus.resolve()),
                "stimulus_sha256": sha256(args.projection_stimulus.resolve()),
                "parameters": replay_params,
                "mode": "steady",
            }
    if args.synth or args.synth_only:
        setting = profile["synthesis"]
        vivado = tool("vivado")
        run("vivado_version", [vivado, "-version"], marker=r"^vivado v", exit_codes=(0, 1))
        run("vivado_synthesis", [vivado, "-mode", "batch", "-source", TCL, "-tclargs",
                                 setting["part"], setting["rows"], setting["cols"],
                                 profile["max_slice_k"], profile["max_total_k"], profile["acc_width"],
                                  setting["constraint_period_ns"], -1, int(args.mac_pipeline),
                                  int(args.broadcast_operands)],
            marker=r"^PASS: M8_SYNTHETIC_OOC", timeout=300)
        record["synthesis_reports"] = {p.name: sha256(p) for p in sorted(raw.glob("m8_*.rpt"))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--simulator", choices=("iverilog", "xsim"), default="iverilog")
    parser.add_argument("--synth", action="store_true")
    parser.add_argument("--synth-only", action="store_true")
    parser.add_argument("--mac-pipeline", action="store_true",
                        help="exercise the opt-in centered/product pipeline (commit delay D+2)")
    parser.add_argument("--broadcast-operands", action="store_true",
                        help="broadcast the complete outer product without systolic skew (delay 0, or 2 with --mac-pipeline)")
    parser.add_argument("--projection-stimulus", type=Path,
                        help="also replay the supplied 16x16 OUT/FFN3 vector stream in steady mode (Icarus only)")
    args = parser.parse_args()
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    raw = output / "raw"
    raw.mkdir()
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    record = {"status": "FAIL", "argv": sys.argv, "environment": platform.platform(),
              "started_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
              "profile": profile, "profile_sha256": sha256(PROFILE), "deployable": False,
              "mac_pipeline": int(args.mac_pipeline),
              "broadcast_operands": int(args.broadcast_operands),
              "submodule_ids": [f"M8.S0{i}" for i in range(1, 7)],
              "test_ids": ["T-COMPUTE-01", "T-COMPUTE-02", "T-COMPUTE-03"],
              "requirement_ids": ["M00-IF-014", "M08-NUM-002", "M08-NUM-003", "M08-NUM-005",
                                  "M08-NUM-006", "M08-TM-001", "M08-TM-002", "M08-TM-003", "M08-ERR-001"],
              "steps": []}
    try:
        exercise(args, profile, raw, record)
        record["status"] = "PASS"
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        record["error"] = str(exc)
        print(exc, file=sys.stderr)
    finally:
        record["finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
        (output / "manifest.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"{record['status']}: {output / 'manifest.json'}")
    return 0 if record["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
