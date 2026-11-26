#!/usr/bin/env python3
"""Verify reusable HAL packet templates against frozen P3-002 packet oracles."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--cxx", default="g++")
    parser.add_argument("--python", default=sys.executable,
                        help="Python interpreter with the locked model-preparation dependencies")
    args = parser.parse_args()
    out, build = args.output_dir.resolve(), args.build_dir.resolve()
    if out == build or out in build.parents or build in out.parents:
        raise ValueError("output and build directories must be separate")
    out.mkdir(parents=True, exist_ok=False)
    build.mkdir(parents=True, exist_ok=False)
    fixture_build = build / "fixture"
    fixture_report = out / "fixture-report"
    prepare = [args.python, str(ROOT / "scripts/verification/run_p3_002_hal.py"),
               "--output-dir", str(fixture_report), "--build-dir", str(fixture_build),
               "--cxx", args.cxx]
    env = __import__("os").environ.copy()
    compiler_path = Path(args.cxx)
    if compiler_path.is_file():
        compiler_dir = compiler_path.resolve().parent
        env["PATH"] = str(compiler_dir) + __import__("os").pathsep + env.get("PATH", "")
    fixture_run = subprocess.run(prepare, text=True, capture_output=True, env=env)
    (out / "fixture-prepare.log").write_text(fixture_run.stdout + fixture_run.stderr, encoding="utf-8")
    fixture_result_path = fixture_report / "result.json"
    fixture_result = json.loads(fixture_result_path.read_text(encoding="utf-8")) if fixture_result_path.exists() else {}
    fixture_retry = None
    if fixture_run.returncode and sys.platform == "win32" and fixture_result.get("compile_exit") == 0 and compiler_path.is_file():
        # LLVM-MinGW's libc++ DLLs are not resolved from PATH by every Windows
        # launcher configuration. Put the locked runtime beside this throwaway EXE,
        # then rerun the legacy fixture oracle and require an actual PASS.
        for name in ("libc++.dll", "libunwind.dll"):
            source = compiler_path.resolve().parent / name
            if source.is_file():
                shutil.copy2(source, fixture_build / name)
        legacy_exe = fixture_build / ("test_hal.exe" if sys.platform == "win32" else "test_hal")
        fixture_retry = subprocess.run([str(legacy_exe), str(fixture_build)], text=True,
                                       capture_output=True, env=env)
        (out / "fixture-retry.log").write_text(fixture_retry.stdout + fixture_retry.stderr, encoding="utf-8")
    fixture_pass = fixture_run.returncode == 0 or (fixture_retry is not None and fixture_retry.returncode == 0)
    if not fixture_pass:
        (out / "result.json").write_text(json.dumps({"status": "FAIL", "step": "fixture_prepare",
            "exit": fixture_run.returncode,
            "retry_exit": None if fixture_retry is None else fixture_retry.returncode}, indent=2) + "\n", encoding="utf-8")
        return fixture_run.returncode

    sources = [ROOT / "tests/dma/mock/test_hal_prepared_job_reuse.cc", ROOT / "ps/pl_hal/job_planner.cc"]
    binary = build / ("test_hal_prepared_job_reuse.exe" if sys.platform == "win32" else "test_hal_prepared_job_reuse")
    compile_cmd = [args.cxx, "-std=c++11", "-Wall", "-Wextra", "-Werror", "-pedantic",
                   "-I", str(ROOT / "ps/pl_hal"), "-I", str(fixture_build),
                   *map(str, sources), "-o", str(binary)]
    if sys.platform == "win32":
        compile_cmd.insert(1, "-static")
    compiled = subprocess.run(compile_cmd, text=True, capture_output=True)
    (out / "compile.log").write_text(compiled.stdout + compiled.stderr, encoding="utf-8")
    test = None
    if compiled.returncode == 0:
        test = subprocess.run([str(binary), str(fixture_build)], text=True, capture_output=True)
        (out / "test.log").write_text(test.stdout + test.stderr, encoding="utf-8")
    status = "PASS" if compiled.returncode == 0 and test and test.returncode == 0 else "FAIL"
    report = {
        "status": status,
        "scope": "host packet-template reuse; source tensors and immutable template ownership; no ORT/device/DMA",
        "platform": platform.platform(),
        "python": sys.version,
        "compile_command": compile_cmd,
        "compile_exit": compiled.returncode,
        "test_exit": None if test is None else test.returncode,
        "test_stdout": "" if test is None else test.stdout,
        "source_sha256": {str(path.relative_to(ROOT)): sha(path) for path in sources},
        "header_sha256": sha(ROOT / "ps/pl_hal/job_planner.h"),
        "fixture_result_sha256": sha(fixture_report / "result.json"),
        "fixture_setup_test_exit": fixture_result.get("test_exit"),
        "fixture_setup_retry_exit": None if fixture_retry is None else fixture_retry.returncode,
        "fixture_setup_note": "P3 legacy fixture oracle rerun passed with locked LLVM-MinGW runtime DLLs beside executable" if fixture_retry is not None else "P3 fixture generator and legacy test passed",
        "generated_table_sha256": sha(fixture_build / "hal_projection_tables.inc"),
        "fixture_header_sha256": sha(fixture_build / "fixture.h"),
    }
    (out / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
