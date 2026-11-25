#!/usr/bin/env python3
"""Check I2S-to-WaveBlock using the AXIS words from the real XPM simulation."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
RTL_DIR = ROOT / "pl/rtl/audio"
AUDIO_DIR = ROOT / "ps/app/audio"
VENDOR = ROOT / "third_party/src/sherpa_resample_5572246"
TOP = "tb_capture_pcm_trace"


def get_tool(name):
    result = shutil.which(name)
    if result is None:
        raise RuntimeError(f"Executable not found: {name}")
    return Path(result).resolve()


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cxx", default=os.environ.get("CXX", "clang++"))
    args = parser.parse_args()
    runs = ROOT / "build/tests"
    runs.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix="audio_bridge_", dir=runs))
    print(f"Run directory: {output}", flush=True)

    record = {"synthetic": True, "deployable": False, "status": "FAIL", "steps": []}

    def run(name, command, *, cwd=output, marker=None):
        command = [str(arg) for arg in command]
        result = subprocess.run(command, cwd=cwd, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=120)
        log = result.stdout + result.stderr
        (output / f"{name}.log").write_text(log, encoding="utf-8")
        passed = result.returncode == 0 and (marker is None or marker in log)
        if marker is not None and any(line.startswith(("Fatal:", "ERROR:"))
                                     for line in log.splitlines()):
            passed = False
        record["steps"].append({"name": name, "cwd": str(cwd), "command": command,
                                "exit_code": result.returncode, "status": "PASS" if passed else "FAIL",
                                "log": f"{name}.log"})
        if not passed:
            raise RuntimeError(f"{name} failed. See {output / (name + '.log')}")
        if marker is not None:
            print(next(line for line in log.splitlines() if marker in line))

    try:
        xvlog = get_tool("xvlog")
        xelab = get_tool("xelab")
        xsim = get_tool("xsim")
        cxx = get_tool(args.cxx)
        glbl = xvlog.parent.parent / "data/verilog/src/glbl.v"
        if not glbl.is_file():
            raise RuntimeError(f"Vivado simulation glbl.v not found: {glbl}")

        tb = ROOT / f"pl/tb/audio/{TOP}.sv"
        bridge_test = ROOT / "tests/audio/test_capture_frontend_bridge.cpp"
        rtl = sorted(RTL_DIR.glob("*.sv"))
        audio = [AUDIO_DIR / f"{name}.cc" for name in (
            "audio_frontend", "audio_epoch_coordinator", "pcm_normalizer",
            "period_ingest", "stream_resampler", "wave_queue")]
        vendor_source = VENDOR / "sherpa-onnx/csrc/resample.cc"
        run("vendor_check", [sys.executable, ROOT / "scripts/build/fetch_sherpa_resample.py", "--check"], cwd=ROOT)
        run("compiler", [cxx, "--version"])
        record["source_sha256"] = {
            p.relative_to(ROOT).as_posix(): sha256(p)
            for p in (*rtl, tb, *audio, *sorted(AUDIO_DIR.glob("*.h")),
                      ROOT / "ps/include/audio_types.h", vendor_source, bridge_test)
        }
        run("xpm_compile", [xvlog, "-sv", *rtl, tb])
        run("glbl_compile", [xvlog, glbl])
        run("elaborate", [xelab, "-L", "xpm", "--timescale", "1ns/1ps", TOP, "glbl", "-s", TOP])
        run("capture", [xsim, TOP, "-runall", "-onerror", "quit"],
            marker="PASS: PCM trace through XPM and clock-loss recovery")

        trace = output / "axis_pcm32_words.hex"
        record["trace_sha256"] = sha256(trace)
        executable = output / ("capture_frontend_bridge.exe" if sys.platform == "win32" else "capture_frontend_bridge")
        static_flags = ["-static"] if sys.platform == "win32" else []
        run("frontend_compile", [cxx, "-std=c++11", "-Wall", "-Wextra", "-Werror", "-pedantic",
                                 "-pthread", *static_flags, "-I", ROOT / "ps/include", "-I", AUDIO_DIR,
                                 "-I", VENDOR, *audio, vendor_source, bridge_test, "-o", executable])
        run("bridge", [executable, trace], marker="PASS: I2S/XPM/AXIS to WaveBlock/EOF")
        record["status"] = "PASS"
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(str(exc), file=sys.stderr)
        record["error"] = str(exc)
    finally:
        (output / "manifest.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return 0 if record["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
