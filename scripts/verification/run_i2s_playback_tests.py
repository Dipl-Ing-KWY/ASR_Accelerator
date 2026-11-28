#!/usr/bin/env python3
"""Independent I2S serializer oracle and optional RTL runner for P9-T03."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
TB_DIR = ROOT / "pl/tb/audio"
FIXTURE = TB_DIR / "fixtures/i2s_tx_frames.json"
TB_SOURCE = TB_DIR / "tb_i2s_playback.sv"
sys.path.insert(0, str(TB_DIR))
from i2s_tx_oracle import LogicalFrame, OracleFailure, validate_accepted_frames, validate_axi_stability, validate_drain_trace  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def git_ref(ref: str) -> str:
    result = subprocess.run(["git", "rev-parse", ref], cwd=ROOT, capture_output=True,
                            text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else "UNAVAILABLE"


def run_oracle_tests(evidence_dir: Path) -> tuple[int, str]:
    command = [
        sys.executable, "-m", "unittest", "discover", "-s", "pl/tb/audio",
        "-p", "test_i2s_tx_oracle.py", "-v",
    ]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    log = result.stdout + result.stderr
    (evidence_dir / "oracle-tests.log").write_text(log, encoding="utf-8")
    return result.returncode, log


def load_frames(fixture: dict[str, Any], indices: list[int], *, mark_final: bool | None = None) -> list[LogicalFrame]:
    result = []
    for output_seq, source_index in enumerate(indices):
        row = fixture["frames"][source_index]
        is_last = bool(row["last"])
        if mark_final is not None and output_seq == len(indices) - 1:
            is_last = mark_final
        result.append(LogicalFrame(output_seq, int(row["left"]), int(row["right"]), is_last))
    return result


def read_csv(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def compile_and_run(dut: Path, extra_sources: list[Path], evidence_dir: Path,
                    build_dir: Path, fixture: dict[str, Any]) -> dict[str, Any]:
    iverilog = shutil.which("iverilog")
    vvp = shutil.which("vvp")
    if not iverilog or not vvp:
        raise OracleFailure("Icarus iverilog and vvp must both be on PATH for RTL execution")
    if not dut.is_file():
        raise OracleFailure(f"DUT source does not exist: {dut}")
    build_dir.mkdir(parents=True, exist_ok=False)
    raw_dir = evidence_dir / "raw"
    raw_dir.mkdir()
    vector_file = evidence_dir / "i2s_tx_frames.mem"
    vector_file.write_text(
        "".join(f"{int(frame['frame_data_hex'], 16):08x} {int(bool(frame['last']))}\n"
                for frame in fixture["frames"]),
        encoding="ascii",
    )
    image = build_dir / "tb_i2s_playback.vvp"
    compile_command = [
        iverilog, "-g2012", "-s", "tb_i2s_playback", "-o", str(image),
        str(TB_SOURCE), str(dut), *(str(source) for source in extra_sources),
    ]
    compiled = subprocess.run(compile_command, cwd=ROOT, capture_output=True, text=True, check=False)
    (evidence_dir / "compile.stdout.log").write_text(compiled.stdout, encoding="utf-8")
    (evidence_dir / "compile.stderr.log").write_text(compiled.stderr, encoding="utf-8")
    if compiled.returncode:
        return {"status": "FAIL", "stage": "compile", "exit_code": compiled.returncode,
                "command": compile_command}

    scenarios = {
        "normal": (load_frames(fixture, [0, 1, 2, 3]), "done"),
        "empty_before_tlast": (load_frames(fixture, [0], mark_final=False), "fault"),
        "stop_wins_on_final": (load_frames(fixture, [0], mark_final=True), "stopped"),
    }
    results = {}
    for scenario, (expected_frames, terminal) in scenarios.items():
        trace_base = raw_dir / scenario
        command = [
            vvp, str(image), f"+VECTORS={vector_file}", f"+TRACE_BASE={trace_base}",
            f"+SCENARIO={scenario}", f"+POISON={fixture['post_tlast_poison']['frame_data_hex']}",
        ]
        run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
        (raw_dir / f"{scenario}.stdout.log").write_text(run.stdout, encoding="utf-8")
        (raw_dir / f"{scenario}.stderr.log").write_text(run.stderr, encoding="utf-8")
        if run.returncode:
            results[scenario] = {"status": "FAIL", "exit_code": run.returncode, "command": command}
            continue
        trace_path = raw_dir / f"{scenario}_{scenario}.csv"
        axis_path = raw_dir / f"{scenario}_{scenario}_axis.csv"
        rows = read_csv(trace_path)
        transactions = read_csv(axis_path)
        drain = validate_drain_trace(rows, expected_frames, terminal=terminal)
        stalls = validate_axi_stability(transactions)
        validate_accepted_frames(transactions, expected_frames)
        results[scenario] = {
            "status": "PASS", "exit_code": run.returncode, "command": command,
            "terminal": terminal, "drain": drain, "axis_stall_cycles": stalls,
            "trace": str(trace_path), "axis_trace": str(axis_path),
        }
    return {
        "status": "PASS" if all(row["status"] == "PASS" for row in results.values()) else "FAIL",
        "dut": str(dut.resolve()), "dut_sha256": sha256(dut),
        "testbench_sha256": sha256(TB_SOURCE), "compile_command": compile_command,
        "scenarios": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--dut", type=Path, help="optional frozen RTL leaf; omitted means oracle-only")
    parser.add_argument("--extra-source", action="append", default=[], type=Path)
    parser.add_argument("--build-dir", type=Path, help="generated simulator output under build/")
    args = parser.parse_args()
    evidence_dir = (ROOT / args.evidence_dir).resolve() if not args.evidence_dir.is_absolute() else args.evidence_dir.resolve()
    if evidence_dir.exists():
        parser.error("evidence-dir must be a new path")
    evidence_dir.mkdir(parents=True)
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    shutil.copyfile(FIXTURE, evidence_dir / "i2s_tx_frames.json")
    test_exit, test_log = run_oracle_tests(evidence_dir)
    summary: dict[str, Any] = {
        "task": "P9-T03",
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
        "oracle_contract": fixture["contract"],
        "fixture_sha256": sha256(FIXTURE),
        "verification_source_sha256": {
            str(path.relative_to(ROOT)): sha256(path) for path in (
                TB_SOURCE, FIXTURE, TB_DIR / "i2s_tx_oracle.py",
                TB_DIR / "test_i2s_tx_oracle.py", Path(__file__).resolve(),
            )
        },
        "oracle_tests": {"status": "PASS" if test_exit == 0 else "FAIL", "exit_code": test_exit,
                         "count": test_log.count(" ... ok"), "evidence": "oracle-tests.log"},
        "dut_execution": "NOT_RUN_CONTRACT_ONLY" if args.dut is None else "PENDING",
    }
    status = test_exit == 0
    if status and args.dut is not None:
        if args.build_dir is None:
            parser.error("--build-dir is required when --dut is specified")
        build_dir = args.build_dir if args.build_dir.is_absolute() else ROOT / args.build_dir
        sim = compile_and_run(args.dut.resolve(), [path.resolve() for path in args.extra_source],
                              evidence_dir, build_dir.resolve(), fixture)
        summary["dut_execution"] = sim
        status = sim.get("status") == "PASS"
    write_json(evidence_dir / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if status else 1


if __name__ == "__main__":
    raise SystemExit(main())
