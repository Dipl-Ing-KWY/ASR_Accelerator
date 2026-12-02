#!/usr/bin/env python3
"""Prepare immutable inputs for the U0 ARM32 CPU_CUSTOM streaming probe."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[2]
PROBE = HERE / "reports/P7-001/20261201-u0b-int8/raw/cpu_projection_probe.py"
MODEL_ID = "sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01"
MODEL_SHA = "68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a"
TOKENS_SHA = "6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd"
DERIVED_SHA = "82328cc4f12a4c19752b44ea1c466558b0bc209ba8d1aa7c078078ad4d71eca6"
MAIN_SOURCE_SHA = "df743afcc116d845ef5d020f78b46e13bd9b0aad5bdc47b497f1d346722354b2"
OP_SOURCE_SHA = "8cdf9e5b38e4db1183c784563fb275a91e90ce0633a3d7a302a171c4c969b3f1"


def stage_test_source(source, expected_sha, patch_file, target):
    if sha(source) != expected_sha:
        raise SystemExit(f"test patch base mismatch: {source}")
    shutil.copyfile(source, target)
    command = ["patch", "-p1", "--batch", "-i", str(patch_file)]
    completed = subprocess.run(command, cwd=target.parent, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, check=False)
    if completed.returncode:
        raise SystemExit(completed.stdout.decode(errors="replace"))
    return sha(target)


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset-root", required=True, type=Path,
                        help="read-only project root containing frozen model/build assets")
    parser.add_argument("--output-dir", type=Path,
                        default=HERE / "build/u0b_cpu_custom/input")
    args = parser.parse_args()
    asset = args.asset_root.resolve()
    out = args.output_dir.resolve()
    model_dir = asset / "model/original" / MODEL_ID
    original_model = model_dir / "model.int8.onnx"
    tokens = model_dir / "tokens.txt"
    fixed_model = asset / "build/tests/m4_sherpa_fixed_win02/model.offline.onnx"
    bundle = asset / "build/tests/navigator-16x16-candidate"
    if sha(original_model) != MODEL_SHA or sha(tokens) != TOKENS_SHA or sha(fixed_model) != DERIVED_SHA:
        raise SystemExit("source, tokens or dual-node modified ONNX hash mismatch")
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"refusing to overwrite nonempty run directory: {out}")
    out.mkdir(parents=True, exist_ok=True)
    generated_sources = {
        "u0_cpu_custom_main.cc": stage_test_source(
            HERE / "ps/app/runtime/sherpa_file_main.cc", MAIN_SOURCE_SHA,
            HERE / "tests/ps_only/runtime/custom_op/u0_cpu_custom_main.patch",
            out / "u0_cpu_custom_main.cc"),
        "u0_fixed_projection_op.cc": stage_test_source(
            HERE / "ps/ort_custom_op/fixed_projection_op.cc", OP_SOURCE_SHA,
            HERE / "tests/ps_only/runtime/custom_op/u0_fixed_projection_op.patch",
            out / "u0_fixed_projection_op.cc"),
    }
    projections = out / "projections"
    projections.mkdir()
    command = [sys.executable, str(PROBE), "--model", str(original_model),
               "--bundle", str(bundle), "--out", str(projections)]
    completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               check=False)
    (out / "projection-probe.log").write_bytes(completed.stdout)
    if completed.returncode:
        raise SystemExit(f"projection source graph creation failed with rc={completed.returncode}")
    for path in (projections / "p1.onnx", projections / "p2.onnx"):
        if not path.is_file():
            raise SystemExit(f"missing generated one-node graph: {path}")

    files = {}
    for source, name in ((original_model, "model.int8.onnx"), (fixed_model, "model.offline.onnx"),
                         (tokens, "tokens.txt"), (projections / "p1.onnx", "out.onnx"),
                         (projections / "p2.onnx", "ffn3.onnx")):
        target = out / name
        shutil.copyfile(source, target)
        files[name] = {"sha256": sha(target), "bytes": target.stat().st_size}

    samples = []
    for index in (0, 1):
        source = model_dir / "test_wavs" / f"{index}.wav"
        with wave.open(str(source), "rb") as reader:
            if (reader.getframerate(), reader.getnchannels(), reader.getsampwidth()) != (16000, 1, 2):
                raise SystemExit(f"unexpected frozen sample format: {source}")
            pcm = np.frombuffer(reader.readframes(reader.getnframes()), dtype="<i2")
        f32 = pcm.astype(np.float32) / np.float32(32768.0)
        target = out / f"sample-{index}.f32le"
        f32.astype("<f4", copy=False).tofile(target)
        samples.append({"source": str(source), "source_sha256": sha(source),
                        "f32le": target.name, "f32le_sha256": sha(target),
                        "sample_count": int(f32.size), "rate_hz": 16000})

    manifest = {
        "task": "P7-001/U0b CPU_CUSTOM exact dual-node stream probe",
        "code_snapshot": "e6e18088acae58312605aca106722795019330d8",
        "full_graph_sha256": DERIVED_SHA,
        "source_model_sha256": MODEL_SHA,
        "tokens_sha256": TOKENS_SHA,
        "onnxruntime_arm32": "1.24.4",
        "requested_intra_op_threads": 2,
        "test_source_base_sha256": {"main": MAIN_SOURCE_SHA, "fixed_projection_op": OP_SOURCE_SHA},
        "test_source_sha256": generated_sources,
        "projection_sessions": {name: files[name] for name in ("out.onnx", "ffn3.onnx")},
        "files": files,
        "samples": samples,
        "boundary": "U8 A, U8 scalar Za, original S8 B, MatMulInteger INT32 output",
        "optimized_projection_models_are_generated_on_ARM32": True,
        "full_graph_deployable": False,
    }
    (out / "input-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
