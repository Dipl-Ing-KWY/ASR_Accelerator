#!/usr/bin/env python3
"""Prepare the opt-in third projection candidate and its offline evidence."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
import sherpa_onnx
from onnx import TensorProto, helper, numpy_helper

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "model_preparation"))
from compile_work_schedule import compile_schedule, load_profile
from reference_pack import pack

from fixed_projection_config import load_projection_config


FROZEN_MODEL_SHA256 = "68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a"
LEGACY_NODES = ("/out/MatMul_quant", "/feed_forward3/out_proj/MatMul_quant")
THIRD_NODE = "/feed_forward3/out_proj_1/MatMul_quant"
TRIPLE_BOUNDARIES = {
    LEGACY_NODES[0]: (
        ["/Reshape_output_0_quantized", "onnx::MatMul_9146_quantized",
         "/Reshape_output_0_zero_point", "onnx::MatMul_9146_zero_point"],
        ["/out/MatMul_output_0_output_quantized"],
        "FixedMatMulInteger",
    ),
    LEGACY_NODES[1]: (
        ["/feed_forward3/out_proj/Sub_2_output_0_quantized", "onnx::MatMul_9247_quantized",
         "/feed_forward3/out_proj/Sub_2_output_0_zero_point", "onnx::MatMul_9247_zero_point"],
        ["/feed_forward3/out_proj/MatMul_output_0_output_quantized"],
        "FixedMatMulInteger",
    ),
    THIRD_NODE: (
        ["/feed_forward3/out_proj_1/Sub_2_output_0_quantized", "onnx::MatMul_9336_quantized",
         "/feed_forward3/out_proj_1/Sub_2_output_0_zero_point", "onnx::MatMul_9336_zero_point"],
        ["/feed_forward3/out_proj_1/MatMul_output_0_output_quantized"],
        "FixedMatMulIntegerFfn3Next",
    ),
}
EXPECTED_SHAPES = ([32, 1, 640], [640, 192], [32, 1, 192])
CAPTURE_TARGETS = (
    ("out", LEGACY_NODES[0], [1, 32, 2432], [2432, 192], [1, 32, 192]),
    ("ffn", LEGACY_NODES[1], [32, 1, 640], [640, 192], [32, 1, 192]),
    ("ffn3_next", THIRD_NODE, [32, 1, 640], [640, 192], [32, 1, 192]),
)
WEIGHT_SHAPES = {
    LEGACY_NODES[0]: [2432, 192],
    LEGACY_NODES[1]: [640, 192],
    THIRD_NODE: [640, 192],
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def identify(path: Path) -> dict:
    resolved = path.resolve()
    try:
        name = resolved.relative_to(ROOT).as_posix()
    except ValueError:
        name = str(resolved)
    return {"path": name, "sha256": sha256(resolved), "bytes": resolved.stat().st_size}


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def tensor_meta(model: onnx.ModelProto) -> dict[str, tuple[int, list[int | str | None]]]:
    result = {}
    for value in list(model.graph.input) + list(model.graph.output) + list(model.graph.value_info):
        tensor_type = value.type.tensor_type
        if not tensor_type.elem_type:
            continue
        dims = []
        for dim in tensor_type.shape.dim:
            dims.append(dim.dim_value if dim.HasField("dim_value") else (dim.dim_param or None))
        result[value.name] = (tensor_type.elem_type, dims)
    return result


def make_capture_graph(source: onnx.ModelProto, out_path: Path) -> None:
    # Frozen graph metadata retains element types and scalar rank but omits the
    # static activation/result extents. Use ONNX shape inference for type/rank,
    # then bind the unresolved extents to this task's fixed shape contract.
    inferred = onnx.shape_inference.infer_shapes(source, strict_mode=False, data_prop=True)
    meta = tensor_meta(inferred)
    graph = inferred
    selected = []
    for prefix, node_name, a_shape, b_shape, y_shape in CAPTURE_TARGETS:
        inputs, outputs, _ = TRIPLE_BOUNDARIES[node_name]
        expected = {
            inputs[0]: (TensorProto.UINT8, a_shape),
            inputs[2]: (TensorProto.UINT8, []),
            outputs[0]: (TensorProto.INT32, y_shape),
        }
        for name, (dtype, shape) in expected.items():
            observed = meta.get(name)
            if observed is None or observed[0] != dtype:
                raise ValueError(f"source ONNX inferred dtype mismatch for capture tensor {name}: {observed}")
            if name == inputs[2] and observed[1] != []:
                raise ValueError(f"activation zero point must be scalar by ONNX metadata: {observed}")
            if name != inputs[2] and observed[1] and len(observed[1]) != len(shape):
                raise ValueError(f"source ONNX inferred rank mismatch for capture tensor {name}: {observed}")
            graph.graph.output.append(helper.make_tensor_value_info(name, dtype, shape))
        selected.append({"prefix": prefix, "node": node_name, "inputs": inputs, "outputs": outputs})
    onnx.checker.check_model(graph)
    onnx.save_model(graph, out_path)


def make_triple_graph(source: onnx.ModelProto, out_path: Path, weights: dict[str, np.ndarray]) -> dict:
    model = copy.deepcopy(source)
    if any(op.domain == "asr.test.hal" for op in model.opset_import):
        raise ValueError("source already imports asr.test.hal")
    by_name = {}
    for i, node in enumerate(model.graph.node):
        if node.name in TRIPLE_BOUNDARIES:
            by_name.setdefault(node.name, []).append((i, node))
    if set(by_name) != set(TRIPLE_BOUNDARIES) or any(len(v) != 1 for v in by_name.values()):
        raise ValueError("source must contain exactly one of each frozen projection node")
    originals = {}
    blocks = []
    for name, (inputs, outputs, replacement) in TRIPLE_BOUNDARIES.items():
        index, node = by_name[name][0]
        originals[name] = (index, copy.deepcopy(node))
        if (node.domain not in ("", "ai.onnx") or node.op_type != "MatMulInteger"
                or list(node.input) != inputs or list(node.output) != outputs or node.attribute):
            raise ValueError(f"unexpected frozen source node contract: {name}")
        b = weights[inputs[1]]
        zb = weights[inputs[3]]
        if b.dtype != np.int8 or list(b.shape) != WEIGHT_SHAPES[name] or zb.dtype != np.int8 or zb.shape != () or int(zb) != 0:
            raise ValueError(f"weight or B zero-point contract mismatch: {name}")
        node.domain = "asr.test.hal"
        node.op_type = replacement
        blocks.append({"node": name, "custom_op": replacement,
                       "weight_name": inputs[1],
                       "weight_sha256": hashlib.sha256(b.tobytes()).hexdigest()})
    model.opset_import.append(helper.make_opsetid("asr.test.hal", 1))
    onnx.checker.check_model(model)

    # The only permitted source-model edits are the three selected node fields and
    # one custom-domain opset import.
    reverted = copy.deepcopy(model)
    for name, (index, old) in originals.items():
        reverted.graph.node[index].CopyFrom(old)
    kept = [op for op in reverted.opset_import if op.domain != "asr.test.hal"]
    del reverted.opset_import[:]
    reverted.opset_import.extend(kept)
    if reverted.SerializeToString() != source.SerializeToString():
        raise ValueError("triple graph changed frozen model outside three approved replacements")
    onnx.save_model(model, out_path)
    return {"nodes": blocks, "guard": "PASS: only three domain/op_type replacements and asr.test.hal v1 import"}


def first_stream_inputs(model_path: Path, audio_path: Path, tokens_path: Path,
                        capture_graph_path: Path) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    """Reuse the P1-005 first full_real chunk and model state initialization path."""
    import trace_stream as trace

    model = onnx.load(model_path, load_external_data=False)
    options = ort.SessionOptions()
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(capture_graph_path), sess_options=options,
                                   providers=["CPUExecutionProvider"])
    state_names, _, initial = trace.state_shapes_and_init(session)
    metadata = {x.key: x.value for x in model.metadata_props}
    shift = int(metadata["decode_chunk_len"])
    window = int(metadata["T"])
    waveform, wave_info = trace.read_wave(audio_path)
    if wave_info["sample_rate_hz"] != 16000:
        raise ValueError("P1-005 capture requires 16 kHz mono WAV")
    recognizer = sherpa_onnx.OnlineRecognizer.from_zipformer2_ctc(
        tokens=str(tokens_path), model=str(model_path), num_threads=1,
        sample_rate=16000, feature_dim=80, enable_endpoint_detection=False,
        decoding_method="greedy_search", provider="cpu")
    stream = recognizer.create_stream()
    for start in range(0, len(waveform), 1600):
        stream.accept_waveform(16000, waveform[start:start + 1600])
        if recognizer.is_ready(stream):
            break
    if not recognizer.is_ready(stream):
        stream.accept_waveform(16000, np.zeros(round(0.66 * 16000), dtype=np.float32))
    if not recognizer.is_ready(stream):
        raise ValueError("audio did not produce a first streaming chunk")
    feat = np.asarray(stream.get_frames(0, window), dtype=np.float32).reshape(1, window, 80)
    feed = {"x": feat, **{name: value.copy() for name, value in initial.items()}}
    output_names = [x.name for x in session.get_outputs()]
    values = session.run(output_names, feed)
    result = dict(zip(output_names, values, strict=True))
    inputs = {name: np.asarray(value) for name, value in feed.items()}
    return inputs, result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--capture", required=True, type=Path,
                        help="P1-005 first-chunk capture.npz; used to bind the existing FFN3 candidate")
    parser.add_argument("--audio", required=True, type=Path)
    parser.add_argument("--tokens", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    model_path = args.model.resolve(strict=True)
    capture_path = args.capture.resolve(strict=True)
    audio_path, tokens_path = args.audio.resolve(strict=True), args.tokens.resolve(strict=True)
    output = args.output_dir.resolve()
    if output.exists():
        raise FileExistsError(output)
    if sha256(model_path) != FROZEN_MODEL_SHA256:
        raise ValueError("source model SHA-256 does not match frozen P1-001 model")
    for path in (audio_path, tokens_path):
        if not path.is_file():
            raise FileNotFoundError(path)
    source = onnx.load(model_path, load_external_data=False)
    if any(t.data_location == TensorProto.EXTERNAL for t in source.graph.initializer):
        raise ValueError("external-data source model is unsupported")
    weights = {t.name: numpy_helper.to_array(t) for t in source.graph.initializer}
    cfg = load_projection_config()
    ffn3 = next((x for x in cfg["blocks"] if x["node"] == LEGACY_NODES[1]), None)
    if ffn3 != {"node": LEGACY_NODES[1], "a_shape": [32, 1, 640],
                "b_shape": [640, 192], "y_shape": [32, 1, 192]}:
        raise ValueError("legacy FFN3 block identity/geometry changed")

    output.mkdir(parents=True)
    capture_graph = output / "capture_graph.onnx"
    triple_graph = output / "model.third_test_hal.onnx"
    make_capture_graph(source, capture_graph)
    graph_record = make_triple_graph(source, triple_graph, weights)

    feed, captured = first_stream_inputs(model_path, audio_path, tokens_path, capture_graph)
    all_captures = {}
    for prefix, node_name, *_ in CAPTURE_TARGETS:
        inputs, outputs, _ = TRIPLE_BOUNDARIES[node_name]
        all_captures[f"{prefix}_a"] = captured[inputs[0]]
        all_captures[f"{prefix}_za"] = captured[inputs[2]]
        all_captures[f"{prefix}_y"] = captured[outputs[0]]
    a, za, y = (all_captures[f"ffn3_next_{suffix}"] for suffix in ("a", "za", "y"))
    b = weights[TRIPLE_BOUNDARIES[THIRD_NODE][0][1]]
    if (a.dtype != np.uint8 or list(a.shape) != EXPECTED_SHAPES[0]
            or za.dtype != np.uint8 or za.shape != ()
            or y.dtype != np.int32 or list(y.shape) != EXPECTED_SHAPES[2]
            or list(b.shape) != EXPECTED_SHAPES[1] or b.dtype != np.int8):
        raise ValueError("third projection runtime capture dtype/shape mismatch")
    oracle = (a.astype(np.int64) - np.int64(za)) @ b.astype(np.int64)
    if not np.array_equal(oracle, y.astype(np.int64)):
        raise ValueError("third projection capture differs from independent INT64 oracle")
    old_capture = np.load(capture_path, allow_pickle=False)
    for key in ("out_a", "out_za", "out_y", "ffn_a", "ffn_za", "ffn_y"):
        if key not in old_capture:
            raise ValueError(f"P1-005 capture missing {key}")
    for key in ("out_a", "out_za", "out_y", "ffn_a", "ffn_za", "ffn_y"):
        if not np.array_equal(old_capture[key], all_captures[key]):
            raise ValueError(f"replayed first-chunk tensor differs from P1-005 capture: {key}")
    capture_out = output / "capture.npz"
    np.savez(capture_out, **all_captures,
             ffn3_next_int64=oracle.astype(np.int64))
    np.savez(output / "session_inputs.npz", **feed)

    profile = load_profile()
    schedule = compile_schedule(32, 640, 192, profile=profile)
    if len(schedule["works"]) != 96:
        raise ValueError("third candidate schedule must contain exactly 96 works")
    legacy_dir = ROOT / "model/prepared/20261123-navigator-8x8-reference/ffn3"
    legacy_schedule = json.loads((legacy_dir / "schedule.json").read_text(encoding="utf-8"))
    if schedule != legacy_schedule:
        raise ValueError("third candidate schedule differs from frozen dual FFN3 schedule")
    tx = bytearray(schedule["staging"]["tx_bytes"])
    rx = bytearray()
    a2 = a.reshape(32, 640)
    y2 = y.reshape(32, 192)
    for work in schedule["works"]:
        packet = pack(work, a2, b, int(za))
        start = work["tx_slot_offset"]
        tx[start:start + len(packet)] = packet
        tile = y2[work["m0"]:work["m0"] + work["m_valid"],
                  work["n0"]:work["n0"] + work["n_valid"]]
        rx.extend(tile.astype("<i4").tobytes())
    candidate = output / "ffn3_next"
    candidate.mkdir()
    write_json(candidate / "schedule.json", schedule)
    if (candidate / "schedule.json").read_bytes() != (legacy_dir / "schedule.json").read_bytes():
        raise ValueError("third candidate schedule bytes are not identical to frozen dual FFN3")
    (candidate / "input_packets.bin").write_bytes(tx)
    (candidate / "output_packets.bin").write_bytes(rx)

    generator_paths = [
        Path(__file__).resolve(),
        ROOT / "scripts/model_preparation/compile_work_schedule.py",
        ROOT / "scripts/model_preparation/reference_pack.py",
        ROOT / "configs/model_preparation/navigator_dma_8x8_reference.json",
        ROOT / "configs/model_preparation/fixed_projection_reference.json",
        ROOT / "configs/model_preparation/fixed_source.json",
    ]

    manifest = {
        "schema_version": 1, "state": "REFERENCE_READY", "scope": "opt_in_third_candidate",
        "deployable": False, "source_model": identify(model_path),
        "audio": identify(audio_path), "tokens": identify(tokens_path),
        "p1_005_capture": identify(capture_path),
        "generators_and_contracts": [identify(path) for path in generator_paths],
        "schedule_profile": identify(ROOT / "configs/model_preparation/navigator_dma_8x8_reference.json"),
        "capture_graph": identify(capture_graph), "triple_graph": identify(triple_graph),
        "session_inputs": identify(output / "session_inputs.npz"),
        "capture": identify(capture_out),
        "candidate": {
            "node": THIRD_NODE, "custom_op": "asr.test.hal::FixedMatMulIntegerFfn3Next",
            "block_id": 3, "shape_id": 1, "a_shape": EXPECTED_SHAPES[0],
            "b_shape": EXPECTED_SHAPES[1], "y_shape": EXPECTED_SHAPES[2],
            "weight_name": TRIPLE_BOUNDARIES[THIRD_NODE][0][1],
            "weight_sha256": hashlib.sha256(b.tobytes()).hexdigest(),
            "weight_distinct_from_legacy_ffn3": not np.array_equal(
                b, weights[TRIPLE_BOUNDARIES[LEGACY_NODES[1]][0][1]]),
            "za": int(za), "zb": 0, "za_source": "runtime scalar U8",
            "work_count": len(schedule["works"]), "capture_matches_int64": True,
            "schedule_byte_identical_to_legacy_ffn3": True,
            "schedule_sha256": sha256(candidate / "schedule.json"),
            "input_packets_sha256": sha256(candidate / "input_packets.bin"),
            "output_packets_sha256": sha256(candidate / "output_packets.bin"),
        },
        "graph_guard": graph_record["guard"], "graph_nodes": graph_record["nodes"],
        "generated_files": {
            rel: {"bytes": (output / rel).stat().st_size, "sha256": sha256(output / rel)}
            for rel in ("model.third_test_hal.onnx", "capture_graph.onnx", "capture.npz",
                        "session_inputs.npz", "ffn3_next/schedule.json",
                        "ffn3_next/input_packets.bin", "ffn3_next/output_packets.bin")
        },
    }
    if manifest["candidate"]["weight_distinct_from_legacy_ffn3"] is not True:
        raise ValueError("third projection initializer must be distinct from legacy FFN3")
    write_json(output / "manifest.json", manifest)
    print(output)


if __name__ == "__main__":
    main()
