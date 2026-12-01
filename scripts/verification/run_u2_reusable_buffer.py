#!/usr/bin/env python3
"""Compile and run the U2 PS-private reusable-buffer contract test."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--cxx", default="g++")
    args = parser.parse_args()
    out, build = args.output_dir.resolve(), args.build_dir.resolve()
    if out == build or out in build.parents or build in out.parents:
        raise ValueError("output and build directories must be separate")
    out.mkdir(parents=True, exist_ok=False)
    build.mkdir(parents=True, exist_ok=False)
    table = '''
static const Phase out_phases[] = {{true, 0, 4, 8, 4}, {false, 0, 4, 12, 8}};
static const Phase ffn3_phases[] = {{true, 0, 4, 8, 4}, {false, 0, 4, 12, 8}};
static const Work out_works[] = {{0, 20, 8, 0, 0, 1, 2}};
static const Work ffn3_works[] = {{0, 20, 8, 0, 0, 1, 2}};
static const Profile out_profile = {1, 4, 2, 4, 8, 4, 2, 0, 20, 8, 8,
    out_works, 1, out_phases, 2, "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"};
static const Profile ffn3_profile = {1, 4, 2, 4, 8, 4, 2, 0, 20, 8, 8,
    ffn3_works, 1, ffn3_phases, 2, "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"};
'''
    (build / "hal_projection_tables.inc").write_text(table, encoding="ascii")
    sources = [ROOT / "tests/dma/mock/test_u2_reusable_buffer.cc",
               ROOT / "ps/pl_hal/job_planner.cc"]
    binary = build / ("test_u2_reusable_buffer.exe" if sys.platform == "win32" else "test_u2_reusable_buffer")
    compile_cmd = [args.cxx, "-std=c++11", "-Wall", "-Wextra", "-Werror", "-pedantic",
                   "-I", str(ROOT / "ps/pl_hal"), "-I", str(ROOT / "ps/ort_custom_op"), "-I", str(build),
                   *map(str, sources), "-o", str(binary)]
    compiled = subprocess.run(compile_cmd, text=True, capture_output=True)
    (out / "compile.log").write_text(compiled.stdout + compiled.stderr, encoding="utf-8")
    test = None
    if compiled.returncode == 0:
        test = subprocess.run([str(binary)], text=True, capture_output=True)
        (out / "test.log").write_text(test.stdout + test.stderr, encoding="utf-8")
    result = {
        "status": "PASS" if compiled.returncode == 0 and test and test.returncode == 0 else "FAIL",
        "scope": "small deterministic API test for PS buffer identity/exclusivity/alternating A-Za; full T5 independent byte oracle is separate",
        "platform": platform.platform(), "python": sys.version,
        "compile_command": compile_cmd, "compile_exit": compiled.returncode,
        "test_exit": None if test is None else test.returncode,
        "test_stdout": "" if test is None else test.stdout,
        "source_sha256": {str(path.relative_to(ROOT)): sha(path) for path in sources},
        "header_sha256": sha(ROOT / "ps/pl_hal/job_planner.h"),
        "profile_fixture_sha256": sha(build / "hal_projection_tables.inc"),
    }
    (out / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
