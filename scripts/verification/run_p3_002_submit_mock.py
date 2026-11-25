#!/usr/bin/env python3
"""Compile and run the portable P3-002 registry/submit tests against P1-006 schedules."""
import argparse
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", type=Path, default=ROOT / "model/prepared/20261123-navigator-8x8-reference")
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--cc", default="gcc")
    ap.add_argument("--build-dir", type=Path, required=True)
    args = ap.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    args.build_dir.mkdir(parents=True, exist_ok=False)
    manifest_path = args.bundle / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    profile_path = ROOT / manifest["profile"]["path"]
    if sha(profile_path) != manifest["profile"]["sha256"]:
        raise ValueError("profile identity mismatch")
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    if manifest["state"] != "REFERENCE_READY" or manifest["deployable"]:
        raise ValueError("unexpected bundle state")
    lines = ['/* Generated from P1-006 manifest and schedules. */', '#include "asr_submit_mock.h"']
    schedules = {}
    for name in ("out", "ffn3"):
        path = args.bundle / name / "schedule.json"
        meta = manifest["files"][name + "/schedule.json"]
        if path.stat().st_size != meta["bytes"] or sha(path) != meta["sha256"]:
            raise ValueError("schedule identity mismatch: " + name)
        schedule = json.loads(path.read_text(encoding="utf-8"))
        schedules[name] = sha(path)
        identity = bytes.fromhex(schedules[name])
        lines.append('static const unsigned char identity_' + name + '[32] = {' + ','.join(str(x) for x in identity) + '};')
        # Independently check the complete row-major copy plan, before reducing
        # the P1-006 schedule to the fields consumed by the mock API.
        for w in schedule["works"]:
            expected = [dict(src=r * w["n_valid"] * 4,
                             dst=((w["m0"] + r) * schedule["gemm"]["n"] + w["n0"]) * 4,
                             length=w["n_valid"] * 4) for r in range(w["m_valid"])]
            if w["copy_plan"] != expected:
                raise ValueError("copy plan mismatch: " + name)
        lines.append('static const struct asr_mock_work fixture_' + name + '[] = {')
        for w in schedule["works"]:
            lines.append('    {%dULL, %du, %du, %du, %du, %du, %du},' % (w["tx_slot_offset"], w["input_bytes"], w["output_bytes"], w["m0"], w["n0"], w["m_valid"], w["n_valid"]))
        lines.append('};')
        lines.append('#define %s_ROWS %du' % (name.upper(), schedule["gemm"]["m"]))
        lines.append('#define %s_COLS %du' % (name.upper(), schedule["gemm"]["n"]))
        lines.append('#define %s_TX %dULL' % (name.upper(), schedule["staging"]["tx_bytes"]))
        lines.append('#define %s_RX %dULL' % (name.upper(), schedule["staging"]["rx_bytes"]))
    caps = profile["capacities"]
    lines += ['#define PROFILE_ALIGN %du' % profile["transport"]["address_alignment_bytes"], '#define PROFILE_MAX_TX %du' % caps["max_tx_packet_bytes"], '#define PROFILE_MAX_RX %du' % caps["max_rx_packet_bytes"], '#define PROFILE_MAX_WORKS %du' % caps["max_work_count_per_job"], '#define PROFILE_STAGING %dULL' % caps["staging_budget_bytes"]]
    header = args.build_dir / "fixtures.h"
    header.write_text("\n".join(lines) + "\n", encoding="ascii")
    exe = args.build_dir / ("test_submit_mock.exe" if sys.platform == "win32" else "test_submit_mock")
    sources = [ROOT / "tests/dma/mock/test_submit_mock.c", ROOT / "ps/driver/asr_submit_mock.c"]
    cmd = [args.cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic", "-I", str(ROOT / "ps/driver"), "-I", str(args.build_dir.resolve()), *map(str, sources), "-o", str(exe)]
    compiler = subprocess.run([args.cc, "--version"], capture_output=True, text=True, check=True).stdout.splitlines()[0]
    compile_result = subprocess.run(cmd, capture_output=True, text=True)
    (args.output_dir / "compile.log").write_text(compile_result.stdout + compile_result.stderr, encoding="utf-8")
    test_result = None
    if compile_result.returncode == 0:
        test_result = subprocess.run([str(exe.resolve())], capture_output=True, text=True)
        (args.output_dir / "test.log").write_text(test_result.stdout + test_result.stderr, encoding="utf-8")
    passed = (test_result is not None and test_result.returncode == 0 and
              "PASS submit/registry: real schedules, negative validation, lifecycle, isolation" in test_result.stdout)
    report = {"status": "PASS" if passed else "FAIL", "generated_fixtures": [str(header)], "scope": "offline C11 mock; no ioctl, DMA, or board", "command": sys.argv, "compile_command": cmd, "compile_exit": compile_result.returncode, "test_exit": None if test_result is None else test_result.returncode, "compiler": compiler, "platform": platform.platform(), "python": sys.version, "manifest_sha256": sha(manifest_path), "profile_sha256": sha(profile_path), "schedules_sha256": schedules, "fixture_sha256": sha(header), "sources_sha256": {str(p.relative_to(ROOT)): sha(p) for p in sources}, "api_header_sha256": sha(ROOT / "ps/driver/asr_submit_mock.h"), "runner_sha256": sha(Path(__file__))}
    (args.output_dir / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if passed else 1
if __name__ == "__main__":
    sys.exit(main())
