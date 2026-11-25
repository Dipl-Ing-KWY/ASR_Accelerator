#!/usr/bin/env python3
"""Trace sherpa streaming features through an independent original-graph ORT state chain."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import platform
import sys
import time
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
MODEL_ID = "sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01"
DEFAULT_MODEL_DIR = REPO_ROOT / "model" / "original" / MODEL_ID
DEFAULT_SOURCE_MANIFEST = REPO_ROOT / "model" / "metadata" / "model_source_manifest.json"
DEFAULT_AUDIO = DEFAULT_MODEL_DIR / "test_wavs" / "0.wav"
DEFAULT_TAIL_PADDING_SECONDS = 0.66
DEFAULT_SHORT_REAL_SECONDS = 0.2


class TraceError(RuntimeError):
    pass


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            size += len(block)
            digest.update(block)
    return size, digest.hexdigest()


def repo_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return resolved.as_posix()


def json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if hasattr(value, "item"):
        return json_safe(value.item())
    if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
        return None
    return value


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(json_safe(value), ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def output_dir_for_run(path: Path) -> None:
    if path.exists() and any(path.iterdir()):
        raise TraceError(f"output-dir is not empty; use a new run directory: {path}")
    path.mkdir(parents=True, exist_ok=True)


def verify_frozen_file(model_dir: Path, relative_name: str, expected_hash: str | None = None) -> dict[str, Any]:
    path = model_dir / relative_name
    if not path.is_file() or path.is_symlink():
        raise TraceError(f"expected frozen model file is missing or not regular: {path}")
    size, digest = sha256_file(path)
    if expected_hash is not None and digest != expected_hash:
        raise TraceError(f"frozen file hash mismatch for {relative_name}: got {digest}, expected {expected_hash}")
    return {"path": repo_path(path), "bytes": size, "sha256": digest}


def read_source_manifest(path: Path, model_path: Path, model_hash: str, tokens_path: Path, tokens_hash: str) -> dict[str, Any]:
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TraceError(f"cannot read source manifest {path}: {exc}") from exc
    if manifest.get("verification_status") != "SOURCE_FILES_VERIFIED":
        raise TraceError("model source manifest is not SOURCE_FILES_VERIFIED")
    expected = {
        repo_path(model_path): model_hash,
        repo_path(tokens_path): tokens_hash,
    }
    for rel, digest in expected.items():
        matches = [item for item in manifest.get("files", []) if item.get("path") == rel]
        if len(matches) != 1 or matches[0].get("installed_sha256") != digest or matches[0].get("verification_status") != "VERIFIED":
            raise TraceError(f"source manifest does not verify {rel}")
    return {
        "path": repo_path(path),
        "verification_status": manifest["verification_status"],
        "model_id": manifest.get("model", {}).get("model_id"),
        "source_lock_sha256": manifest.get("source_lock", {}).get("sha256"),
    }


def read_wave(path: Path) -> tuple[Any, dict[str, Any]]:
    import numpy as np

    try:
        with wave.open(str(path), "rb") as wav:
            channels = wav.getnchannels()
            sample_width = wav.getsampwidth()
            sample_rate = wav.getframerate()
            frame_count = wav.getnframes()
            compression = wav.getcomptype()
            raw = wav.readframes(frame_count)
    except (OSError, wave.Error) as exc:
        raise TraceError(f"cannot read PCM WAV {path}: {exc}") from exc
    if channels != 1 or sample_width != 2 or compression != "NONE":
        raise TraceError(f"WAV must be mono, uncompressed 16-bit PCM; got channels={channels}, width={sample_width}, compression={compression}")
    pcm = np.frombuffer(raw, dtype="<i2").copy()
    if pcm.size != frame_count:
        raise TraceError(f"WAV payload frame count mismatch: header={frame_count}, decoded={pcm.size}")
    waveform = (pcm.astype(np.float32) / np.float32(32768.0)).astype(np.float32)
    file_bytes, file_hash = sha256_file(path)
    evidence = {
        "path": repo_path(path),
        "bytes": file_bytes,
        "file_sha256": file_hash,
        "sha256": sha256_bytes(raw),
        "sample_rate_hz": sample_rate,
        "channels": channels,
        "sample_width_bytes": sample_width,
        "frame_count": int(frame_count),
        "duration_seconds": frame_count / sample_rate,
        "sample_normalization": "signed_int16 / 32768.0 -> float32",
        "pcm_payload_sha256": sha256_bytes(raw),
        "normalized_waveform_sha256": sha256_array(waveform),
    }
    return waveform, evidence


def _little_endian_array(array: Any) -> Any:
    import numpy as np

    value = np.ascontiguousarray(array)
    if value.dtype.itemsize > 1:
        value = value.astype(value.dtype.newbyteorder("<"), copy=False)
    return value


def sha256_array(array: Any) -> str:
    return sha256_bytes(_little_endian_array(array).tobytes(order="C"))


def hash_state(states: dict[str, Any]) -> tuple[str, dict[str, str]]:
    individual = {name: sha256_array(states[name]) for name in sorted(states)}
    combined = hashlib.sha256()
    for name in sorted(states):
        array = _little_endian_array(states[name])
        combined.update(name.encode("utf-8"))
        combined.update(b"\0")
        combined.update(str(array.dtype).encode("ascii"))
        combined.update(b"\0")
        combined.update(json.dumps(list(array.shape), separators=(",", ":")).encode("ascii"))
        combined.update(b"\0")
        combined.update(array.tobytes(order="C"))
    return combined.hexdigest(), individual


def tensor_sample(array: Any, limit: int = 16) -> dict[str, Any]:
    import numpy as np

    value = np.asarray(array)
    flat = value.reshape(-1)
    finite_mask = np.isfinite(value) if value.dtype.kind in "fc" else np.ones(value.shape, dtype=bool)
    sample_values = []
    for item in flat[:limit]:
        raw = item.item()
        if isinstance(raw, float) and not np.isfinite(raw):
            sample_values.append(None)
        else:
            sample_values.append(raw)
    finite_values = value[finite_mask] if value.size else value
    return {
        "dtype": str(value.dtype),
        "shape": [int(v) for v in value.shape],
        "sha256": sha256_array(value),
        "element_count": int(value.size),
        "all_finite": bool(finite_mask.all()),
        "minimum": float(finite_values.min()) if finite_values.size and value.dtype.kind in "fiu" else None,
        "maximum": float(finite_values.max()) if finite_values.size and value.dtype.kind in "fiu" else None,
        "sample_values": sample_values,
        "sample_value_limit": limit,
    }


def ort_dtype(type_name: str) -> Any:
    import numpy as np

    mapping = {
        "tensor(float)": np.float32,
        "tensor(double)": np.float64,
        "tensor(float16)": np.float16,
        "tensor(int64)": np.int64,
        "tensor(int32)": np.int32,
        "tensor(int8)": np.int8,
        "tensor(uint8)": np.uint8,
        "tensor(bool)": np.bool_,
    }
    try:
        return mapping[type_name]
    except KeyError as exc:
        raise TraceError(f"unsupported ONNX Runtime input type {type_name}") from exc


def state_shapes_and_init(session: Any) -> tuple[list[str], dict[str, tuple[int, ...]], dict[str, Any]]:
    import numpy as np

    inputs = session.get_inputs()
    if not inputs or inputs[0].name != "x":
        raise TraceError(f"expected first model input named 'x'; got {[item.name for item in inputs[:3]]}")
    state_names: list[str] = []
    shapes: dict[str, tuple[int, ...]] = {}
    states: dict[str, Any] = {}
    for item in inputs[1:]:
        shape: list[int] = []
        for dim in item.shape:
            if isinstance(dim, int) and dim > 0:
                shape.append(dim)
            elif dim == "N":
                shape.append(1)
            else:
                raise TraceError(f"state input {item.name} has unresolved dimension {dim!r}; refusing to guess a state shape")
        dtype = ort_dtype(item.type)
        state = np.zeros(shape, dtype=dtype)
        state_names.append(item.name)
        shapes[item.name] = tuple(shape)
        states[item.name] = state
    outputs = [item.name for item in session.get_outputs()]
    expected_state_outputs = [f"new_{name}" for name in state_names]
    if len(outputs) < 1 + len(state_names) or outputs[0] != "log_probs" or outputs[1 : 1 + len(state_names)] != expected_state_outputs:
        raise TraceError("model output order/names do not map one-to-one to its ordered streaming state inputs")
    return state_names, shapes, states


def stable_node_id(node: Any, index: int) -> str:
    domain = node.domain or "ai.onnx"
    name = node.name or f"{node.op_type}_{index}"
    return f"{domain}::{node.op_type}::{index:05d}:{name}"


def prepare_intermediate_outputs(source_model: Any) -> tuple[Any, list[dict[str, Any]], dict[str, Any]]:
    import onnx

    model = copy.deepcopy(source_model)
    try:
        inferred = onnx.shape_inference.infer_shapes(source_model, strict_mode=False, data_prop=True)
    except Exception as exc:
        raise TraceError(f"cannot prepare a temporary instrumented ONNX copy: {type(exc).__name__}: {exc}") from exc
    info_by_name = {value.name: value for value in inferred.graph.value_info}
    dql_key = ("DynamicQuantizeLinear", "/Reshape_output_0_QuantizeLinear")
    mmi_key = ("MatMulInteger", "/out/MatMul_quant")
    wanted_nodes = {dql_key, mmi_key}
    found_nodes: dict[tuple[str, str], tuple[Any, int]] = {}
    for index, node in enumerate(source_model.graph.node):
        key = (node.op_type, node.name)
        if key in wanted_nodes:
            if key in found_nodes or node.domain not in ("", "ai.onnx"):
                raise TraceError(f"ambiguous standard ONNX operator selection: {key}")
            found_nodes[key] = (node, index)
    if set(found_nodes) != wanted_nodes:
        raise TraceError(f"expected representative DQL/MMI nodes not found: missing={sorted(wanted_nodes - set(found_nodes))}")
    dql_node, dql_index = found_nodes[dql_key]
    mmi_node, mmi_index = found_nodes[mmi_key]
    if len(dql_node.output) != 3 or len(mmi_node.output) != 1 or len(mmi_node.input) != 4:
        raise TraceError("unexpected output arity or integer matmul input arity for the selected operators")
    if mmi_node.input[0] != dql_node.output[0] or mmi_node.input[2] != dql_node.output[2]:
        raise TraceError("the selected MatMulInteger node is not connected to the selected DynamicQuantizeLinear activation and zero-point outputs")
    candidates = [
        (dql_node, dql_index, 0, "quantized_activation"),
        (dql_node, dql_index, 1, "activation_scale"),
        (dql_node, dql_index, 2, "activation_zero_point"),
        (mmi_node, mmi_index, 0, "accumulator"),
    ]
    selected = []
    appended = []
    original_outputs = [value.name for value in source_model.graph.output]
    for node, index, output_index, role in candidates:
        output_name = node.output[output_index]
        if not output_name or output_name in original_outputs or output_name in appended:
            raise TraceError(f"expected a distinct intermediate tensor: {output_name!r}")
        value_info = info_by_name.get(output_name)
        if value_info is None or not value_info.type.tensor_type.elem_type:
            raise TraceError(f"no inferred tensor type for selected intermediate {output_name}")
        extra = model.graph.output.add()
        extra.CopyFrom(value_info)
        # ORT accepts these typed outputs before the runtime probe supplies their ranks.
        extra.type.tensor_type.ClearField("shape")
        appended.append(output_name)
        selected.append(
            {
                "stable_id": stable_node_id(node, index),
                "node_index": index,
                "op_type": node.op_type,
                "domain": node.domain or "ai.onnx",
                "node_name": node.name,
                "output_index": output_index,
                "output_role": role,
                "output_name": output_name,
                "inputs": list(node.input),
                "outputs": list(node.output),
            }
        )
    if list(model.graph.output[: len(original_outputs)]) != list(source_model.graph.output):
        raise TraceError("instrumented model did not preserve original graph outputs in order")
    return model, selected, {
        "instrumentation": "Four typed intermediate outputs appended to a copy of the original graph",
        "original_node_count": len(model.graph.node),
        "original_graph_output_names": original_outputs,
        "instrumented_graph_output_names": [value.name for value in model.graph.output],
        "added_graph_outputs": appended,
        "original_outputs_preserved_in_order": True,
        "original_model_written": False,
    }


def tensor_proto_dtype_from_numpy(dtype: Any) -> int:
    import numpy as np
    import onnx

    mapping = {
        np.dtype("float32"): onnx.TensorProto.FLOAT,
        np.dtype("float64"): onnx.TensorProto.DOUBLE,
        np.dtype("float16"): onnx.TensorProto.FLOAT16,
        np.dtype("int64"): onnx.TensorProto.INT64,
        np.dtype("int32"): onnx.TensorProto.INT32,
        np.dtype("int8"): onnx.TensorProto.INT8,
        np.dtype("uint8"): onnx.TensorProto.UINT8,
    }
    try:
        return int(mapping[np.dtype(dtype)])
    except KeyError as exc:
        raise TraceError(f"unsupported sampled ONNX output dtype: {dtype}") from exc


def bind_runtime_shapes(model: Any, probe_outputs: dict[str, Any]) -> dict[str, Any]:
    """Fill valid symbolic output shapes using an actual ORT result before checker/save."""
    from onnx import checker

    observed: dict[str, Any] = {}
    for value_info in model.graph.output:
        if value_info.name not in probe_outputs:
            continue
        output = probe_outputs[value_info.name]
        tensor_type = value_info.type.tensor_type
        if tensor_type.elem_type != tensor_proto_dtype_from_numpy(output.dtype):
            raise TraceError(f"runtime and inferred dtypes differ for {value_info.name}: {output.dtype}")
        tensor_type.ClearField("shape")
        tensor_type.shape.SetInParent()
        for axis in range(output.ndim):
            dim = tensor_type.shape.dim.add()
            dim.dim_param = f"{value_info.name}_axis_{axis}"
        observed[value_info.name] = {
            "dtype": str(output.dtype),
            "shape": list(output.shape),
            "shape_encoding": "symbolic_axes" if output.ndim else "scalar",
        }
    try:
        checker.check_model(model, full_check=False)
    except Exception as exc:
        raise TraceError(f"instrumented output graph failed ONNX checker after runtime shape binding: {type(exc).__name__}: {exc}") from exc
    return observed


def compare_tensor_bytes(
    expected: dict[str, Any], actual: dict[str, Any], names: list[str], context: str
) -> None:
    for name in names:
        left, right = expected[name], actual[name]
        if left.dtype != right.dtype or left.shape != right.shape or left.tobytes(order="C") != right.tobytes(order="C"):
            raise TraceError(f"{context}: tensor {name!r} differs at the dtype, shape or byte level")


def parse_tokens(path: Path) -> tuple[dict[int, str], int]:
    table: dict[int, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise TraceError(f"cannot read tokens file {path}: {exc}") from exc
    for line in lines:
        parts = line.rsplit(" ", 1)
        if len(parts) != 2:
            continue
        try:
            table[int(parts[1])] = parts[0]
        except ValueError:
            continue
    blank = next((index for index, token in table.items() if token in {"<blk>", "<blank>"}), None)
    if blank is None:
        if 0 not in table:
            raise TraceError("cannot identify CTC blank token: neither <blk>/<blank> nor token id 0 exists")
        blank = 0
    return table, blank


def collapse_ctc(ids: list[int], token_table: dict[int, str], blank_id: int) -> list[str]:
    tokens: list[str] = []
    previous: int | None = None
    for token_id in ids:
        if token_id != blank_id and token_id != previous:
            if token_id not in token_table:
                raise TraceError(f"CTC output token id {token_id} is absent from tokens.txt")
            tokens.append(token_table[token_id])
        previous = token_id
    return tokens


def source_runtime_evidence() -> list[dict[str, Any]]:
    items = []
    for relative in (
        "build/host/m3_source_bootstrap/online-recognizer-ctc-impl.h",
        "build/host/m3_source_bootstrap/online-zipformer2-ctc-model.cc",
    ):
        path = REPO_ROOT / relative
        if path.is_file():
            size, digest = sha256_file(path)
            items.append({"path": relative, "bytes": size, "sha256": digest, "status": "PRESENT_HASHED"})
        else:
            items.append({"path": relative, "bytes": None, "sha256": None, "status": "NOT_AVAILABLE"})
    return items


def run_one_trial(
    *,
    trial_id: str,
    recognizer: Any,
    original_session: Any,
    get_instrumented_session: Callable[[dict[str, Any]], Any],
    state_names: list[str],
    state_shapes: dict[str, tuple[int, ...]],
    initial_state_template: dict[str, Any],
    selected_nodes: list[dict[str, Any]],
    real_samples: Any,
    sample_rate: int,
    feature_window: int,
    feature_dim: int,
    feature_shift: int,
    pcm_chunk_ms: int,
    tail_padding_seconds: float,
    finish_input: bool = True,
    input_kind: str = "real_wav",
    observe_tensors: Callable[[int, dict[str, Any], dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    import numpy as np

    stream = recognizer.create_stream()
    states = {name: value.copy() for name, value in initial_state_template.items()}
    instrumented_states = {name: value.copy() for name, value in initial_state_template.items()}
    initial_state_hash, initial_individual_hashes = hash_state(states)
    calls: list[dict[str, Any]] = []
    node_samples: list[dict[str, Any]] = []
    all_argmax_ids: list[int] = []
    real_chunk_samples = max(1, round(sample_rate * pcm_chunk_ms / 1000.0))
    original_outputs = [item.name for item in original_session.get_outputs()]
    added_outputs = [item["output_name"] for item in selected_nodes]
    requested_outputs = original_outputs + added_outputs
    tail_samples = round(sample_rate * tail_padding_seconds)

    def drain_ready(trigger: dict[str, Any]) -> None:
        nonlocal states, instrumented_states
        while recognizer.is_ready(stream):
            sequence = len(calls)
            frame_start = sequence * feature_shift
            feature_started = time.perf_counter()
            raw_features = stream.get_frames(frame_start, feature_window)
            features = np.asarray(raw_features, dtype=np.float32).reshape(1, feature_window, feature_dim)
            feature_elapsed = time.perf_counter() - feature_started
            if not np.isfinite(features).all():
                raise TraceError(f"non-finite Fbank feature in {trial_id} chunk {sequence}")
            state_in_hash, state_in_hashes = hash_state(states)
            feed = {"x": features, **states}
            ort_start = time.perf_counter()
            outputs = original_session.run(original_outputs, feed)
            ort_elapsed = time.perf_counter() - ort_start
            output_by_name = dict(zip(original_outputs, outputs, strict=True))

            # Equal initial state and equal previous graph outputs give both sessions
            # the same feed values while each advances its own streaming cache.
            instrumented_feed = {"x": features, **instrumented_states}
            instrumented_session = get_instrumented_session(instrumented_feed)
            instrumented_started = time.perf_counter()
            instrumented_result = instrumented_session.run(requested_outputs, instrumented_feed)
            instrumented_elapsed = time.perf_counter() - instrumented_started
            instrumented_by_name = dict(zip(requested_outputs, instrumented_result, strict=True))
            compare_tensor_bytes(output_by_name, instrumented_by_name, original_outputs,
                                 f"original/instrumented {trial_id} chunk {sequence}")
            if observe_tensors is not None:
                observer_outputs = {**output_by_name, **{name: instrumented_by_name[name] for name in added_outputs}}
                observe_tensors(sequence, feed, observer_outputs)

            log_probs = np.asarray(output_by_name["log_probs"])
            if log_probs.ndim != 3 or log_probs.shape[0] != 1:
                raise TraceError(f"unexpected log_probs shape in {trial_id} chunk {sequence}: {log_probs.shape}")
            if not np.isfinite(log_probs).all():
                raise TraceError(f"non-finite log_probs in {trial_id} chunk {sequence}")
            predicted_ids = log_probs.argmax(axis=2).reshape(-1).astype(np.int64).tolist()
            all_argmax_ids.extend(predicted_ids)
            next_states = {}
            for name in state_names:
                output_name = f"new_{name}"
                if output_name not in output_by_name:
                    raise TraceError(f"missing output state {output_name}")
                value = np.asarray(output_by_name[output_name])
                if tuple(value.shape) != state_shapes[name] or value.dtype != initial_state_template[name].dtype:
                    raise TraceError(f"state dtype/shape changed for {name}: {value.dtype}, {value.shape}")
                if not np.isfinite(value).all():
                    raise TraceError(f"non-finite state output for {name} in {trial_id} chunk {sequence}")
                next_states[name] = value
            processed_before = int(states["processed_lens"].reshape(-1)[0]) if "processed_lens" in states else None
            processed_after = int(next_states["processed_lens"].reshape(-1)[0]) if "processed_lens" in next_states else None
            state_out_hash, state_out_hashes = hash_state(next_states)
            changed_names = [name for name in state_names if not np.array_equal(states[name], next_states[name])]
            call = {
                "trial_id": trial_id,
                "chunk_seq": sequence,
                "boundary_role": [],
                "trigger": trigger,
                "feature_frame_start": frame_start,
                "feature_frame_count": feature_window,
                "input_feature": {"dtype": str(features.dtype), "shape": list(features.shape), "sha256": sha256_array(features), "all_finite": bool(np.isfinite(features).all()), "fbank_read_seconds": feature_elapsed},
                "input_state_sha256": state_in_hash,
                "input_state_tensor_sha256": state_in_hashes,
                "output_log_probs": {"dtype": str(log_probs.dtype), "shape": list(log_probs.shape), "sha256": sha256_array(log_probs), "all_finite": True},
                "output_state_sha256": state_out_hash,
                "output_state_tensor_sha256": state_out_hashes,
                "cache_update": {"changed_count": len(changed_names), "state_count": len(state_names), "changed_names": changed_names, "processed_lens_before": processed_before, "processed_lens_after": processed_after, "processed_lens_increased": processed_before is None or processed_after > processed_before},
                "ort_cpu_seconds": ort_elapsed,
                "instrumented_ort_cpu_seconds": instrumented_elapsed,
                "output_comparison": {"compared_tensor_count": len(original_outputs), "bitwise_equal": True},
                "sherpa_partial_transcript_after_decode": None,
            }
            for node in selected_nodes:
                name = node["output_name"]
                sample = tensor_sample(instrumented_by_name[name])
                sample.update({"trial_id": trial_id, "chunk_seq": sequence, "stable_id": node["stable_id"], "op_type": node["op_type"], "node_name": node["node_name"], "output_index": node["output_index"], "output_role": node["output_role"], "output_name": name})
                node_samples.append(sample)
            recognizer.decode_stream(stream)
            call["sherpa_partial_transcript_after_decode"] = recognizer.get_result(stream)
            calls.append(call)
            states = next_states
            instrumented_states = {name: instrumented_by_name[f"new_{name}"] for name in state_names}

    for start in range(0, len(real_samples), real_chunk_samples):
        end = min(len(real_samples), start + real_chunk_samples)
        stream.accept_waveform(sample_rate, real_samples[start:end])
        drain_ready({
            "kind": "real_waveform_chunk" if input_kind == "real_wav" else "synthetic_silence_chunk",
            "pcm_chunk_index": start // real_chunk_samples,
            "sample_start": start,
            "sample_end_exclusive": end,
        })

    graph_calls_before_tail = len(calls)
    if finish_input:
        if tail_samples:
            stream.accept_waveform(sample_rate, np.zeros(tail_samples, dtype=np.float32))
        stream.input_finished()
        drain_ready({
            "kind": "synthetic_tail_flush" if tail_samples else "input_finished_flush",
            "synthetic_tail_samples": tail_samples,
            "input_finished": True,
        })
    result = recognizer.get_result_all(stream)
    text = result.text.strip()
    tokens = list(result.tokens)
    token_timestamps = [float(value) for value in result.timestamps]
    for call in calls:
        call["sherpa_partial_transcript_after_decode"] = call["sherpa_partial_transcript_after_decode"] or ""
    if calls:
        calls[0]["boundary_role"].append("first")
        calls[len(calls) // 2]["boundary_role"].append("middle")
        calls[-1]["boundary_role"].append("last")
    return {
        "trial_id": trial_id,
        "input_kind": input_kind,
        "input_samples": len(real_samples),
        "real_input_samples": len(real_samples) if input_kind == "real_wav" else 0,
        "real_input_duration_seconds": len(real_samples) / sample_rate if input_kind == "real_wav" else 0.0,
        "sample_rate_hz": sample_rate,
        "waveform_chunk_ms": pcm_chunk_ms,
        "waveform_chunk_samples": real_chunk_samples,
        "synthetic_tail_seconds": tail_padding_seconds,
        "synthetic_tail_samples": tail_samples,
        "input_finished_called": finish_input,
        "graph_calls_before_tail": graph_calls_before_tail,
        "graph_calls_after_tail_or_eof": len(calls) - graph_calls_before_tail,
        "graph_call_count": len(calls),
        "initial_state_sha256": initial_state_hash,
        "initial_state_tensor_sha256": initial_individual_hashes,
        "final_state_sha256": hash_state(states)[0],
        "chunks": calls,
        "node_samples": node_samples,
        "sherpa_original_result": {"text": text, "tokens": tokens, "timestamps_seconds": token_timestamps, "token_count": len(tokens)},
        "ort_greedy_ctc_argmax_ids": all_argmax_ids,
    }


def run_gap_probe(
    trial: Callable[..., dict[str, Any]],
    waveform: Any,
    sample_rate: int,
    original_inputs: list[str],
    original_outputs: list[str],
    added_outputs: list[str],
) -> dict[str, Any]:
    prefix_end = min(len(waveform), 2 * sample_rate)
    restart_start = min(len(waveform), prefix_end + round(0.2 * sample_rate))
    restart_end = min(len(waveform), restart_start + 2 * sample_rate)
    discarded = trial("gap_discarded_stream", waveform[:prefix_end], tail_seconds=0.0, finish_input=False)
    restart_samples = waveform[restart_start:restart_end]
    expected_chunks: list[tuple[dict[str, Any], dict[str, Any]]] = []
    comparisons = []

    def retain_chunk(sequence: int, feed: dict[str, Any], outputs: dict[str, Any]) -> None:
        expected_chunks.append((feed, outputs))

    def compare_chunk(sequence: int, feed: dict[str, Any], outputs: dict[str, Any]) -> None:
        if sequence >= len(expected_chunks):
            raise TraceError(f"gap clean oracle has an extra chunk at index {sequence}")
        expected_feed, expected_outputs = expected_chunks[sequence]
        context = f"restarted stream/clean oracle chunk {sequence}"
        compare_tensor_bytes(expected_feed, feed, original_inputs, context)
        compare_tensor_bytes(expected_outputs, outputs, original_outputs + added_outputs, context)
        comparisons.append({
            "chunk_seq": sequence,
            "input_tensor_count": len(original_inputs),
            "original_output_tensor_count": len(original_outputs),
            "intermediate_tensor_count": len(added_outputs),
            "bitwise_equal": True,
        })

    restarted = trial("gap_restarted_stream", restart_samples, observe_tensors=retain_chunk)
    clean = trial("gap_clean_oracle", restart_samples, observe_tensors=compare_chunk)
    if len(comparisons) != len(expected_chunks):
        raise TraceError("gap clean oracle executed fewer graph calls than the restarted stream")
    same_result = restarted["sherpa_original_result"] == clean["sherpa_original_result"]
    same_initial_state = restarted["initial_state_sha256"] == clean["initial_state_sha256"]
    isolated_old_state = restarted["initial_state_sha256"] != discarded["final_state_sha256"]
    if not same_result or not same_initial_state:
        raise TraceError("restarted stream differs from the clean oracle's sherpa result or initial state")
    if discarded["graph_call_count"] and not isolated_old_state:
        raise TraceError("restarted stream initial state matches the discarded stream's advanced state")

    observed = bool(discarded["graph_call_count"] and len(restart_samples) and comparisons)
    return {
        "status": "PASS" if observed else "NOT_OBSERVED_INSUFFICIENT_AUDIO_WINDOWS",
        "discarded_prefix_end_sample_exclusive": prefix_end,
        "restart_sample_start": restart_start,
        "restart_sample_end_exclusive": restart_end,
        "discarded_trace": discarded,
        "restarted_trace": restarted,
        "clean_oracle_trace": clean,
        "comparison": {
            "compared_graph_calls": len(comparisons),
            "bitwise_equal": True if comparisons else None,
            "sherpa_result_equal": same_result,
            "initial_states_equal": same_initial_state,
            "discarded_final_state_isolated": isolated_old_state,
            "chunks": comparisons,
        },
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    import numpy as np
    import onnx
    import onnxruntime as ort
    import sherpa_onnx

    model_dir = args.model_dir.resolve()
    model_path = args.model.resolve() if args.model else model_dir / "model.int8.onnx"
    tokens_path = args.tokens.resolve() if args.tokens else model_dir / "tokens.txt"
    audio_path = args.audio.resolve()
    for path in (model_path, tokens_path, audio_path):
        if not path.is_file() or path.is_symlink():
            raise TraceError(f"input file is missing or not regular: {path}")
    model_evidence = verify_frozen_file(model_dir, model_path.name)
    tokens_evidence = verify_frozen_file(model_dir, tokens_path.name)
    manifest_evidence = read_source_manifest(args.source_manifest.resolve(), model_path, model_evidence["sha256"], tokens_path, tokens_evidence["sha256"])
    waveform, audio_evidence = read_wave(audio_path)
    output_dir = args.output_dir.resolve()
    output_dir_for_run(output_dir)
    raw_dir = output_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    source_model = onnx.load(model_path, load_external_data=False)
    metadata = {item.key: item.value for item in source_model.metadata_props}
    try:
        feature_shift = int(metadata["decode_chunk_len"])
        feature_window = int(metadata["T"])
    except (KeyError, ValueError) as exc:
        raise TraceError(f"model metadata lacks valid decode_chunk_len/T: {exc}") from exc
    graph_inputs = [value.name for value in source_model.graph.input]
    graph_outputs = [value.name for value in source_model.graph.output]
    if not graph_inputs or graph_inputs[0] != "x" or "log_probs" not in graph_outputs:
        raise TraceError(f"unexpected Zipformer2 CTC graph input/output names: first input={graph_inputs[:1]}, outputs={graph_outputs[:3]}")

    instrumented_path = raw_dir / "instrumented_original_graph.onnx"
    instrumented_model, selected_nodes, instrumentation = prepare_intermediate_outputs(source_model)
    added_outputs = instrumentation["added_graph_outputs"]
    options = ort.SessionOptions()
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    options.intra_op_num_threads = args.ort_threads
    options.inter_op_num_threads = 1
    options.log_severity_level = 3
    options.enable_mem_pattern = True
    providers = ["CPUExecutionProvider"]
    session_start = time.perf_counter()
    original_session = ort.InferenceSession(str(model_path), sess_options=options, providers=providers)
    session_init_seconds = time.perf_counter() - session_start
    if [item.name for item in original_session.get_outputs()] != graph_outputs:
        raise TraceError("ORT session output order differs from the original graph")
    state_names, state_shapes, initial_states = state_shapes_and_init(original_session)
    x_input = original_session.get_inputs()[0]
    if len(x_input.shape) != 3 or x_input.shape[1] != feature_window or x_input.shape[2] != args.feature_dim:
        raise TraceError(f"feature/model contract mismatch: ORT x shape={x_input.shape}, metadata T={feature_window}, feature_dim={args.feature_dim}")
    if len(state_names) != 74 or len(graph_outputs) != 75:
        raise TraceError(f"expected 74 streaming states and 75 graph outputs, observed {len(state_names)} and {len(graph_outputs)}")

    instrumented_session = None

    def get_instrumented_session(feed: dict[str, Any]) -> Any:
        nonlocal instrumented_session
        if instrumented_session is not None:
            return instrumented_session
        probe_session = ort.InferenceSession(
            instrumented_model.SerializeToString(), sess_options=options, providers=providers
        )
        probe_results = probe_session.run(added_outputs, feed)
        probe_outputs = dict(zip(added_outputs, probe_results, strict=True))
        runtime_shapes = bind_runtime_shapes(instrumented_model, probe_outputs)
        onnx.save_model(instrumented_model, instrumented_path)
        candidate_session = ort.InferenceSession(str(instrumented_path), sess_options=options, providers=providers)
        if [item.name for item in candidate_session.get_outputs()] != graph_outputs + added_outputs:
            raise TraceError("instrumented ORT session output order differs from the annotated graph")
        original_signature = [(item.name, item.type, item.shape) for item in original_session.get_inputs()]
        if [(item.name, item.type, item.shape) for item in candidate_session.get_inputs()] != original_signature:
            raise TraceError("instrumented ORT session changed the original input contract")
        saved_probe_outputs = dict(zip(added_outputs, candidate_session.run(added_outputs, feed), strict=True))
        compare_tensor_bytes(probe_outputs, saved_probe_outputs, added_outputs, "before/after ONNX shape annotation")
        instrumentation["status"] = "SUCCEEDED"
        instrumentation["onnx_checker_status"] = "PASS"
        instrumentation["runtime_shape_probe"] = {
            "trial_id": "full_real_wav",
            "chunk_seq": 0,
            "input_feature_sha256": sha256_array(feed["x"]),
            "outputs": runtime_shapes,
            "saved_outputs_bitwise_equal_to_probe": True,
        }
        instrumented_session = candidate_session
        return instrumented_session

    recognizer_start = time.perf_counter()
    recognizer = sherpa_onnx.OnlineRecognizer.from_zipformer2_ctc(
        tokens=str(tokens_path),
        model=str(model_path),
        num_threads=args.ort_threads,
        sample_rate=args.sample_rate_hz,
        feature_dim=args.feature_dim,
        enable_endpoint_detection=False,
        decoding_method="greedy_search",
        provider="cpu",
    )
    recognizer_init_seconds = time.perf_counter() - recognizer_start

    token_table, blank_id = parse_tokens(tokens_path)
    sample_rate = audio_evidence["sample_rate_hz"]

    def trial(
        trial_id: str,
        samples: Any,
        tail_seconds: float = args.tail_padding_seconds,
        **kwargs: Any,
    ) -> dict[str, Any]:
        result = run_one_trial(
            trial_id=trial_id,
            recognizer=recognizer,
            original_session=original_session,
            get_instrumented_session=get_instrumented_session,
            state_names=state_names,
            state_shapes=state_shapes,
            initial_state_template=initial_states,
            selected_nodes=selected_nodes,
            real_samples=samples,
            sample_rate=sample_rate,
            feature_window=feature_window,
            feature_dim=args.feature_dim,
            feature_shift=feature_shift,
            pcm_chunk_ms=args.waveform_chunk_ms,
            tail_padding_seconds=tail_seconds,
            **kwargs,
        )
        result["ort_greedy_ctc_tokens"] = collapse_ctc(result.pop("ort_greedy_ctc_argmax_ids"), token_table, blank_id)
        result["ort_ctc_token_match_sherpa"] = (
            result["ort_greedy_ctc_tokens"] == result["sherpa_original_result"]["tokens"]
            if result["graph_call_count"] else None
        )
        return result

    try:
        full_trial = trial("full_real_wav", waveform)
        if instrumented_session is None:
            raise TraceError("the full WAV produced no ready feature window for the intermediate shape probe")
        instrumented_size, instrumented_hash = sha256_file(instrumented_path)
        no_tail_trial = trial("full_real_wav_no_tail", waveform, tail_seconds=0.0)
        short_samples_count = min(len(waveform), max(1, round(sample_rate * args.short_real_seconds)))
        short_samples = waveform[:short_samples_count]
        short_trial = trial("short_real_wav_probe", short_samples, tail_seconds=0.0)
        short_with_tail = trial("short_real_wav_with_tail", short_samples)
        silence_trial = trial("synthetic_silence", np.zeros(2 * sample_rate, dtype=np.float32), input_kind="synthetic_silence")
        gap_probe = run_gap_probe(trial, waveform, sample_rate, graph_inputs, graph_outputs, added_outputs)
    except Exception as exc:
        write_json(output_dir / "trace_stream.json", {
            "schema_version": 1,
            "trace_status": "FAIL",
            "source": {"model": model_evidence, "tokens": tokens_evidence, "manifest": manifest_evidence},
            "real_audio": audio_evidence,
            "instrumented_graph": instrumentation,
            "failure": {"type": type(exc).__name__, "message": str(exc)},
        })
        raise TraceError(f"stream trace failed: {exc}; diagnostic JSON written to {output_dir}") from exc

    traced_trials = [
        full_trial, no_tail_trial, short_trial, short_with_tail, silence_trial,
        gap_probe["discarded_trace"], gap_probe["restarted_trace"], gap_probe["clean_oracle_trace"],
    ]
    standard_boundary_profile = (
        sample_rate == args.sample_rate_hz == 16000
        and args.tail_padding_seconds == DEFAULT_TAIL_PADDING_SECONDS
        and args.short_real_seconds == DEFAULT_SHORT_REAL_SECONDS
    )
    extra_tail_calls = full_trial["graph_call_count"] - no_tail_trial["graph_call_count"]
    silence_result = silence_trial["sherpa_original_result"]
    silence_ok = bool(
        silence_trial["graph_call_count"] and not silence_result["text"] and not silence_result["tokens"]
        and silence_trial["ort_ctc_token_match_sherpa"]
    )
    trace_checks = {
        "full_real_wav_ctc_matches_sherpa": full_trial["ort_ctc_token_match_sherpa"] is True,
        "all_ready_trials_ctc_match_sherpa": all(
            result["ort_ctc_token_match_sherpa"] is True for result in traced_trials if result["graph_call_count"]
        ),
        "original_outputs_bitwise_equal": all(
            call["output_comparison"]["bitwise_equal"]
            and call["output_comparison"]["compared_tensor_count"] == len(graph_outputs)
            for result in traced_trials for call in result["chunks"]
        ),
        "silence_decodes_without_tokens": silence_ok,
        "tail_padding_adds_graph_calls": extra_tail_calls > 0 if standard_boundary_profile else None,
        "short_input_has_no_graph_call_without_tail": short_trial["graph_call_count"] == 0 if standard_boundary_profile else None,
        "short_input_has_graph_call_only_after_tail": (
            short_with_tail["graph_calls_before_tail"] == 0 and short_with_tail["graph_call_count"] > 0
            if standard_boundary_profile else None
        ),
        "gap_restarts_match_clean_oracle": (
            gap_probe["status"] == "PASS" if standard_boundary_profile or gap_probe["status"] == "PASS" else None
        ),
    }

    # Endpoint detection is intentionally disabled for the locked run, so Reset may report no endpoint to reset.
    reset_stream = recognizer.create_stream()
    reset_initial_states = {name: value.copy() for name, value in initial_states.items()}
    reset_initial_hash = hash_state(reset_initial_states)[0]
    try:
        explicit_reset_result = bool(recognizer.reset(reset_stream))
        explicit_reset_status = "SUCCEEDED" if explicit_reset_result else "NOT_OBSERVED_NO_ENDPOINT_OR_RESETTABLE_RESULT"
    except Exception as exc:
        explicit_reset_result = None
        explicit_reset_status = f"FAILED: {type(exc).__name__}: {exc}"

    source_refs = source_runtime_evidence()
    output = {
        "schema_version": 1,
        "source": {"model": model_evidence, "tokens": tokens_evidence, "manifest": manifest_evidence, "model_metadata": metadata},
        "environment": {
            "python_version": sys.version.split()[0],
            "platform": platform.platform(),
            "sherpa_onnx_version": getattr(sherpa_onnx, "__version__", "UNKNOWN"),
            "onnx_version": onnx.__version__,
            "onnxruntime_version": ort.__version__,
            "ort_providers": original_session.get_providers(),
            "ort_graph_optimization_level": "ORT_DISABLE_ALL",
            "ort_intra_op_threads": args.ort_threads,
            "ort_inter_op_threads": 1,
            "ort_session_init_seconds": session_init_seconds,
            "sherpa_recognizer_init_seconds": recognizer_init_seconds,
        },
        "trace_configuration": {
            "input_kind": "real_wav_fbank_from_same_sherpa_online_stream_plus_synthetic_zero_tail",
            "audio_role": "runtime_smoke_only_no_CER_ground_truth",
            "audio_license_status": "UNVERIFIED" if "test_wavs" in audio_evidence["path"] else "EXTERNAL_INPUT_LICENSE_NOT_ASSESSED_BY_TRACE",
            "feature_source": "sherpa_onnx.OnlineStream.get_frames(frame_index, T) from the exact stream passed to sherpa decode; same feature array is fed to independent ORT cache chain",
            "endpoint_detection": False,
            "decoding_method": "greedy_search",
            "waveform_chunk_ms": args.waveform_chunk_ms,
            "synthetic_tail_padding_seconds": args.tail_padding_seconds,
            "tail_padding_counts_as_real_audio": False,
            "short_probe_real_seconds_requested": args.short_real_seconds,
            "feature_dim": args.feature_dim,
            "decode_chunk_len_feature_frames": feature_shift,
            "graph_window_T_feature_frames": feature_window,
            "graph_input_shape": [1, feature_window, args.feature_dim],
            "model_state_input_count": len(state_names),
            "state_names": state_names,
            "input_frame_start_rule": "chunk_seq * decode_chunk_len; each ORT x is [1,T,feature_dim] and is read before sherpa decodes that ready window",
            "runtime_readiness_observation": "The trace drains only when recognizer.is_ready(stream) returns true; runtime source references and hashes are listed separately.",
            "runtime_source_references": source_refs,
            "original_graph_outputs_preserved": instrumentation["original_outputs_preserved_in_order"],
            "original_output_comparison": "dtype, shape and C-order bytes for all 75 outputs on each chunk; each session advances its own state",
            "hardware_candidate_selection": "NOT_PERFORMED_PC_TRACE_ONLY",
        },
        "instrumented_graph": {
            **instrumentation,
            "path": repo_path(instrumented_path),
            "bytes": instrumented_size,
            "sha256": instrumented_hash,
            "original_graph_input_names": graph_inputs,
            "original_graph_output_names": graph_outputs,
            "intermediate_nodes": selected_nodes,
            "node_sample_file": "node_samples.json",
        },
        "real_audio": audio_evidence,
        "main_trace": full_trial,
        "no_tail_probe": {
            "trace": no_tail_trial,
            "graph_call_count_difference_with_tail": extra_tail_calls,
        },
        "short_input_probe": {
            "real_samples": short_samples_count,
            "status": "GRAPH_CALLS_OBSERVED" if short_trial["graph_call_count"] else "NO_GRAPH_CALL_BELOW_MODEL_READY_THRESHOLD",
            "trace": short_trial,
            "tail_padded_trace": short_with_tail,
            "tail_status": "GRAPH_CALLS_OBSERVED" if short_with_tail["graph_call_count"] else "NO_GRAPH_CALL_BELOW_MODEL_READY_THRESHOLD",
        },
        "silence_probe": {
            "status": "PASS" if silence_ok else "FAIL",
            "trace": silence_trial,
        },
        "upstream_gap_probe": gap_probe,
        "reset_probe": {
            "explicit_recognizer_reset_status": explicit_reset_status,
            "explicit_recognizer_reset_returned": explicit_reset_result,
            "endpoint_detection_enabled": False,
            "fresh_stream_initial_state_sha256": reset_initial_hash,
            "fresh_stream_initial_state_matches_model_initial_state": reset_initial_hash == full_trial["initial_state_sha256"],
            "reset_test_limit": "A fresh stream initialization was observed; endpoint-triggered sherpa reset was not forced because endpoint detection is disabled in this trace profile.",
        },
        "standard_boundary_profile": standard_boundary_profile,
        "trace_checks": trace_checks,
        "trace_status": "PASS" if all(check is not False for check in trace_checks.values()) else "FAIL",
        "known_unverified": ["This PC trace does not validate ARM32 timing or PL suitability.", "Per-node samples expose only the selected DynamicQuantizeLinear and MatMulInteger outputs; this is not exhaustive intermediate activation capture."],
    }
    all_node_samples = [sample for trial in traced_trials for sample in trial["node_samples"]]
    write_json(output_dir / "trace_stream.json", output)
    write_json(output_dir / "node_samples.json", {"schema_version": 1, "model_sha256": model_evidence["sha256"], "samples": all_node_samples})
    if output["trace_status"] != "PASS":
        failed_checks = ", ".join(name for name, passed in trace_checks.items() if passed is False)
        raise TraceError(f"stream trace checks failed: {failed_checks}; diagnostic JSON files were written")
    return output


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL_DIR)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--tokens", type=Path)
    parser.add_argument("--source-manifest", type=Path, default=DEFAULT_SOURCE_MANIFEST)
    parser.add_argument("--audio", type=Path, default=DEFAULT_AUDIO, help="mono signed 16-bit PCM WAV")
    parser.add_argument("--output-dir", type=Path, required=True, help="fresh reports/P1-002/<run> directory")
    parser.add_argument("--sample-rate-hz", type=int, default=16000, help="model training sample rate used by sherpa Fbank")
    parser.add_argument("--feature-dim", type=int, default=80)
    parser.add_argument("--waveform-chunk-ms", type=int, default=100)
    parser.add_argument("--tail-padding-seconds", type=float, default=DEFAULT_TAIL_PADDING_SECONDS)
    parser.add_argument("--short-real-seconds", type=float, default=DEFAULT_SHORT_REAL_SECONDS)
    parser.add_argument("--ort-threads", type=int, default=1)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        result = run(args)
    except (TraceError, OSError, ValueError, RuntimeError) as exc:
        print(f"trace_stream: ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"status": result["trace_status"], "graph_calls": result["main_trace"]["graph_call_count"], "ort_ctc_matches_sherpa": result["main_trace"]["ort_ctc_token_match_sherpa"], "transcript": result["main_trace"]["sherpa_original_result"]["text"], "output_dir": repo_path(args.output_dir)}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
