#!/usr/bin/env python3
"""Run independent M3 source, real-ORT, and sherpa streaming smoke checks.

Example (PowerShell, from the repository root):
  build/host/m3_pc_venv/Scripts/python.exe scripts/verification/run_m3_model_verification.py `
    --model-dir model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01 `
    --archive build/host/m3_source_bootstrap/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01.tar.bz2 `
    --manifest model/metadata/model_source_manifest.json `
    --audio model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/test_wavs/0.wav

Add --trace-dir with the output of trace_stream.py using its default profile to
independently replay the fixed 0.wav trace and boundary probes.

Artifacts are written to a new reports/P1-002/<run_id> directory unless --report-dir
is supplied. Existing report directories are never overwritten.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = ROOT / "tests" / "ps_only" / "model_preparation"
sys.path.insert(0, str(TEST_DIR))

from real_model_oracle import (  # noqa: E402
    MODEL_ID,
    MODEL_SHA256,
    VerificationError,
    environment_snapshot,
    inspect_real_graph,
    run_sherpa_stream,
    trace_ort_state_updates,
    verify_freeze_sources_negative_cases,
    verify_inspect_graph_outputs,
    verify_model_source,
    verify_source_manifest,
)
from stream_trace_oracle import verify_stream_trace_outputs  # noqa: E402


def _repo_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def _new_report_dir(value: str | None) -> Path:
    if value:
        path = _repo_path(value)
    else:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-m3-host-independent"
        path = ROOT / "reports" / "P1-002" / run_id
    if path.exists():
        raise VerificationError(f"report directory already exists; refusing to overwrite: {path}")
    path.mkdir(parents=True, exist_ok=False)
    return path


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _compact_phases(report_dir: Path, phases: dict[str, Any]) -> dict[str, Any]:
    """Move full node/state records under raw/ and keep summary.json concise."""
    raw_dir = report_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    compact: dict[str, Any] = {}

    def raw_evidence(name: str, payload: dict[str, Any]) -> dict[str, str]:
        path = raw_dir / f"{name}.json"
        _write_json(path, payload)
        return {"path": str(path.resolve()), "sha256": _sha256(path)}

    for name, data in phases.items():
        if not isinstance(data, dict) or data.get("status") != "PASS":
            compact[name] = data
            continue
        evidence = raw_evidence(name, data)
        if name == "source_archive_and_model_hashes":
            metrics = {
                "official_asset_id": data["source"]["release_asset_id"],
                "archive_bytes": data["source"]["archive"]["bytes"],
                "archive_sha256": data["source"]["archive"]["sha256"],
                "model_file_count": data["model_tree"]["file_count"],
                "model_sha256": data["pinned_onnx"]["sha256"],
            }
        elif name == "source_manifest_hash_and_path_safety":
            metrics = {
                "manifest_path": data["manifest_path"],
                "manifest_sha256": data["manifest_sha256"],
                "source_lock_sha256": data["source_lock_sha256"],
                "huggingface_revision": data["huggingface_revision"],
                "validated_file_count": data["validated_file_count"],
                "path_safety_negative_cases": data["path_safety_negative_cases"],
            }
        elif name == "original_onnx_static_inventory":
            metrics = {
                "model_sha256": MODEL_SHA256,
                "ir_version": data["ir_version"],
                "opset_imports": data["opset_imports"],
                "node_count": data["node_count"],
                "initializer_count": data["initializer_count"],
                "input_shapes": data["input_shapes"],
                "external_data_reference_count": len(data["external_data_references"]),
                "MatMulInteger": data["operator_counts"].get("ai.onnx::MatMulInteger", 0),
                "DynamicQuantizeLinear": data["operator_counts"].get("ai.onnx::DynamicQuantizeLinear", 0),
            }
        elif name == "source_tool_negative_cases":
            metrics = {"cases": {case: item.get("status") for case, item in data["cases"].items()}}
        elif name == "inspect_graph_artifact_contract":
            metrics = {
                key: value for key, value in data.items()
                if key not in {"status"} and not key.endswith("_path")
            }
        elif name == "stream_trace_artifact_replay":
            metrics = {key: value for key, value in data.items() if key not in {"status", "trials"}}
        elif name == "onnxruntime_stream_state_updates":
            metrics = {
                "provider": data["execution_provider"],
                "intra_op_threads": data["intra_op_threads"],
                "graph_optimization_level": data["graph_optimization_level"],
                "chunk_count": len(data["chunks"]),
                "state_count": data["state_input_count"],
                "chunk_input_shape": data["chunks"][0]["input_shape"],
                "log_probs_shapes": [chunk["log_probs_shape"] for chunk in data["chunks"]],
                "state_updates_per_chunk": [chunk["state_updates"] for chunk in data["chunks"]],
                "processed_lens_after": [chunk["processed_lens_after"] for chunk in data["chunks"]],
                "limitations": data["limitations"],
            }
        elif name == "sherpa_real_wav_streaming_transcript":
            chunks = data["real_fbank_ort_trace_chunks"]
            metrics = {
                "audio_path": data["audio_path"],
                "audio_sha256": data["audio_sha256"],
                "real_duration_seconds": data["real_duration_seconds"],
                "real_sample_count": data["real_sample_count"],
                "waveform_chunk_ms": data["waveform_chunk_ms"],
                "synthetic_tail_seconds": data["synthetic_tail_seconds"],
                "fbank_window_shape": data["feature_input_shape"],
                "fbank_chunk_shift_frames": data["feature_chunk_shift"],
                "ort_feature_window_count": len(chunks),
                "processed_frame_offsets": data["processed_frame_offsets"],
                "state_count": chunks[0]["state_count"] if chunks else 0,
                "state_updates_per_window": [item["state_updates"] for item in chunks],
                "processed_lens_after": [item["processed_lens_after"] for item in chunks],
                "direct_ort_ctc_matches_sherpa_tokens": data["direct_ort_ctc_matches_sherpa_tokens"],
                "transcript": data["transcript"],
                "transcript_use": data["transcript_use"],
            }
        else:
            metrics = {key: value for key, value in data.items() if key not in {"states", "chunks"}}
        compact[name] = {"status": "PASS", "metrics": metrics, "raw_evidence": evidence}

    if "inspect_graph_artifact_contract" not in phases:
        compact["inspect_graph_artifact_contract"] = {
            "status": "NOT_RUN",
            "reason": "--inspect-dir was not supplied",
        }
    if "stream_trace_artifact_replay" not in phases:
        compact["stream_trace_artifact_replay"] = {
            "status": "NOT_RUN",
            "reason": "An earlier phase failed" if any(item.get("status") == "FAIL" for item in phases.values())
            else "--trace-dir was not supplied",
        }
    return compact


def _phase(name: str, action: Callable[[], dict[str, Any]], phases: dict[str, Any]) -> None:
    try:
        phases[name] = action()
    except Exception as exc:
        phases[name] = {"status": "FAIL", "error": f"{type(exc).__name__}: {exc}"}
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", required=True, help="immutable extracted/original model directory")
    parser.add_argument("--archive", required=True, help="pinned official source archive")
    parser.add_argument("--manifest", required=True, help="source manifest produced by M3.S01")
    parser.add_argument("--audio", required=True, help="real mono PCM16 WAV for sherpa streaming smoke")
    parser.add_argument("--inspect-dir", help="inspect_graph.py artifact directory for black-box checking")
    parser.add_argument("--trace-dir", help="trace_stream.py artifact directory for independent 0.wav replay")
    parser.add_argument("--report-dir", help="new report directory; defaults under reports/P1-002")
    args = parser.parse_args(argv)

    report_dir = _new_report_dir(args.report_dir)
    model_dir = _repo_path(args.model_dir)
    archive = _repo_path(args.archive)
    manifest = _repo_path(args.manifest)
    audio = _repo_path(args.audio)
    model_path = model_dir / "model.int8.onnx"

    summary: dict[str, Any] = {
        "schema": "m3-independent-host-verification-v1",
        "requirement_ids": ["P1-001", "P1-002", "M03-IF-001", "M03-IF-002", "M03-TM-001"],
        "test_id": "T-MODEL-01",
        "scope": "Independent host checks for source identity, original ONNX graph, sherpa streaming, and optional trace artifact replay.",
        "acceptance_status": "IN_PROGRESS",
        "task_gate_status": "PARTIAL_NOT_COMPLETE",
        "run_id": report_dir.name,
        "report_dir": str(report_dir.resolve()),
        "command_argv": sys.argv,
        "inputs": {
            "model_dir": str(model_dir.resolve()),
            "archive": str(archive.resolve()),
            "source_manifest": str(manifest.resolve()),
            "audio": str(audio.resolve()),
            "trace_dir": str(_repo_path(args.trace_dir).resolve()) if args.trace_dir else None,
            "model_id": MODEL_ID,
        },
        "environment": None,
        "phases": {},
        "known_gaps": [
            "Both deterministic synthetic feature tensors and real sherpa Fbank windows from the WAV are run through separate direct ORT state paths; internal sherpa state buffers remain private.",
            "A nonempty sherpa transcript is a streaming smoke only; no reference transcript or CER/WER claim is included.",
            "Fixed-optimization artifact checking requires --inspect-dir. Instrumented graph and activation replay requires --trace-dir.",
            "No ARM32, board, PL, Custom Op equivalence, or performance acceptance is claimed.",
        ],
    }
    phases = summary["phases"]
    try:
        summary["environment"] = environment_snapshot()
        _phase("source_archive_and_model_hashes", lambda: verify_model_source(model_dir, archive), phases)
        _phase(
            "source_manifest_hash_and_path_safety",
            lambda: verify_source_manifest(manifest, model_dir, archive),
            phases,
        )
        _phase("original_onnx_static_inventory", lambda: inspect_real_graph(model_path, model_dir), phases)
        _phase("source_tool_negative_cases", lambda: verify_freeze_sources_negative_cases(model_dir), phases)
        if args.inspect_dir:
            inspect_dir = _repo_path(args.inspect_dir)
            _phase(
                "inspect_graph_artifact_contract",
                lambda: verify_inspect_graph_outputs(inspect_dir, phases["original_onnx_static_inventory"]),
                phases,
            )
        _phase("onnxruntime_stream_state_updates", lambda: trace_ort_state_updates(model_path), phases)
        _phase("sherpa_real_wav_streaming_transcript", lambda: run_sherpa_stream(model_dir, audio), phases)
        if args.trace_dir:
            _phase(
                "stream_trace_artifact_replay",
                lambda: verify_stream_trace_outputs(_repo_path(args.trace_dir), model_dir, audio),
                phases,
            )
        summary["acceptance_status"] = "PASS_FOR_LISTED_HOST_CHECKS"
        summary["task_gate_status"] = "PARTIAL_NOT_COMPLETE"
        exit_code = 0
    except Exception as exc:
        summary["acceptance_status"] = "FAIL"
        summary["failure"] = f"{type(exc).__name__}: {exc}"
        exit_code = 1

    full_phases = phases
    summary["phases"] = _compact_phases(report_dir, full_phases)
    summary["exit_code"] = exit_code
    _write_json(report_dir / "summary.json", summary)
    log_lines = [
        f"run_id={report_dir.name}",
        f"status={summary['acceptance_status']}",
        f"task_gate_status={summary['task_gate_status']}",
        f"exit_code={exit_code}",
    ]
    for name, result in summary["phases"].items():
        log_lines.append(f"phase.{name}={result.get('status', 'UNKNOWN')}")
    if "failure" in summary:
        log_lines.append(f"failure={summary['failure']}")
    (report_dir / "run.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    print("\n".join(log_lines))
    print(f"summary={report_dir / 'summary.json'}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

