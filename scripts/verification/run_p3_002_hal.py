#!/usr/bin/env python3
"""Verify P3-002 fixed-job preparation against P1-006 capture and reference pack."""
import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

import numpy as np
import onnx
from onnx import numpy_helper

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/model_preparation"))
from reference_pack import pack


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked(path, expected):
    if sha(path) != expected:
        raise ValueError("identity mismatch: " + str(path))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bundle", type=Path, default=ROOT / "model/prepared/20261123-navigator-8x8-reference")
    ap.add_argument("--capture", type=Path, help="override capture location; hash must match manifest")
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--build-dir", type=Path, required=True)
    ap.add_argument("--cxx", default="g++")
    args = ap.parse_args()
    out, build, bundle = args.output_dir.resolve(), args.build_dir.resolve(), args.bundle.resolve()
    if out == build or out in build.parents or build in out.parents:
        raise ValueError("output and build directories must be separate")
    out.mkdir(parents=True, exist_ok=False)
    build.mkdir(parents=True, exist_ok=False)
    manifest_path = bundle / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["state"] != "REFERENCE_READY" or manifest["deployable"]:
        raise ValueError("expected non-deployable reference bundle")
    model_path = ROOT / manifest["model"]["path"]
    capture_path = args.capture.resolve() if args.capture else ROOT / manifest["capture"]["path"]
    checked(model_path, manifest["model"]["sha256"])
    checked(capture_path, manifest["capture"]["sha256"])
    checked(ROOT / manifest["profile"]["path"], manifest["profile"]["sha256"])
    capture = np.load(capture_path, allow_pickle=False)
    model = onnx.load(model_path, load_external_data=False)
    weights = {x.name: numpy_helper.to_array(x) for x in model.graph.initializer}
    lines = ['#include "job_planner.h"', 'using asr::hal::Work;',
             'struct Fixture { const char *name; asr::hal::Projection projection; unsigned rows, k, cols; unsigned char za; const Work *works; const asr::hal::OutputRowCopy *copies; std::size_t count, rx, aggregate; const char *sha; };']
    hashes = {}
    for block in manifest["blocks"]:
        name = block["name"]
        prefix = "out" if name == "out" else "ffn"
        schedule_path = bundle / name / "schedule.json"
        gold_path = bundle / name / "input_packets.bin"
        for path in (schedule_path, gold_path):
            meta = manifest["files"][path.relative_to(bundle).as_posix()]
            checked(path, meta["sha256"])
            if path.stat().st_size != meta["bytes"]:
                raise ValueError("file length mismatch: " + str(path))
        schedule = json.loads(schedule_path.read_text(encoding="utf-8"))
        gemm = schedule["gemm"]
        a = capture[prefix + "_a"].reshape(gemm["m"], gemm["k"])
        b = weights[block["weight_name"]]
        if a.dtype != np.uint8 or b.dtype != np.int8 or b.shape != (gemm["k"], gemm["n"]):
            raise ValueError("tensor shape or dtype mismatch")
        if hashlib.sha256(b.tobytes()).hexdigest() != block["weight_sha256"]:
            raise ValueError("weight identity mismatch")
        za = int(capture[prefix + "_za"])
        if za != block["za"]:
            raise ValueError("zero point mismatch")
        def packed(aa, bb, z):
            data = bytearray(schedule["staging"]["tx_bytes"])
            for w in schedule["works"]:
                packet = pack(w, aa, bb, z)
                off = w["tx_slot_offset"]
                data[off:off + len(packet)] = packet
            return bytes(data)
        golden = gold_path.read_bytes()
        if packed(a, b, za) != golden:
            raise ValueError("reference repack differs from published golden: " + name)
        changed_a = np.bitwise_xor(a, np.uint8(0x5a))
        changed_b = np.bitwise_xor(b.view(np.uint8), np.uint8(0x35)).view(np.int8)
        for suffix, data in (("a", a.tobytes()), ("b", b.tobytes()), ("gold", golden),
                             ("changed", packed(changed_a, changed_b, za ^ 0xa5)),
                             ("za0", packed(a, b, 0)), ("za255", packed(a, b, 255))):
            (build / (name + "_" + suffix + ".bin")).write_bytes(data)
        lines.append("static const Work works_" + name + "[] = {")
        for w in schedule["works"]:
            lines.append("  {%du,%du,%du,%du,%du,%du,%du}," % tuple(w[x] for x in
                ("tx_slot_offset", "input_bytes", "output_bytes", "m0", "n0", "m_valid", "n_valid")))
        lines.append("};")
        lines.append("static const asr::hal::OutputRowCopy copies_" + name + "[] = {")
        for w in schedule["works"]:
            for row in w["copy_plan"]:
                lines.append("  {%du,%du,%du}," % (row["src"], row["dst"], row["length"]))
        lines.append("};")
        digest = sha(schedule_path)
        hashes[name] = digest
        lines.append('static const Fixture fixture_%s = {"%s", asr::hal::Projection::%s, %du,%du,%du,%du, works_%s, copies_%s, %du,%du,%du, "%s"};' %
            (name, name, name, gemm["m"], gemm["k"], gemm["n"], za, name, name, len(schedule["works"]),
             schedule["staging"]["rx_bytes"], schedule["staging"]["logical_output_bytes"], digest))
    (build / "fixture.h").write_text("\n".join(lines) + "\n", encoding="ascii")
    gen = [sys.executable, str(ROOT / "scripts/model_preparation/generate_hal_projection_tables.py"), "--bundle", str(bundle), "--output", str(build / "hal_projection_tables.inc")]
    g = subprocess.run(gen, capture_output=True, text=True)
    (out / "generate.log").write_text(g.stdout + g.stderr, encoding="utf-8")
    sources = [ROOT / "tests/dma/mock/test_hal_job_planner.cc", ROOT / "ps/pl_hal/job_planner.cc"]
    exe = build / ("test_hal.exe" if sys.platform == "win32" else "test_hal")
    cmd = [args.cxx, "-std=c++11", "-Wall", "-Wextra", "-Werror", "-pedantic", "-I", str(ROOT / "ps/pl_hal"), "-I", str(build), *map(str, sources), "-o", str(exe)]
    c = subprocess.run(cmd, capture_output=True, text=True) if g.returncode == 0 else None
    (out / "compile.log").write_text("" if c is None else c.stdout + c.stderr, encoding="utf-8")
    env = os.environ.copy()
    compiler_path = Path(args.cxx)
    if compiler_path.is_file():
        env["PATH"] = str(compiler_path.resolve().parent) + os.pathsep + env.get("PATH", "")
    t = subprocess.run([str(exe), str(build)], capture_output=True, text=True, env=env) if c is not None and c.returncode == 0 else None
    (out / "test.log").write_text("" if t is None else t.stdout + t.stderr, encoding="utf-8")
    version = subprocess.run([args.cxx, "--version"], capture_output=True, text=True, check=True).stdout.splitlines()[0]
    passed = (t is not None and t.returncode == 0 and
              all("PASS " + name + " full slots, metadata, snapshot, repack and negatives" in t.stdout for name in ("out", "ffn3")))
    report = {"status": "PASS" if passed else "FAIL", "scope": "host fixed-job preparation; board, ioctl and DMA NOT_RUN", "command": sys.argv, "generator_command": gen, "generator_exit": g.returncode, "compile_command": cmd, "compile_exit": None if c is None else c.returncode, "test_exit": None if t is None else t.returncode, "compiler": version, "platform": platform.platform(), "python": sys.version, "manifest_sha256": sha(manifest_path), "model_sha256": sha(model_path), "capture_sha256": sha(capture_path), "profile_sha256": manifest["profile"]["sha256"], "schedule_sha256": hashes, "source_sha256": {str(p.relative_to(ROOT)): sha(p) for p in sources}, "header_sha256": sha(ROOT / "ps/pl_hal/job_planner.h"), "runner_sha256": sha(Path(__file__)), "fixture_sha256": sha(build / "fixture.h"),
              "fixture_inputs_sha256": {p.name: sha(p) for p in sorted(build.glob("*.bin"))},
              "generator_source_sha256": sha(ROOT / "scripts/model_preparation/generate_hal_projection_tables.py"),
              "reference_pack_sha256": sha(ROOT / "scripts/model_preparation/reference_pack.py"),
              "generated_table_sha256": sha(build / "hal_projection_tables.inc") if (build / "hal_projection_tables.inc").exists() else None}
    (out / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if passed else 1

if __name__ == "__main__":
    sys.exit(main())
