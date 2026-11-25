#!/usr/bin/env python3
"""Compare original and fixed-projection sherpa streams on locked speech."""

import argparse
import json
from pathlib import Path
import platform
import sys

import onnx

from run_p2_004_mic_capture_facts import ROOT, record_step, sha256


MODEL = ROOT / "model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01"
REFERENCE = ROOT / "model/prepared/20261123-p1-005-dual-reference/model.fixed_ref.onnx"
GRAPH_LOCK = ROOT / "reports/P6-001/20261125-m4-ort-run-binding/manifest.json"
SPEECH_LOCK = ROOT / "reports/P2-004/20261125-mic-ps-speech-smoke/raw/results.json"
FIXED_NODES = {"/out/MatMul_quant", "/feed_forward3/out_proj/MatMul_quant"}


def derive_graph(output, hashes):
    if sha256(REFERENCE) != hashes["model.fixed_ref.onnx"]:
        raise ValueError("reference model hash differs from the prior fixed ORT probe")
    model = onnx.load(REFERENCE, load_external_data=False)
    nodes = [node for node in model.graph.node if node.domain == "asr.ref"]
    if (len(nodes) != 2 or {node.name for node in nodes} != FIXED_NODES or
            any(node.op_type != "FixedMatMulInteger" for node in nodes)):
        raise ValueError("unexpected reference graph fixed nodes")
    domains = [entry for entry in model.opset_import if entry.domain == "asr.ref"]
    if len(domains) != 1 or domains[0].version != 1:
        raise ValueError("unexpected reference graph fixed opset")
    for node in nodes:
        node.domain = "asr.test.hal"
    domains[0].domain = "asr.test.hal"
    onnx.save(model, output)
    digest = sha256(output)
    if digest != hashes["model.offline.onnx"]:
        raise ValueError("derived graph differs from the prior fixed ORT probe")
    return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-run", required=True, type=Path)
    parser.add_argument("--speech-run", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    run, speech, out = (p.resolve() for p in (args.build_run, args.speech_run, args.output_dir))
    if ROOT / "build" not in out.parents:
        parser.error("output-dir must be under project build/")
    build_record = run / "build_manifest.json"
    build = json.loads(build_record.read_bytes())
    if build.get("mode") != "offline_fixed_decode" or build["status"] != "PASS":
        parser.error("build-run must contain a completed offline fixed Decode build")
    for path, digest in build["artifacts"].items():
        if sha256(run / "runtime" / path) != digest:
            raise ValueError(f"runtime hash mismatch: {path}")
    binary = run / "runtime" / ("asr-sherpa-fixed-decode-replay.exe" if sys.platform == "win32"
                                else "asr-sherpa-fixed-decode-replay")
    model, tokens = MODEL / "model.int8.onnx", MODEL / "tokens.txt"
    graph_hashes = json.loads(GRAPH_LOCK.read_bytes())["graph_probe_inputs"]
    lock = json.loads(SPEECH_LOCK.read_bytes())
    for path in (model, tokens):
        if sha256(path) != lock["input_lock"]["files"][path.name]:
            raise ValueError(f"original model or tokens hash mismatch: {path}")
    out.mkdir(parents=True, exist_ok=False)
    derived = out / "model.offline.onnx"
    evidence = {"scope": "sherpa full-file offline fixed projection", "deployable": False,
                "environment": platform.platform(), "steps": [],
                "inputs": {str(path): sha256(path) for path in
                           (REFERENCE, GRAPH_LOCK, SPEECH_LOCK, build_record, model, tokens,
                            Path(__file__).resolve())},
                "derived_model_sha256": derive_graph(derived, graph_hashes), "samples": []}
    passed = True
    for index, entry in enumerate(lock["results"], 1):
        wave = speech / f"sample-{index}/replay.f32le"
        digest = sha256(wave)
        if digest != entry["f32_sha256"]:
            raise ValueError(f"waveform differs from locked speech data: {wave}")
        name = f"sample_{index}"
        ok = record_step(out, evidence, name, [binary, model, derived, tokens, wave],
                         "PASS sherpa fixed decode")
        lines = (out / f"{name}.log").read_text(encoding="utf-8").splitlines()
        expected = entry["replay"]
        ok = ok and f"transcript={expected['text']}" in lines
        ok = ok and f"decode_calls={expected['decode_steps']}" in lines
        evidence["samples"].append({"source": entry["source"], "path": str(wave),
                                    "sha256": digest, "comparison_passed": ok})
        passed = passed and ok
    evidence["status"] = "PASS" if passed else "FAIL"
    (out / "results.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
