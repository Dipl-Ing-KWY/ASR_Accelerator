#!/usr/bin/env python3
"""Exercise the offline fixed-projection adapter in a real ONNX Runtime session."""

import argparse
import json
from pathlib import Path
import platform
import shutil
import sys

from run_p2_004_mic_capture_facts import ROOT, record_step, sha256


TEST_DIR = ROOT / "tests/ps_only/runtime/custom_op"
HAL_DIR = ROOT / "ps/pl_hal"
OP_DIR = ROOT / "ps/ort_custom_op"
INCLUDE = ROOT / "ps/include"
APP = ROOT / "ps/app"
BUNDLE = ROOT / "model/prepared/20261123-navigator-8x8-reference"
PROJECTION_CONFIG = ROOT / "configs/model_preparation/fixed_projection_reference.json"
TABLES = ROOT / "scripts/model_preparation/generate_hal_projection_tables.py"
FIXTURES = TEST_DIR / "make_fixed_projection_backend_fixtures.py"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--ort-sdk", required=True, type=Path)
    parser.add_argument("--cxx", required=True)
    args = parser.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    sdk = args.ort_sdk.resolve()
    windows = sys.platform == "win32"
    if windows:
        runtime_files = [sdk / "lib/onnxruntime.dll", sdk / "lib/onnxruntime_providers_shared.dll"]
        link = [sdk / "lib/onnxruntime.lib"]
        link_flags = ["-static"]
    else:
        runtime_files = [sdk / "lib/libonnxruntime.so"]
        link = ["-L", sdk / "lib", "-lonnxruntime"]
        link_flags = ["-pthread", "-Wl,-rpath,$ORIGIN"]
    sources = [OP_DIR / "fixed_projection_op.cc", HAL_DIR / "job_planner.cc",
               HAL_DIR / "host_projection_backend.cc",
               APP / "runtime/inference_worker.cc", APP / "audio/wave_queue.cc",
               TEST_DIR / "test_fixed_projection_backend.cc"]
    fixtures_dir = out / "fixtures"
    binary = out / ("test_fixed_projection_backend.exe" if windows else "test_fixed_projection_backend")
    paths = [*sources, FIXTURES, TABLES, PROJECTION_CONFIG, BUNDLE / "manifest.json",
             INCLUDE / "asr_fixed_projection_backend.h", OP_DIR / "fixed_projection_op.h",
             HAL_DIR / "job_planner.h", HAL_DIR / "host_projection_backend.h",
             INCLUDE / "audio_types.h", APP / "runtime/inference_worker.h",
             APP / "audio/wave_queue.h",
             ROOT / "docs/spec/implementation/M4_FIXED_ORT_RUN_BINDING.md",
             ROOT / "docs/spec/implementation/M4_RUN_CONTEXT_CANCEL.md",
             ROOT / "docs/spec/implementation/M4_P5_001_FIXED_PROJECTION_BACKEND.md",
             Path(__file__).resolve()]
    evidence = {
        "scope": "true ORT CPU session with explicit synthetic HAL backend, deployable=false",
        "environment": {"platform": platform.platform(), "python": platform.python_version()},
        "sources": {path.relative_to(ROOT).as_posix(): sha256(path) for path in paths},
        "ort_runtime": {str(path): sha256(path) for path in runtime_files},
        "steps": [],
    }
    passed = record_step(out, evidence, "fixtures", [sys.executable, FIXTURES,
                         "--output-dir", fixtures_dir])
    if passed:
        passed = record_step(out, evidence, "generate", [sys.executable, TABLES, "--bundle", BUNDLE,
                             "--output", out / "hal_projection_tables.inc"])
    if passed:
        passed = record_step(out, evidence, "generate_codec", [sys.executable, TABLES, "--bundle", BUNDLE,
                             "--codec", "--output", out / "host_projection_codec.inc"])
    if passed:
        passed = record_step(out, evidence, "generate_adapter", [sys.executable, TABLES, "--bundle", BUNDLE,
                             "--adapter", "--output", out / "fixed_projection_op_shapes.inc"])
    if passed:
        evidence["generated_table_sha256"] = sha256(out / "hal_projection_tables.inc")
        evidence["generated_codec_sha256"] = sha256(out / "host_projection_codec.inc")
        evidence["generated_adapter_sha256"] = sha256(out / "fixed_projection_op_shapes.inc")
        passed = record_step(out, evidence, "compiler", [args.cxx, "--version"])
    if passed:
        passed = record_step(out, evidence, "compile", [args.cxx, "-std=c++17", "-O2", "-Wall",
                             "-Wextra", "-Werror", "-pedantic", "-isystem", sdk / "include",
                             "-I", INCLUDE, "-I", OP_DIR, "-I", HAL_DIR, "-I", out,
                             "-I", APP / "runtime", "-I", APP / "audio",
                             *link_flags, *sources, *link, "-o", binary])
    if passed:
        for lib in runtime_files:
            shutil.copy2(lib, out / lib.name)
        passed = record_step(out, evidence, "test", [binary, fixtures_dir], "PASS fixed projection backend ALL")
    evidence["status"] = "PASS" if passed else "FAIL"
    (out / "results.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
