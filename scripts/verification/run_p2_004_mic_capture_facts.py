#!/usr/bin/env python3
"""Build and validate the finite MIC facts bridge with an independent C oracle."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
DRIVER = ROOT / "ps/driver"
PROFILE = ROOT / "configs/verification/mic_finite_board_test.json"
GENERATOR = ROOT / "scripts/model_preparation/generate_mic_finite_board_profile.py"
TEST = ROOT / "tests/dma/mock/test_mic_capture_facts.c"
SOURCES = (DRIVER / "asr_mic_capture_facts.c", TEST)
HEADERS = (DRIVER / "asr_mic_capture_facts.h", DRIVER / "asr_mic_finite_session.h",
           DRIVER / "asr_audio_period.h")
SUCCESS = "PASS mic capture facts ALL"


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def record_step(out, evidence, name, command, marker=None):
    command = [str(part) for part in command]
    try:
        run = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, timeout=90, check=False)
        output = run.stdout.decode(errors="replace")
        status = run.returncode
    except subprocess.TimeoutExpired as exc:
        output = (exc.stdout or b"").decode(errors="replace") + "\nTIMEOUT\n"
        status = 124
    except OSError as exc:
        output = f"{exc}\n"
        status = 127
    if status == 0 and marker and marker not in output.splitlines():
        output += f"\nMissing success marker: {marker}\n"
        status = 1
    log = f"{name}.log"
    (out / log).write_text(output, encoding="utf-8")
    print(output, end="")
    evidence["steps"].append({"command": command, "exit_code": status, "log": log})
    return status == 0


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
    binary = out / ("mic_capture_facts.exe" if os.name == "nt" else "mic_capture_facts")
    paths = (*SOURCES, *HEADERS, PROFILE, GENERATOR, Path(__file__).resolve())
    evidence = {
        "scope": "synthetic read-only CSR and stop evidence, no hardware access",
        "environment": {"platform": platform.platform(), "python": platform.python_version()},
        "sources": {},
        "steps": [],
    }
    missing = [str(path.relative_to(ROOT)) for path in paths if not path.is_file()]
    if missing:
        evidence["missing"] = missing
        print("Missing inputs: " + ", ".join(missing), file=sys.stderr)
        passed = False
    else:
        evidence["sources"] = {path.relative_to(ROOT).as_posix(): sha256(path) for path in paths}
        passed = record_step(out, evidence, "generate", [sys.executable, GENERATOR,
                             "--profile", PROFILE, "--output-dir", generated])
        if passed and (not header.is_file() or sha256(PROFILE) not in header.read_text(encoding="utf-8")):
            evidence["error"] = "missing generated header or source SHA-256"
            passed = False
        if passed:
            evidence["generated_header_sha256"] = sha256(header)
            passed = record_step(out, evidence, "compiler", [args.cc, "--version"])
        if passed:
            passed = record_step(out, evidence, "compile", [args.cc, "-std=c11", "-pedantic",
                                 "-Wall", "-Wextra", "-Werror", *args.cflag, "-I", DRIVER,
                                 "-I", generated, *SOURCES, "-o", binary])
        if passed:
            passed = record_step(out, evidence, "test", [binary], SUCCESS)
    evidence["status"] = "PASS" if passed else "FAIL"
    (out / "results.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
