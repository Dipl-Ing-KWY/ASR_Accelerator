#!/usr/bin/env python3
"""Run the synthetic M1.S01/S02/S04 and M2.S02 host/RTL leaf tests."""

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import hashlib


ROOT = Path(__file__).resolve().parents[2]
PROFILE = {"name": "synthetic-host-leaf-tests", "deployable": False}
PINNED_CLANG = (
    ROOT / "build" / "host" / "llvm-mingw-20260616" /
    "llvm-mingw-20260616-ucrt-x86_64" / "bin" / "clang++.exe"
)


def tool(name):
    resolved = shutil.which(name)
    if resolved:
        return resolved
    if os.name == "nt" and not Path(name).suffix:
        resolved = shutil.which(name + ".exe")
    return resolved


def clang_tool():
    if PINNED_CLANG.is_file():
        return str(PINNED_CLANG)
    return tool("clang++")


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def text_output(value):
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value or ""


def execute(label, command, cwd, output_dir, timeout_s):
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
            command,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            timeout=timeout_s,
            check=False,
            env=child_env,
        )
        state = "PASS" if result.returncode == 0 else "FAIL"
        stdout = result.stdout
        stderr = result.stderr
        exit_code = result.returncode
        error = None
    except subprocess.TimeoutExpired as exc:
        state = "FAIL"
        stdout = text_output(exc.stdout)
        stderr = text_output(exc.stderr) + f"\nTimed out after {timeout_s}s\n"
        exit_code = None
        error = "timeout"

    stem = output_dir / label
    stem.with_suffix(".stdout.txt").write_text(stdout, encoding="utf-8")
    stem.with_suffix(".stderr.txt").write_text(stderr, encoding="utf-8")
    return {
        "label": label,
        "command": command,
        "working_directory": str(cwd),
        "started_utc": started,
        "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "exit_code": exit_code,
        "status": state,
        "error": error,
        "stdout_file": stem.with_suffix(".stdout.txt").name,
        "stderr_file": stem.with_suffix(".stderr.txt").name,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", default=None, help="Optional unique output run ID")
    parser.add_argument("--timeout", type=int, default=30)
    args = parser.parse_args()
    run_id = args.run_id or dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", run_id):
        parser.error("--run-id must start with a letter or digit and contain only letters, digits, '.', '_' or '-'")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    output_dir = ROOT / "build" / "tests" / ("audio_leaf_" + run_id)
    report_dir = ROOT / "reports" / "P2-002" / run_id
    if output_dir.exists() or report_dir.exists():
        parser.error(f"run directory already exists: {output_dir}")
    output_dir.mkdir(parents=True)
    report_dir.mkdir(parents=True)

    artifacts = {
        "rtl_testbench": ROOT / "pl/tb/audio/tb_audio_leaf.sv",
        "i2s_rtl": ROOT / "pl/rtl/audio/i2s_rx.sv",
        "packetizer_rtl": ROOT / "pl/rtl/audio/pcm_packetizer.sv",
        "pcm_test": ROOT / "tests/ps_only/preprocessing/test_pcm_normalizer.cpp",
        "pcm_header": ROOT / "ps/app/audio/pcm_normalizer.h",
        "pcm_source": ROOT / "ps/app/audio/pcm_normalizer.cc",
        "profile_test": ROOT / "tests/audio/test_audio_profile_manager.cpp",
        "profile_header": ROOT / "ps/app/audio/audio_profile_manager.h",
        "profile_source": ROOT / "ps/app/audio/audio_profile_manager.cc",
    }
    missing = [str(path) for path in artifacts.values() if not path.is_file()]
    binaries = {name: tool(name) for name in ("iverilog", "vvp")}
    binaries["clang++"] = clang_tool()
    missing_tools = [name for name, path in binaries.items() if path is None]
    if missing or missing_tools:
        manifest = {
            "run_id": run_id,
            "profile": PROFILE,
            "status": "BLOCKED",
            "missing_files": missing,
            "missing_tools": missing_tools,
            "sha256": {name: sha256_file(path) for name, path in artifacts.items() if path.is_file()},
            "profile_sha256": hashlib.sha256(
                json.dumps(PROFILE, sort_keys=True).encode("utf-8")
            ).hexdigest(),
            "steps": [],
            "scope": "synthetic tests for M1.S01, M1.S02, M1.S04, M2.S02",
        }
        (output_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        print(json.dumps(manifest, indent=2))
        return 2

    run_started = dt.datetime.now(dt.timezone.utc).isoformat()
    step_records = []
    simulations = (
        ("packetizer", "tb_pcm_packetizer", "packetizer_rtl"),
        ("i2s_receiver", "tb_i2s_rx", "i2s_rtl"),
        ("i2s_w32_falling", "tb_i2s_rx_w32_falling", "i2s_rtl"),
        ("i2s_frame_errors", "tb_i2s_frame_errors", "i2s_rtl"),
    )
    for label, top, rtl in simulations:
        binary = output_dir / (label + ".vvp")
        compile_command = [
            binaries["iverilog"], "-g2012", "-Wall", "-s", top,
            "-o", str(binary), str(artifacts["rtl_testbench"]), str(artifacts[rtl]),
        ]
        compiled = execute(label + "_compile", compile_command, ROOT, output_dir, args.timeout)
        step_records.append(compiled)
        if compiled["status"] != "PASS":
            break
        step_records.append(
            execute(label + "_simulation", [binaries["vvp"], str(binary)], ROOT, output_dir,
                    args.timeout)
        )
        if step_records[-1]["status"] != "PASS":
            break

    if all(step["status"] == "PASS" for step in step_records):
        command = [
            binaries["clang++"], "-std=c++11", "-Wall", "-Wextra", "-Werror",
            "-pthread", "-static",
            "-I", str(artifacts["pcm_header"].parent),
            "-I", str(ROOT / "ps/include"),
            str(artifacts["pcm_test"]), str(artifacts["pcm_source"]),
            "-o", str(output_dir / "test_pcm_normalizer.exe"),
        ]
        step_records.append(execute("normalizer_compile", command, ROOT, output_dir, args.timeout))
        if step_records[-1]["status"] == "PASS":
            step_records.append(
                execute("normalizer_test", [str(output_dir / "test_pcm_normalizer.exe")],
                        ROOT, output_dir, args.timeout)
            )

    if all(step["status"] == "PASS" for step in step_records):
        command = [
            binaries["clang++"], "-std=c++11", "-Wall", "-Wextra", "-Werror",
            "-pthread", "-static",
            "-I", str(artifacts["profile_header"].parent),
            "-I", str(ROOT / "ps/include"),
            str(artifacts["profile_test"]), str(artifacts["profile_source"]),
            "-o", str(output_dir / "test_audio_profile_manager.exe"),
        ]
        step_records.append(execute("profile_compile", command, ROOT,
                                    output_dir, args.timeout))
        if step_records[-1]["status"] == "PASS":
            step_records.append(execute(
                "profile_test", [str(output_dir / "test_audio_profile_manager.exe")],
                ROOT, output_dir, args.timeout))

    status = "PASS" if step_records and all(step["status"] == "PASS" for step in step_records) else "FAIL"
    manifest = {
        "run_id": run_id,
        "profile": PROFILE,
        "status": status,
        "scope": ["M1.S01 / T-AUDIO-02 synthetic adapter configuration",
                  "M1.S02 / T-AUDIO-01 and selected T-AUDIO-04 RTL boundaries",
                  "M1.S04 / T-AUDIO-01 and selected T-AUDIO-04 RTL boundaries",
                  "M2.S02 / T-PRE-01 numeric PCM normalization unit"],
        "environment": {
            "platform": sys.platform,
            "python": sys.version,
            "iverilog": binaries["iverilog"],
            "vvp": binaries["vvp"],
            "clang++": binaries["clang++"],
        },
        "sha256": {name: sha256_file(path) for name, path in artifacts.items()},
        "profile_sha256": hashlib.sha256(
            json.dumps(PROFILE, sort_keys=True).encode("utf-8")
        ).hexdigest(),
        "steps": step_records,
        "started_utc": run_started,
        "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "implementation_and_board_claim": "none",
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    for path in output_dir.iterdir():
        if path.is_file() and (path.name.endswith(".stdout.txt") or path.name.endswith(".stderr.txt")):
            shutil.copy2(path, report_dir / path.name)
    shutil.copy2(output_dir / "manifest.json", report_dir / "manifest.json")
    print(json.dumps(manifest, indent=2))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
