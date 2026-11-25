#!/usr/bin/env python3
"""Compile and run spec-derived synthetic M2 host tests with the pinned clang++."""

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = ROOT / "tests/ps_only/preprocessing"
AUDIO_DIR = ROOT / "ps/app/audio"
INCLUDE_DIR = ROOT / "ps/include"
UPSTREAM_DIR = ROOT / "third_party/src/sherpa_resample_5572246"
PINNED_CLANG = (
    ROOT / "build" / "host" / "llvm-mingw-20260616" /
    "llvm-mingw-20260616-ucrt-x86_64" / "bin" / "clang++.exe"
)
PROFILE = {
    "name": "synthetic-m2-host-v0.3",
    "deployable": False,
    "capture_rate_hz": 48000,
    "model_rate_hz": 16000,
    "cutoff_hz": 7600,
    "num_zeros": 6,
    "pcm_valid_bits": 24,
    "resampler_revision": "5572246253d4ac994250d2e6686c9ffdbd72207a",
}


def find_clang():
    if PINNED_CLANG.is_file():
        return str(PINNED_CLANG)
    return shutil.which("clang++") or shutil.which("clang++.exe")


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def execute(label, command, output_dir, timeout_s):
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    child_env = os.environ.copy()
    target_bin = PINNED_CLANG.parents[1] / "x86_64-w64-mingw32" / "bin"
    runtime_paths = [str(PINNED_CLANG.parent), str(target_bin)]
    child_env["PATH"] = os.pathsep.join(
        [entry for entry in runtime_paths if Path(entry).is_dir()] +
        [child_env.get("PATH", "")]
    )
    try:
        result = subprocess.run(
            [str(part) for part in command],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            timeout=timeout_s,
            check=False,
            env=child_env,
        )
        status = "PASS" if result.returncode == 0 else "FAIL"
        stdout, stderr, exit_code, error = result.stdout, result.stderr, result.returncode, None
    except subprocess.TimeoutExpired as exc:
        status = "FAIL"
        stdout = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        stderr += f"\nTimed out after {timeout_s}s\n"
        exit_code, error = None, "timeout"

    stem = output_dir / label
    stem.with_suffix(".stdout.txt").write_text(stdout, encoding="utf-8")
    stem.with_suffix(".stderr.txt").write_text(stderr, encoding="utf-8")
    return {
        "label": label,
        "command": [str(part) for part in command],
        "working_directory": str(ROOT),
        "started_utc": started,
        "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "exit_code": exit_code,
        "status": status,
        "error": error,
        "stdout_file": stem.with_suffix(".stdout.txt").name,
        "stderr_file": stem.with_suffix(".stderr.txt").name,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--timeout", type=int, default=90)
    args = parser.parse_args()
    run_id = args.run_id or dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", run_id):
        parser.error("--run-id must start with a letter or digit and contain only letters, digits, '.', '_' or '-'")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")

    build_dir = ROOT / "build/tests" / ("audio_preprocessing_" + run_id)
    report_dir = ROOT / "reports/P2-003" / run_id
    if build_dir.exists() or report_dir.exists():
        parser.error("run ID already exists in build/tests or reports/P2-003")
    build_dir.mkdir(parents=True)
    report_dir.mkdir(parents=True)

    clang = find_clang()
    tests = [
        ("pcm_normalizer", [
            TEST_DIR / "test_pcm_normalizer.cpp", AUDIO_DIR / "pcm_normalizer.cc"],
            "M2.S02 / M02-NUM-001 / T-PRE-01"),
        ("period_ingest", [
            TEST_DIR / "test_period_ingest.cpp", AUDIO_DIR / "period_ingest.cc"],
            "M2.S01 / M02-TM-002 / T-PRE-02, T-PRE-03"),
        ("stream_resampler", [
            TEST_DIR / "test_stream_resampler.cpp", AUDIO_DIR / "stream_resampler.cc",
            UPSTREAM_DIR / "sherpa-onnx/csrc/resample.cc"],
            "M2.S03 / M02-NUM-002 / T-PRE-01, T-PRE-03"),
        ("wave_queue", [
            TEST_DIR / "test_wave_queue.cpp", AUDIO_DIR / "wave_queue.cc"],
            "M2.S04 / M02-TM-003, M02-TM-004, M02-TM-005 / T-PRE-02, T-PRE-03"),
        ("epoch_coordinator", [
            TEST_DIR / "test_epoch_coordinator.cpp", AUDIO_DIR / "audio_epoch_coordinator.cc"],
            "M2.S05 / M02-TM-004, M02-FR-002 / T-PRE-03"),
        ("feature_contract", [
            TEST_DIR / "test_feature_contract.cpp", AUDIO_DIR / "feature_contract.cc"],
            "M2.S06 standalone normalized FeatureConfig comparison / M02-IF-001 / T-PRE-01; live sherpa adapter effective values not exercised"),
        ("audio_frontend", [
            TEST_DIR / "test_audio_frontend.cpp", AUDIO_DIR / "audio_frontend.cc",
            AUDIO_DIR / "audio_epoch_coordinator.cc", AUDIO_DIR / "period_ingest.cc",
            AUDIO_DIR / "pcm_normalizer.cc", AUDIO_DIR / "stream_resampler.cc",
            AUDIO_DIR / "wave_queue.cc", UPSTREAM_DIR / "sherpa-onnx/csrc/resample.cc"],
            "M2.S01–S05 combination / M02-FR-001, M02-TM-002..005 / T-PRE-01..03"),
    ]
    artifact_paths = {
        "test_support": TEST_DIR / "audio_test_support.h",
        "shared_types": INCLUDE_DIR / "audio_types.h",
        "pcm_normalizer_test": TEST_DIR / "test_pcm_normalizer.cpp",
        "pcm_normalizer_header": AUDIO_DIR / "pcm_normalizer.h",
        "pcm_normalizer_source": AUDIO_DIR / "pcm_normalizer.cc",
        "upstream_header": UPSTREAM_DIR / "sherpa-onnx/csrc/resample.h",
        "upstream_source": UPSTREAM_DIR / "sherpa-onnx/csrc/resample.cc",
        "upstream_license": UPSTREAM_DIR / "LICENSE",
    }
    for _label, files, _coverage in tests:
        for path in files:
            artifact_paths[str(path.relative_to(ROOT)).replace("\\", "/")] = path
    missing = [str(path) for path in artifact_paths.values() if not path.is_file()]
    if clang is None or missing:
        manifest = {
            "run_id": run_id,
            "task_id": "P2-003",
            "status": "BLOCKED",
            "profile": PROFILE,
            "profile_sha256": hashlib.sha256(json.dumps(PROFILE, sort_keys=True).encode()).hexdigest(),
            "missing_tool": "clang++" if clang is None else None,
            "missing_files": missing,
            "steps": [],
            "tests": [entry[2] for entry in tests],
        }
        (build_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        shutil.copy2(build_dir / "manifest.json", report_dir / "manifest.json")
        print(json.dumps(manifest, indent=2))
        return 2

    started = dt.datetime.now(dt.timezone.utc).isoformat()
    step_records = []
    for label, sources, _coverage in tests:
        binary = build_dir / ("test_" + label + ".exe")
        compile_command = [
            clang, "-std=c++11", "-Wall", "-Wextra", "-Werror",
            "-pthread", "-static",
            "-I", INCLUDE_DIR, "-I", AUDIO_DIR, "-I", TEST_DIR,
            "-I", UPSTREAM_DIR,
            *sources, "-o", binary,
        ]
        compile_record = execute(label + "_compile", compile_command, build_dir, args.timeout)
        step_records.append(compile_record)
        if compile_record["status"] == "PASS":
            step_records.append(execute(label + "_test", [binary], build_dir, args.timeout))

    status = "PASS" if step_records and all(step["status"] == "PASS" for step in step_records) else "FAIL"
    manifest = {
        "run_id": run_id,
        "task_id": "P2-003",
        "status": status,
        "profile": PROFILE,
        "profile_sha256": hashlib.sha256(json.dumps(PROFILE, sort_keys=True).encode()).hexdigest(),
        "fixture_definition": "Deterministic fixture vectors are generated by the C++ tests; their exact definitions are covered by the test source SHA-256 values.",
        "environment": {"platform": sys.platform, "python": sys.version, "clang++": clang},
        "coverage": {label: coverage for label, _sources, coverage in tests},
        "sha256": {name: sha256_file(path) for name, path in artifact_paths.items()},
        "steps": step_records,
        "started_utc": started,
        "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "limitations": [
            "Synthetic host profile only; deployable=false.",
            "No ARM32, board audio, live Fbank implementation or hardware latency claim.",
            "M2.S06 checks normalized configuration values only; no live sherpa adapter effective-value query is exercised.",
            "Allocation-failure injection and runtime maximum-size stress are not covered.",
        ],
    }
    (build_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    for path in build_dir.iterdir():
        if path.is_file() and (path.name.endswith(".stdout.txt") or path.name.endswith(".stderr.txt")):
            shutil.copy2(path, report_dir / path.name)
    shutil.copy2(build_dir / "manifest.json", report_dir / "manifest.json")
    print(json.dumps(manifest, indent=2))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
