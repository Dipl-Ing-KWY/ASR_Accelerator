#!/usr/bin/env python3
"""Stage a Windows PS-only startup bundle and its separate manifest digest."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "ps/app/runtime"), str(ROOT / "scripts/model_preparation")]
from bundle_loader import FEATURE, RUNTIME, load_bundle
from generate_hal_projection_tables import render, render_adapter, render_codec
from validate_bundle import validate_bundle


REFERENCE = ROOT / "model/prepared/20261123-navigator-8x8-reference"
MODEL = ROOT / "model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01"
TOOLCHAIN = ROOT / "configs/toolchains/p1_003_runtime_sources.json"
PROJECTION_CONFIG = ROOT / "configs/model_preparation/fixed_projection_reference.json"
PREVIOUS = ROOT / "reports/P6-001/20261125-m4-sherpa-fixed-decode/manifest.json"
SPEECH_LOCK = ROOT / "reports/P2-004/20261125-mic-ps-speech-smoke/raw/results.json"
RENDERERS = {"hal_projection_tables.inc": render, "host_projection_codec.inc": render_codec,
             "fixed_projection_op_shapes.inc": render_adapter}
EXE = "asr-sherpa-file.exe"
LIBRARIES = ("onnxruntime.dll", "onnxruntime_providers_shared.dll")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require_digest(path, expected):
    if digest(path) != expected:
        raise ValueError(f"file identity mismatch: {path}")


def inputs(build_run, derived):
    build_path = build_run / "build_manifest.json"
    build = json.loads(build_path.read_bytes())
    if (build.get("mode") != "offline_fixed_decode" or build.get("status") != "PASS"
            or build.get("target") != "windows-x64" or build.get("deployable") is not False):
        raise ValueError("build-run must be a completed Windows fixed Decode build")
    require_digest(TOOLCHAIN, build["source_lock_sha256"])
    toolchain = json.loads(TOOLCHAIN.read_bytes())
    if any(toolchain[k] != RUNTIME[k] for k in ("ort_version", "ort_api_version", "sherpa_commit")):
        raise ValueError("toolchain version differs from the startup contract")
    compiler = (build_run / "compiler.log").read_text(encoding="utf-8").splitlines()
    if (not compiler or compiler[0].split()[:3] != ["clang", "version", RUNTIME["compiler_version"]]
            or "Target: x86_64-w64-windows-gnu" not in compiler):
        raise ValueError("unexpected Windows compiler identity")
    sources = build["source_sha256"]
    required_sources = {
        "ps/app/runtime/sherpa_file_main.cc", "ps/app/runtime/sherpa_adapter.cc",
        "ps/app/runtime/inference_worker.cc", "ps/app/audio/wave_queue.cc",
        "ps/pl_hal/host_projection_backend.cc", "ps/pl_hal/job_planner.cc",
        "ps/ort_custom_op/fixed_projection_op.cc", "scripts/build/m4_sherpa_fixed_decode.cmake",
        "scripts/build/build_p1_003_sherpa.py", "third_party/patches/sherpa-onnx-v1.12.40-fixed-ort-decode.patch",
        "third_party/patches/sherpa-onnx-v1.12.40-mingw.patch",
    }
    if not required_sources <= sources.keys():
        raise ValueError("incomplete source provenance in the Windows build record")
    for rel, identity in sources.items():
        path = (ROOT / rel).resolve()
        if ROOT not in path.parents:
            raise ValueError(f"unexpected source path: {rel}")
        require_digest(path, identity)

    reference = validate_bundle(REFERENCE)
    reference_manifest = REFERENCE / "manifest.json"
    reference_hash = sources[reference_manifest.relative_to(ROOT).as_posix()]
    previous = json.loads(PREVIOUS.read_bytes())
    suffix = "/" + SPEECH_LOCK.relative_to(ROOT).as_posix()
    [speech_hash] = [value for key, value in previous["locked_inputs"].items()
                     if key.replace("\\", "/").endswith(suffix)]
    require_digest(SPEECH_LOCK, speech_hash)
    approved = json.loads(SPEECH_LOCK.read_bytes())["input_lock"]["files"]
    files = {
        "models/original.onnx": (MODEL / "model.int8.onnx", approved["model.int8.onnx"]),
        "models/fixed.onnx": (derived, previous["derived_graph_sha256"]),
        "models/tokens.txt": (MODEL / "tokens.txt", approved["tokens.txt"]),
        "reference/manifest.json": (reference_manifest, reference_hash),
        "reference/projection_config.json": (PROJECTION_CONFIG, reference["reference_config"]["sha256"]),
    }
    for name in ("out/schedule.json", "ffn3/schedule.json"):
        files[f"reference/{name}"] = (REFERENCE / name, reference["files"][name]["sha256"])
    for name, render_text in RENDERERS.items():
        path = build_run / "generated" / name
        require_digest(path, build["generated"][name])
        if path.read_bytes() != render_text(REFERENCE, reference).encode("ascii"):
            raise ValueError(f"compiled table does not match the approved reference: {name}")
        files[f"reference/{name}"] = (path, build["generated"][name])
    for name in (EXE, *LIBRARIES):
        path = build_run / "runtime" / name
        require_digest(path, build["artifacts"][name])
        if name in LIBRARIES:
            require_digest(path, previous["windows_artifacts"][name])
        files[f"runtime/{name}"] = (path, build["artifacts"][name])
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-run", type=Path, required=True)
    parser.add_argument("--derived-model", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    build_run, derived, output = (p.resolve() for p in (args.build_run, args.derived_model, args.output_dir))
    if ROOT / "build" not in output.parents or output.exists():
        parser.error("output-dir must be a fresh directory under project build/")
    files = inputs(build_run, derived)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".p5-002-", dir=output.parent) as staging:
        release = Path(staging) / "release"
        bundle = release / "bundle"
        manifest = {"schema_version": 1, "kind": "asr_ps_offline", "deployable": False,
                    "target": "windows-x64", "feature": FEATURE, "runtime": RUNTIME, "files": {}}
        for name, (source, identity) in sorted(files.items()):
            target = bundle / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            require_digest(target, identity)
            manifest["files"][name] = {"bytes": target.stat().st_size, "sha256": identity}
        path = bundle / "manifest.json"
        path.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")
        anchor = digest(path)
        load_bundle(bundle, anchor, "OFFLINE_FIXED")
        (release / "manifest.sha256").write_text(anchor + "\n", encoding="ascii", newline="\n")
        release.rename(output)
    print(f"bundle={output / 'bundle'}")
    print(f"manifest_sha256={anchor}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
