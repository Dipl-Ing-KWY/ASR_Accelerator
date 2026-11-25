#!/usr/bin/env python3
"""Run the virtual finite MIC dispatch contract with real portable cores."""

import argparse
import json
import os
from pathlib import Path
import platform
import sys

from run_p2_004_mic_capture_facts import DRIVER, GENERATOR, PROFILE, ROOT, record_step, sha256


DRIVER_UNITS = ("asr_mic_finite_dispatch", "asr_mic_capture_facts", "asr_mic_finite_session",
                "asr_audio_period")
TEST = ROOT / "tests/dma/mock/test_mic_finite_dispatch.c"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--cc", default=os.environ.get("CC", "cc"))
    parser.add_argument("--cflag", action="append", default=[])
    args = parser.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    generated = out / "generated"
    header = generated / "asr_mic_finite_board_generated.h"
    binary = out / ("mic_finite_dispatch.exe" if os.name == "nt" else "mic_finite_dispatch")
    sources = [DRIVER / f"{unit}.c" for unit in DRIVER_UNITS] + [TEST]
    inputs = sources + [DRIVER / f"{unit}.h" for unit in DRIVER_UNITS]
    inputs += [PROFILE, GENERATOR, Path(__file__).resolve(),
               Path(__file__).with_name("run_p2_004_mic_capture_facts.py").resolve()]
    evidence = {
        "scope": "synthetic provider and CSR, actual portable period/session/facts/dispatch code",
        "environment": {"platform": platform.platform(), "python": platform.python_version()},
        "sources": {path.relative_to(ROOT).as_posix(): sha256(path) for path in inputs},
        "steps": [],
    }
    passed = record_step(out, evidence, "generate", [sys.executable, GENERATOR,
                         "--profile", PROFILE, "--output-dir", generated])
    if passed and (not header.is_file() or sha256(PROFILE) not in header.read_text(encoding="utf-8")):
        evidence["error"] = "missing generated header or source SHA-256"
        passed = False
    if passed:
        evidence["generated_header_sha256"] = sha256(header)
        passed = record_step(out, evidence, "compiler", [args.cc, "--version"])
    if passed:
        passed = record_step(out, evidence, "compile", [args.cc, "-std=c11", "-pedantic", "-Wall",
                             "-Wextra", "-Werror", *args.cflag, "-I", DRIVER, "-I", generated,
                             *sources, "-o", binary])
    if passed:
        passed = record_step(out, evidence, "test", [binary], "PASS mic finite dispatch ALL")
    evidence["status"] = "PASS" if passed else "FAIL"
    (out / "results.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
