#!/usr/bin/env python3
"""Run independent wrapper contract checks with a functional FIFO stand-in."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
TB = ROOT / "pl/tb/audio/tb_navigator_audio_tx.sv"
FIFO = ROOT / "pl/rtl/audio/audio_cdc_fifo.sv"
WRAPPER = ROOT / "pl/rtl/audio/navigator_audio_tx.sv"
SERIALIZER = ROOT / "pl/rtl/audio/i2s_tx_serializer.sv"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def git_ref(ref: str) -> str:
    result = subprocess.run(["git", "rev-parse", ref], cwd=ROOT, capture_output=True,
                            text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else "UNAVAILABLE"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--build-dir", type=Path, required=True)
    args = parser.parse_args()
    evidence = args.evidence_dir.resolve() if args.evidence_dir.is_absolute() else (ROOT / args.evidence_dir).resolve()
    build = args.build_dir.resolve() if args.build_dir.is_absolute() else (ROOT / args.build_dir).resolve()
    if evidence.exists() or build.exists():
        parser.error("evidence-dir and build-dir must be new paths")
    evidence.mkdir(parents=True)
    build.mkdir(parents=True)
    iverilog = shutil.which("iverilog")
    vvp = shutil.which("vvp")
    if not iverilog or not vvp:
        parser.error("Icarus iverilog and vvp are required")
    image = build / "tb_navigator_audio_tx.vvp"
    compile_cmd = [iverilog, "-g2012", "-s", "tb_navigator_audio_tx", "-o", str(image),
                   str(TB), str(FIFO), str(SERIALIZER), str(WRAPPER)]
    compiled = subprocess.run(compile_cmd, cwd=ROOT, capture_output=True, text=True, check=False)
    (evidence / "compile.stdout.log").write_text(compiled.stdout, encoding="utf-8")
    (evidence / "compile.stderr.log").write_text(compiled.stderr, encoding="utf-8")
    result: dict[str, Any] = {
        "task": "P9-T03-wrapper-contract",
        "run_id": args.run_id,
        "bound_snapshot": {
            "head": git_ref("HEAD"),
            "origin_main": git_ref("origin/main"),
            "tree_policy": "uncommitted shared-tree snapshot; exact tested source hashes are recorded below",
            "spec_sha256": {
                str(path.relative_to(ROOT)): sha256(path) for path in (
                    ROOT / "docs/spec/11_AUDIO_PLAYBACK.md",
                    ROOT / "docs/spec/implementation/M11_P9_T03_NAVIGATOR_TX.md",
                    ROOT / "docs/TTS_DEVELOPMENT_PLAN.md",
                    ROOT / "docs/AGENT_DEVELOPMENT_PLAN.md",
                    ROOT / "docs/verification/TEST_PLAN.md",
                ) if path.is_file()
            },
        },
        "model_scope": "functional FIFO stand-in; no vendor-XPM or metastability claim",
        "contract": "navigator-tx-wav-v1; status tag E; DRAIN_INPUT is control bit29 and requires ARM+STOP; deployable=false",
        "compile_command": compile_cmd,
        "compile_exit_code": compiled.returncode,
    }
    if compiled.returncode != 0:
        result["status"] = "FAIL"
        result["stage"] = "compile"
        write_json(evidence / "summary.json", result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1

    trace = evidence / "wrapper_serial.csv"
    sim_cmd = [vvp, str(image), f"+TRACE={trace}"]
    sim = subprocess.run(sim_cmd, cwd=ROOT, capture_output=True, text=True, check=False)
    (evidence / "simulation.stdout.log").write_text(sim.stdout, encoding="utf-8")
    (evidence / "simulation.stderr.log").write_text(sim.stderr, encoding="utf-8")
    result["simulation_command"] = sim_cmd
    result["simulation_exit_code"] = sim.returncode
    controller_checks: dict[str, Any] = {}
    stop_match = re.search(
        r"PASS STOP_DRAIN target=(\d+) sent_prefix=(\d+) tail_start=(\d+) "
        r"tail_consumed=(\d+) fifo_writes_after_stop=(\d+) status=([0-9a-fA-F]+)", sim.stdout)
    retry_match = re.search(r"PASS RETRY frames=(\d+) status=([0-9a-fA-F]+)", sim.stdout)
    tail_match = re.search(
        r"PASS MALFORMED_TAIL fault=(\d+) stopped_muted=(\d+) drained=(\d+) count=(\d+)", sim.stdout)
    controller_checks["stop_drain"] = ({
        "status": "PASS", "target_frames": int(stop_match.group(1)),
        "frozen_sent_prefix": int(stop_match.group(2)), "tail_first_ordinal": int(stop_match.group(3)),
        "tail_frames_consumed": int(stop_match.group(4)),
        "fifo_writes_after_stop": int(stop_match.group(5)), "final_status_hex": stop_match.group(6),
    } if stop_match else {"status": "FAIL", "reason": "missing PASS STOP_DRAIN log marker"})
    controller_checks["retry"] = ({
        "status": "PASS", "frames": int(retry_match.group(1)), "final_status_hex": retry_match.group(2),
    } if retry_match else {"status": "FAIL", "reason": "missing PASS RETRY log marker"})
    controller_checks["malformed_tail"] = ({
        "status": "PASS", "fault": bool(int(tail_match.group(1))),
        "stopped_muted": bool(int(tail_match.group(2))), "drained": bool(int(tail_match.group(3))),
        "sent_frames": int(tail_match.group(4)),
    } if tail_match else {"status": "FAIL", "reason": "missing PASS MALFORMED_TAIL log marker"})
    result["controller_checks"] = controller_checks
    if sim.returncode == 0:
        import sys
        sys.path.insert(0, str(ROOT / "pl/tb/audio"))
        from i2s_tx_oracle import LogicalFrame, PinSample, validate_serial_frames
        with trace.open("r", encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        expected = [LogicalFrame(0, -32768, 32767), LogicalFrame(1, 0x1234, -0x2345),
                    LogicalFrame(2, -1, 0), LogicalFrame(3, 0x55AA, -0x55AA, True)]
        samples = [PinSample(i, int(row["lrck"]), int(row["sd"])) for i, row in enumerate(rows[:256])]
        try:
            if len(rows) != 257:
                raise AssertionError(f"expected 257 pin samples including drain boundary; got {len(rows)}")
            validate_serial_frames(samples, expected)
            boundary = rows[-1]
            if int(boundary["lrck"]) != 0 or int(boundary["sd"]) != 0:
                raise AssertionError("terminal trace boundary must be left slot with idle-low SD")
            result["serial_oracle"] = {"status": "PASS", "payload_samples": 256,
                                       "terminal_boundary_sample": 256, "decoded_frames": 4}
            result["status"] = "PASS" if all(check["status"] == "PASS" for check in controller_checks.values()) else "FAIL"
        except AssertionError as exc:
            result["serial_oracle"] = {"status": "FAIL", "error": str(exc)}
            result["status"] = "FAIL"
    else:
        result["status"] = "FAIL"
        result["stage"] = "simulation"
    result["sha256"] = {str(path.relative_to(ROOT)): sha256(path)
                        for path in (TB, FIFO, SERIALIZER, WRAPPER,
                                     ROOT / "pl/tb/audio/i2s_tx_oracle.py", Path(__file__).resolve())}
    write_json(evidence / "summary.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
