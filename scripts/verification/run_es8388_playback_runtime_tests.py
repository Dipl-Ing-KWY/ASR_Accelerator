#!/usr/bin/env python3
"""Compile and run the ENABLE_PLAYBACK ES8388 open-drain BFM test."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
TB = ROOT / "pl/tb/audio/tb_es8388_playback_runtime.sv"
DUT = ROOT / "pl/rtl/audio/es8388_capture_init.sv"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_ref(ref: str) -> str:
    result = subprocess.run(["git", "rev-parse", ref], cwd=ROOT, capture_output=True,
                            text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else "UNAVAILABLE"


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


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
    image = build / "tb_es8388_playback_runtime.vvp"
    compile_command = [iverilog, "-g2012", "-s", "tb_es8388_playback_runtime",
                       "-o", str(image), str(TB), str(DUT)]
    compiled = subprocess.run(compile_command, cwd=ROOT, capture_output=True, text=True, check=False)
    (evidence / "compile.stdout.log").write_text(compiled.stdout, encoding="utf-8")
    (evidence / "compile.stderr.log").write_text(compiled.stderr, encoding="utf-8")
    summary: dict[str, Any] = {
        "task": "P9-T03-ES8388-playback-init",
        "run_id": args.run_id,
        "bound_snapshot": {
            "head": git_ref("HEAD"),
            "origin_main": git_ref("origin/main"),
            "tree_policy": "uncommitted shared-tree snapshot; tested inputs bound by hashes below",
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
        "compile_command": compile_command,
        "compile_exit_code": compiled.returncode,
        "tested_behavior": [
            "ENABLE_PLAYBACK=1 initialization with 30 expected register writes, 90 independently observed ACKs, and 30 STOPs",
            "runtime dac_play=1 sends ES8388 R19=0x32; dac_unmuted changes only after successful STOP and settle",
            "runtime dac_play=0 sends ES8388 R19=0x36; dac_unmuted changes only after successful STOP and settle",
            "no repeated runtime writes while request and acknowledged state agree",
        ],
        "ack_count_note": "RTL ack_count is 6-bit saturating at 63; I2C BFM independently observes all ACK pulses.",
        "source_sha256": {str(path.relative_to(ROOT)): sha256(path)
                          for path in (TB, DUT, Path(__file__).resolve())},
    }
    if compiled.returncode != 0:
        summary["status"] = "FAIL"
        summary["stage"] = "compile"
        write_json(evidence / "summary.json", summary)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 1
    run_command = [vvp, str(image)]
    run = subprocess.run(run_command, cwd=ROOT, capture_output=True, text=True, check=False)
    (evidence / "simulation.stdout.log").write_text(run.stdout, encoding="utf-8")
    (evidence / "simulation.stderr.log").write_text(run.stderr, encoding="utf-8")
    summary["simulation_command"] = run_command
    summary["simulation_exit_code"] = run.returncode
    summary["status"] = "PASS" if run.returncode == 0 and "PASS: ENABLE_PLAYBACK" in run.stdout else "FAIL"
    write_json(evidence / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
