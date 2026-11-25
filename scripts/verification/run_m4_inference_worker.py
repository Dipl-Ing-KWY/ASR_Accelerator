#!/usr/bin/env python3
"""Run M4.S04 independent worker tests and optionally the Sherpa file smoke."""

import argparse
import json
import shutil
import sys
from pathlib import Path

from run_p2_004_mic_capture_facts import ROOT, record_step, sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--cxx", required=True)
    parser.add_argument("--cxxflag", action="append", default=[])
    parser.add_argument("--sherpa-source", type=Path)
    parser.add_argument("--sherpa-lib", type=Path)
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--speech-run", type=Path)
    args = parser.parse_args()
    optional = (args.sherpa_source, args.sherpa_lib, args.model_dir, args.speech_run)
    if any(optional) and (not all(optional) or sys.platform != "win32"):
        parser.error("the Sherpa smoke needs all four input paths and Windows")

    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    app = ROOT / "ps/app"
    tests = ROOT / "tests/ps_only/runtime"
    sources = [app / "runtime/inference_worker.cc", app / "audio/wave_queue.cc"]
    inputs = [*sources, app / "runtime/inference_worker.h", app / "audio/wave_queue.h",
              ROOT / "ps/include/audio_types.h", ROOT / "ps/include/asr_fixed_projection_backend.h",
              tests / "test_inference_worker.cc",
              ROOT / "docs/spec/implementation/M4_INFERENCE_WORKER_FILE.md",
              ROOT / "docs/spec/implementation/M4_RUN_CONTEXT_CANCEL.md",
              ROOT / "docs/spec/implementation/M4_P5_001_FIXED_PROJECTION_BACKEND.md",
              ROOT / "docs/spec/implementation/04_ASR_RUNTIME_IMPL.md",
              ROOT / "docs/spec/04_ASR_RUNTIME.md", Path(__file__).resolve(),
              ROOT / "tests/ps_only/preprocessing/audio_test_support.h"]
    evidence = {"scope": "file input, no MIC/DMA/PL execution", "steps": [],
                "sha256": {str(p.relative_to(ROOT)): sha256(p) for p in inputs}}
    options = [args.cxx, "-std=c++11", "-Wall", "-Wextra", "-Werror", "-pedantic",
               "-I", ROOT / "ps/include", "-I", app / "audio", "-I", app / "runtime",
               "-I", ROOT / "tests/ps_only/preprocessing"]
    options += ["-static"] if sys.platform == "win32" else ["-pthread"]
    options += args.cxxflag
    suffix = ".exe" if sys.platform == "win32" else ""
    binary = out / ("worker_mock" + suffix)
    ok = record_step(out, evidence, "compiler", [args.cxx, "--version"])
    if ok:
        ok = record_step(out, evidence, "mock_build",
                         [*options, *sources, tests / "test_inference_worker.cc", "-o", binary])
    if ok:
        ok = record_step(out, evidence, "mock", [binary], "PASS inference worker ALL")

    if ok and all(optional):
        sdk, lib, model_dir, speech = (path.resolve() for path in optional)
        model, tokens = model_dir / "model.int8.onnx", model_dir / "tokens.txt"
        runtime = [lib / name for name in ("sherpa-onnx-c-api.dll", "onnxruntime.dll",
                                          "onnxruntime_providers_shared.dll")]
        reference = ROOT / "reports/P2-004/20261125-mic-ps-speech-smoke/raw/results.json"
        smoke = tests / "test_inference_worker_sherpa.cc"
        evidence["sherpa_inputs"] = {str(p): sha256(p) for p in
                                     [model, tokens, reference, smoke, *runtime,
                                      sdk / "sherpa-onnx/c-api/c-api.h"]}
        published = json.loads(reference.read_bytes())
        for p in (model, tokens):
            if sha256(p) != published["input_lock"]["files"][p.name]:
                raise ValueError(f"model input differs from prior reference: {p}")
        binary = out / "worker_sherpa.exe"
        ok = record_step(out, evidence, "sherpa_build", [*options, "-isystem", sdk, *sources,
                         smoke, lib / "sherpa-onnx-c-api.lib", "-o", binary])
        if ok:
            for p in runtime:
                shutil.copy2(p, out / p.name)
            for index, result in enumerate(published["results"], 1):
                wave = speech / f"sample-{index}/replay.f32le"
                digest = sha256(wave)
                evidence["sherpa_inputs"][str(wave)] = digest
                if digest != result["f32_sha256"]:
                    raise ValueError(f"waveform differs from prior reference: {wave}")
                name = f"sherpa_sample_{index}"
                ok = record_step(out, evidence, name, [binary, model, tokens, wave],
                                 "PASS inference worker sherpa")
                lines = (out / f"{name}.log").read_text(encoding="utf-8").splitlines()
                expected = result["replay"]
                ok = ok and f"transcript={expected['text']}" in lines
                ok = ok and f"decode_calls={expected['decode_steps']}" in lines
                if not ok:
                    evidence["comparison_failure"] = name
                    break
    evidence["status"] = "PASS" if ok else "FAIL"
    (out / "results.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
