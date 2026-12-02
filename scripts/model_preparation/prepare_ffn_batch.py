#!/usr/bin/env python3
"""Prepare the opt-in 37-node, expanded 161-node, or 173-node GEMM candidate."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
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
from generate_hal_projection_tables import render, render_codec
from fixed_projection_config import load_projection_config
from generate_m6_control_profile import PROFILE as M6_PROFILE


FROZEN_MODEL_SHA256 = "68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a"
INVENTORY_PATH = ROOT / "reports/P7-002/20261126-gemm-mapping-audit/inventory.json"
P1_CAPTURE_PATH = ROOT / "reports/P1-005/20261123-dual-projection/raw/capture_final.npz"
OUT_NODE = "/out/MatMul_quant"
FFN3_NODE = "/feed_forward3/out_proj/MatMul_quant"
FFN3_NEXT_NODE = "/feed_forward3/out_proj_1/MatMul_quant"
TARGET_PATTERN = re.compile(r"^/feed_forward[123]/out_proj(?:_\d+)?/MatMul_quant$")
TOP_LEVEL_PATTERN = re.compile(r"^/(?:in_proj|out_proj)(?:_\d+)?/MatMul_quant$")
FFN_INPUT_PATTERN = re.compile(r"^/feed_forward[123]/in_proj(?:_\d+)?/MatMul_quant$")
LEGACY_COUNT = 37
EXPANDED_COUNT = 161
EXPANDED_WORK_COUNT = 8256
LINEAR_POS_COUNT = 173
LINEAR_POS_WORK_COUNT = 8696


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def bytes_sha256(value: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(value).tobytes()).hexdigest()


def identify(path: Path) -> dict:
    resolved = path.resolve(strict=True)
    try:
        name = resolved.relative_to(ROOT).as_posix()
    except ValueError:
        name = str(resolved)
    return {"path": name, "sha256": sha256(resolved), "bytes": resolved.stat().st_size}


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8", newline="\n")


def inventory_nodes(inventory: dict, *, expanded: bool = False,
                    linear_pos: bool = False) -> list[dict]:
    rows = inventory["nodes"]
    legacy = [row for row in rows if row["node"] == OUT_NODE or TARGET_PATTERN.fullmatch(row["node"])]
    if len(legacy) != LEGACY_COUNT or len({row["node"] for row in legacy}) != LEGACY_COUNT:
        raise ValueError(f"frozen inventory must identify exactly {LEGACY_COUNT} unique OUT/FFN out_proj nodes")
    chosen = list(legacy)
    if expanded:
        extra = [row for row in rows if (TOP_LEVEL_PATTERN.fullmatch(row["node"])
                                         or FFN_INPUT_PATTERN.fullmatch(row["node"]))
                 and row.get("transport_8x8", {}).get("fits") is True]
        if len(extra) != EXPANDED_COUNT - LEGACY_COUNT:
            raise ValueError("frozen inventory must identify exactly 124 expanded top-level/FFN in_proj nodes")
        if set(row["node"] for row in extra) & set(row["node"] for row in legacy):
            raise ValueError("expanded inventory groups overlap legacy projection nodes")
        chosen.extend(extra)
        expected_families = {
            "top_in": sum(bool(re.fullmatch(r"/in_proj(?:_\d+)?/MatMul_quant", row["node"])) for row in extra),
            "top_out": sum(bool(re.fullmatch(r"/out_proj(?:_\d+)?/MatMul_quant", row["node"])) for row in extra),
            "ffn_in": sum(bool(FFN_INPUT_PATTERN.fullmatch(row["node"])) for row in extra),
        }
        if expected_families != {"top_in": 52, "top_out": 60, "ffn_in": 12}:
            raise ValueError(f"expanded inventory family counts differ from reviewed capacity inventory: {expected_families}")
    if linear_pos:
        positional = [row for row in rows
                      if re.fullmatch(r"/linear_pos(?:_\d+)?/MatMul_quant", row["node"])
                      and row.get("transport_8x8", {}).get("fits") is True]
        if len(positional) != 12 or len({row["node"] for row in positional}) != 12:
            raise ValueError("frozen inventory must identify exactly 12 capacity-passing linear_pos nodes")
        if set(row["node"] for row in positional) & set(row["node"] for row in chosen):
            raise ValueError("linear_pos inventory overlaps existing projection nodes")
        expected_shapes = {
            (1, 319, 48): (319, 48, 16),
            (1, 159, 48): (159, 48, 16),
            (1, 79, 48): (79, 48, 16),
            (1, 39, 48): (39, 48, 32),
        }
        for row in positional:
            expected = expected_shapes.get(tuple(row["a_shape"]))
            if expected != (row["m"], row["k"], row["n"]):
                raise ValueError(f"unexpected frozen linear_pos shape for {row['node']}: {row['a_shape']}, {(row['m'], row['k'], row['n'])}")
        chosen.extend(positional)
    for row in chosen:
        if row.get("boundary") != "u8_dynamic_za_s8_zb0_i32":
            raise ValueError(f"unsupported numeric boundary for {row['node']}: {row.get('boundary')}")
        if row.get("transport_8x8", {}).get("fits") is not True:
            raise ValueError(f"8x8 profile rejects {row['node']}: {row.get('transport_8x8')}")
    by_name = {row["node"]: row for row in chosen}
    ids = {OUT_NODE: 1, FFN3_NODE: 2, FFN3_NEXT_NODE: 3}
    if not set(ids).issubset(by_name):
        raise ValueError("stable legacy node identities are missing from the inventory")
    legacy_names = {row["node"] for row in legacy}
    for row in sorted((row for row in legacy if row["node"] not in ids), key=lambda item: item["node"]):
        ids[row["node"]] = 4 + len(ids) - 3
    if expanded:
        expanded_rows = (row for row in chosen if row["node"] not in legacy_names
                         and not (linear_pos and row["node"].startswith("/linear_pos")))
        for row in sorted(expanded_rows, key=lambda item: item["node"]):
            ids[row["node"]] = LEGACY_COUNT + 1 + len(ids) - LEGACY_COUNT
    if linear_pos:
        positional_rows = sorted((row for row in chosen if row["node"].startswith("/linear_pos")),
                                 key=lambda item: item["node"])
        for row in positional_rows:
            ids[row["node"]] = EXPANDED_COUNT + 1 + len(ids) - EXPANDED_COUNT
    result = []
    for name, projection_id in sorted(ids.items(), key=lambda item: item[1]):
        row = by_name[name]
        a_shape = row["a_shape"]
        y_shape = row["y_shape"]
        b_shape = [row["k"], row["n"]]
        if (a_shape[-1] != row["k"] or int(np.prod(a_shape[:-1])) != row["m"]
                or y_shape != [*a_shape[:-1], row["n"]]):
            raise ValueError(f"inventory dimensions do not close for {name}")
        result.append({
            "name": f"p{projection_id}", "projection_id": projection_id,
            "node": name, "a_shape": a_shape, "b_shape": b_shape,
            "y_shape": y_shape, "m": row["m"], "k": row["k"], "n": row["n"],
            "weight_name": row["weight_initializer"],
            "profile_op": row["profile_op"], "calls": row["calls"],
        })
    expected_count = LINEAR_POS_COUNT if linear_pos else (EXPANDED_COUNT if expanded else LEGACY_COUNT)
    if [block["projection_id"] for block in result] != list(range(1, expected_count + 1)):
        raise ValueError(f"projection IDs are not a dense stable range 1..{expected_count}")
    expanded_names = sorted(row["node"] for row in chosen if row["node"] not in legacy_names
                            and not (linear_pos and row["node"].startswith("/linear_pos")))
    if expanded and [block["node"] for block in result[LEGACY_COUNT:EXPANDED_COUNT]] != expanded_names:
        raise ValueError("expanded projection IDs must follow exact node-name sort after stable legacy IDs")
    if linear_pos:
        positional_names = sorted(row["node"] for row in chosen if row["node"].startswith("/linear_pos"))
        actual_positional = [block["node"] for block in result[EXPANDED_COUNT:]]
        if actual_positional != positional_names or [block["projection_id"] for block in result[EXPANDED_COUNT:]] != list(range(162, 174)):
            raise ValueError("linear_pos projection IDs must be 162..173 in exact lexical node-name order")
    return result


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


def add_capture_outputs(source: onnx.ModelProto, blocks: list[dict], output_path: Path) -> None:
    inferred = onnx.shape_inference.infer_shapes(source, strict_mode=False, data_prop=True)
    metadata = tensor_meta(inferred)
    nodes = {node.name: node for node in inferred.graph.node}
    initializers = {tensor.name: numpy_helper.to_array(tensor) for tensor in inferred.graph.initializer}
    outputs = {value.name for value in inferred.graph.output}
    for block in blocks:
        node = nodes.get(block["node"])
        if node is None or node.op_type != "MatMulInteger" or node.domain not in ("", "ai.onnx"):
            raise ValueError(f"source graph node identity/op mismatch: {block['node']}")
        if len(node.input) != 4 or len(node.output) != 1:
            raise ValueError(f"unexpected MatMulInteger arity: {block['node']}")
        a_name, b_name, za_name, zb_name = node.input
        b = initializers.get(b_name)
        zb = initializers.get(zb_name)
        if (b is None or b.dtype != np.int8 or list(b.shape) != block["b_shape"]
                or b_name != block["weight_name"] or zb is None or zb.dtype != np.int8
                or zb.shape != () or int(zb) != 0):
            raise ValueError(f"source weight/Zb contract mismatch: {block['node']}")
        producer = {value: candidate for candidate in inferred.graph.node for value in candidate.output}.get(a_name)
        if (producer is None or producer.op_type != "DynamicQuantizeLinear"
                or len(producer.output) < 3 or producer.output[0] != a_name or producer.output[2] != za_name):
            raise ValueError(f"source A/Za boundary is not DynamicQuantizeLinear: {block['node']}")
        expected = ((a_name, TensorProto.UINT8, block["a_shape"]),
                    (za_name, TensorProto.UINT8, []),
                    (node.output[0], TensorProto.INT32, block["y_shape"]))
        for name, dtype, shape in expected:
            observed = metadata.get(name)
            if observed is None or observed[0] != dtype or (observed[1] and len(observed[1]) != len(shape)):
                raise ValueError(f"source tensor type/rank mismatch for {name}: {observed}")
            for actual, wanted in zip(observed[1], shape):
                if isinstance(actual, int) and actual != wanted:
                    raise ValueError(f"source tensor extent mismatch for {name}: {observed[1]} != {shape}")
            if name not in outputs:
                inferred.graph.output.append(helper.make_tensor_value_info(name, dtype, shape))
                outputs.add(name)
        block.update(a_tensor=a_name, za_tensor=za_name, y_tensor=node.output[0],
                     weight_name=b_name, weight_sha256=bytes_sha256(b))
    onnx.checker.check_model(inferred)
    onnx.save_model(inferred, output_path)


def rewrite_batch_graph(source: onnx.ModelProto, blocks: list[dict], output_path: Path) -> dict:
    model = copy.deepcopy(source)
    if any(op.domain == "asr.test.hal" for op in model.opset_import):
        raise ValueError("source already imports asr.test.hal")
    by_name: dict[str, list[tuple[int, onnx.NodeProto]]] = {}
    for index, node in enumerate(model.graph.node):
        if node.name in {block["node"] for block in blocks}:
            by_name.setdefault(node.name, []).append((index, node))
    if set(by_name) != {block["node"] for block in blocks} or any(len(items) != 1 for items in by_name.values()):
        raise ValueError("source graph must contain exactly one of each inventory node")
    originals = {}
    for block in blocks:
        index, node = by_name[block["node"]][0]
        if node.op_type != "MatMulInteger" or node.domain not in ("", "ai.onnx") or node.attribute:
            raise ValueError(f"unexpected source node contract: {block['node']}")
        if len(node.input) != 4 or node.input[1] != block["weight_name"]:
            raise ValueError(f"source edge/weight identity differs from inventory: {block['node']}")
        originals[block["node"]] = (index, copy.deepcopy(node))
        node.domain = "asr.test.hal"
        node.op_type = "FixedMatMulIntegerBatch"
        node.attribute.extend([helper.make_attribute("projection_id", block["projection_id"])])
    model.opset_import.append(helper.make_opsetid("asr.test.hal", 1))
    onnx.checker.check_model(model)
    reverted = copy.deepcopy(model)
    for _name, (index, old) in originals.items():
        reverted.graph.node[index].CopyFrom(old)
    kept = [op for op in reverted.opset_import if op.domain != "asr.test.hal"]
    del reverted.opset_import[:]
    reverted.opset_import.extend(kept)
    if reverted.SerializeToString() != source.SerializeToString():
        raise ValueError(f"graph revert guard failed: changes exceed approved {len(blocks)} node rewrites and opset import")
    onnx.save_model(model, output_path)
    return {"guard": f"PASS: only {len(blocks)} domain/op_type/attribute rewrites and asr.test.hal v1 import"}


def first_stream_inputs(model_path: Path, audio_path: Path, tokens_path: Path,
                        capture_graph_path: Path) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    import trace_stream as trace

    model = onnx.load(model_path, load_external_data=False)
    options = ort.SessionOptions()
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(capture_graph_path), sess_options=options,
                                   providers=["CPUExecutionProvider"])
    _, _, initial = trace.state_shapes_and_init(session)
    metadata = {item.key: item.value for item in model.metadata_props}
    window = int(metadata["T"])
    waveform, wave_info = trace.read_wave(audio_path)
    if wave_info["sample_rate_hz"] != 16000:
        raise ValueError("batch capture requires 16 kHz mono WAV")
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
    names = [item.name for item in session.get_outputs()]
    values = session.run(names, feed)
    return feed, dict(zip(names, values, strict=True))


def render_generated(output: Path, blocks: list[dict], profile_identity: dict,
                     inventory_identity: dict, source_model_identity: dict,
                     *, expanded: bool = False, linear_pos: bool = False,
                     scope: str | None = None) -> None:
    generated = output / "generated"
    generated.mkdir()
    table_manifest = {
        "profile": {"sha256": profile_identity["sha256"]},
        "reference_config": {"sha256": inventory_identity["sha256"]},
        "blocks": [], "files": {},
    }
    for block in blocks:
        schedule_path = output / block["name"] / "schedule.json"
        schedule_hash = sha256(schedule_path)
        table_manifest["blocks"].append({"name": block["name"], "node": block["node"]})
        table_manifest["files"][block["name"] + "/schedule.json"] = {"sha256": schedule_hash}
    # render()/render_codec() read the validated manifest and schedules by the
    # same interface used for published P1-006 bundles.
    tables_manifest = {
        "schema_version": 1, "state": "REFERENCE_READY",
        "scope": scope or ("opt_in_linear_pos_gemm_candidate" if linear_pos else
                  "opt_in_expanded_gemm_candidate" if expanded else "opt_in_ffn_batch_candidate"),
        "deployable": False, "source_model": source_model_identity,
        "inventory": inventory_identity, "schedule_profile": profile_identity,
        "blocks": [{"name": block["name"], "node": block["node"],
                    "a_shape": block["a_shape"], "b_shape": block["b_shape"],
                    "y_shape": block["y_shape"], "projection_id": block["projection_id"],
                    "weight_sha256": block["weight_sha256"]}
                   for block in blocks],
        "files": table_manifest["files"], "profile": table_manifest["profile"],
        "reference_config": table_manifest["reference_config"],
    }
    write_json(output / "manifest.json", tables_manifest)
    write_json(output / "tables_manifest.json", tables_manifest)
    table_manifest["manifest_sha256"] = sha256(output / "tables_manifest.json")
    (generated / "ffn_batch_profiles.inc").write_text(
        render(output, table_manifest) +
        "static const Profile *const kBatchProfiles[] = {" +
        ", ".join(f"&p{block['projection_id']}_profile" for block in blocks) + "};\n",
        encoding="ascii", newline="\n")
    (generated / "ffn_batch_codecs.inc").write_text(
        render_codec(output, table_manifest) +
        "static const CodecProfile *const kBatchCodecs[] = {" +
        ", ".join(f"&p{block['projection_id']}_codec" for block in blocks) + "};\n",
        encoding="ascii", newline="\n")
    shape_lines = ["// Generated from the validated FFN batch schedule manifest; do not edit.",
                   f"// Candidate manifest SHA-256: {table_manifest['manifest_sha256']}",
                   f"// Inventory SHA-256: {inventory_identity['sha256']}",
                   "static const OpShape kBatchShapes[] = {"]
    for block in blocks:
        shape_lines.append(
                '    {static_cast<hal::Projection>(%d), "%s", "%s", "%s", {%s}, {%s}, {%s}},' % (
                block["projection_id"] - 1, block["node"], block["weight_sha256"], sha256(output / block["name"] / "schedule.json"),
                ", ".join(map(str, block["a_shape"])),
                ", ".join(map(str, block["b_shape"])), ", ".join(map(str, block["y_shape"]))))
    shape_lines.extend(("};", ""))
    (generated / "ffn_batch_shapes.inc").write_text("\n".join(shape_lines), encoding="ascii", newline="\n")


def build_control_profile(output: Path, blocks: list[dict], schedules: dict[str, dict],
                          candidate_manifest_sha: str, *, expanded: bool = False,
                          linear_pos: bool = False) -> dict:
    profile = json.loads(M6_PROFILE.read_text(encoding="utf-8"))
    profile.pop("vectors", None)
    profile.pop("verification", None)
    works = []
    for block in blocks:
        schedule = schedules[block["name"]]
        for work in schedule["works"]:
            works.append({
                "name": f"P{block['projection_id']}_{work['work_id']}",
                "block_id": block["projection_id"], "shape_id": 1,
                "work_id": work["work_id"],
                "expect_in_bytes": work["input_bytes"], "expect_out_bytes": work["output_bytes"],
                "k_total": schedule["gemm"]["k"], "m0": work["m0"], "n0": work["n0"],
                "m_valid": work["m_valid"], "n_valid": work["n_valid"],
            })
    selectors = {(work["block_id"], work["shape_id"], work["work_id"]) for work in works}
    if len(selectors) != len(works):
        raise ValueError("duplicate batch control selectors")
    profile.update(profile_id=("linear-pos-gemm-offline-candidate-v1" if linear_pos else
                              "expanded-gemm-offline-candidate-v1" if expanded else "ffn-batch-offline-candidate-v1"),
                   task_id="P7-002",
                   purpose=("offline linear_pos GEMM candidate" if linear_pos else
                            "offline expanded GEMM candidate" if expanded else "offline FFN output-projection batch candidate"),
                   works=works, projection_candidate_manifest_sha256=candidate_manifest_sha,
                   projection_bundle_sha256=candidate_manifest_sha)
    identities = ({"BUILD_ID": 0xF600000A, "CONFIG_ID": 0xF600030A} if linear_pos else
                  {"BUILD_ID": 0xF6000009, "CONFIG_ID": 0xF6000309} if expanded
                  else {"BUILD_ID": 0xF6000008, "CONFIG_ID": 0xF6000308})
    profile["constants"].update(identities,
        MAX_IN_PACKET_BYTES=max(work["expect_in_bytes"] for work in works),
        MAX_OUT_PACKET_BYTES=max(work["expect_out_bytes"] for work in works))
    for name, value in identities.items():
        profile["registers"][name]["reset"] = value
    write_json(output / "control_profile.json", profile)
    return profile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--audio", type=Path, required=True,
                        help="frozen model test_wavs/0.wav")
    parser.add_argument("--tokens", type=Path, required=True)
    parser.add_argument("--inventory", type=Path, default=INVENTORY_PATH)
    parser.add_argument("--p1-capture", type=Path, default=P1_CAPTURE_PATH)
    parser.add_argument("--expanded", action="store_true",
                        help="include the reviewed 161-node 8x8 capacity-passing set")
    parser.add_argument("--linear-pos", action="store_true",
                        help="include the 161-node 8x8 expansion and 12 capacity-passing linear_pos nodes")
    parser.add_argument("--output-dir", type=Path,
                        default=ROOT / "build/tests/ffn-batch-candidate")
    args = parser.parse_args()
    expanded = args.expanded or args.linear_pos
    model_path = args.model.resolve(strict=True)
    audio_path = args.audio.resolve(strict=True)
    tokens_path = args.tokens.resolve(strict=True)
    inventory_path = args.inventory.resolve(strict=True)
    p1_capture_path = args.p1_capture.resolve(strict=True)
    output = args.output_dir.resolve()
    if output.exists():
        raise FileExistsError(output)
    if sha256(model_path) != FROZEN_MODEL_SHA256:
        raise ValueError("source model SHA-256 does not match the frozen P1-001 model")
    if sha256(inventory_path) != "0a2e498cda580b5c0a6a3f48b2dbb70d5c2f330bd43c09f47401721a92347f06":
        raise ValueError("inventory SHA-256 differs from the reviewed 2026-11-26 capacity audit")
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    if inventory.get("deployable") is not False or inventory["sources"]["model"]["sha256"] != FROZEN_MODEL_SHA256:
        raise ValueError("inventory is not bound to the frozen non-deployable source model")
    blocks = inventory_nodes(inventory, expanded=expanded, linear_pos=args.linear_pos)
    source = onnx.load(model_path, load_external_data=False)
    if any(tensor.data_location == TensorProto.EXTERNAL for tensor in source.graph.initializer):
        raise ValueError("external-data source model is unsupported")
    weights = {tensor.name: numpy_helper.to_array(tensor) for tensor in source.graph.initializer}

    output.mkdir(parents=True)
    capture_graph_path = output / "capture_graph.onnx"
    model_out = output / "model.ffn_batch_test_hal.onnx"
    add_capture_outputs(source, blocks, capture_graph_path)
    graph_guard = rewrite_batch_graph(source, blocks, model_out)
    feed, captured = first_stream_inputs(model_path, audio_path, tokens_path, capture_graph_path)

    old_capture = np.load(p1_capture_path, allow_pickle=False)
    capture_values = {}
    schedules = {}
    profile = load_profile()
    for block in blocks:
        pid = block["projection_id"]
        a, za, y = captured[block["a_tensor"]], captured[block["za_tensor"]], captured[block["y_tensor"]]
        b = weights[block["weight_name"]]
        if (a.dtype != np.uint8 or list(a.shape) != block["a_shape"] or za.dtype != np.uint8
                or za.shape != () or y.dtype != np.int32 or list(y.shape) != block["y_shape"]
                or b.dtype != np.int8 or list(b.shape) != block["b_shape"]):
            raise ValueError(f"runtime capture dtype/shape mismatch for {block['node']}")
        oracle = (a.reshape(block["m"], block["k"]).astype(np.int64) - int(za)) @ b.astype(np.int64)
        if not np.array_equal(oracle.reshape(block["y_shape"]), y.astype(np.int64)):
            raise ValueError(f"INT64 capture oracle mismatch for {block['node']}")
        capture_values.update({f"p{pid}_a": a, f"p{pid}_za": za, f"p{pid}_y": y})
        schedule = compile_schedule(block["m"], block["k"], block["n"], profile=profile)
        schedules[block["name"]] = schedule
        candidate_dir = output / block["name"]
        candidate_dir.mkdir()
        write_json(candidate_dir / "schedule.json", schedule)
        tx = bytearray(schedule["staging"]["tx_bytes"])
        rx = bytearray()
        a2, y2 = a.reshape(block["m"], block["k"]), y.reshape(block["m"], block["n"])
        for work in schedule["works"]:
            packet = pack(work, a2, b, int(za))
            offset = work["tx_slot_offset"]
            tx[offset:offset + len(packet)] = packet
            tile = y2[work["m0"]:work["m0"] + work["m_valid"],
                      work["n0"]:work["n0"] + work["n_valid"]]
            rx.extend(tile.astype("<i4").tobytes())
        (candidate_dir / "input_packets.bin").write_bytes(tx)
        (candidate_dir / "output_packets.bin").write_bytes(rx)
        block.update(za=int(za), zb=0, work_count=len(schedule["works"]),
                     schedule_sha256=sha256(candidate_dir / "schedule.json"),
                     input_packets_sha256=sha256(candidate_dir / "input_packets.bin"),
                     output_packets_sha256=sha256(candidate_dir / "output_packets.bin"),
                     capture_matches_int64=True)
        if block["node"] == OUT_NODE:
            for key in ("out_a", "out_za", "out_y"):
                if key not in old_capture or not np.array_equal(old_capture[key], {"out_a": a, "out_za": za, "out_y": y}[key]):
                    raise ValueError(f"first-chunk replay differs from P1-005 capture: {key}")
        if block["node"] == FFN3_NODE:
            for key in ("ffn_a", "ffn_za", "ffn_y"):
                if key not in old_capture or not np.array_equal(old_capture[key], {"ffn_a": a, "ffn_za": za, "ffn_y": y}[key]):
                    raise ValueError(f"first-chunk replay differs from P1-005 capture: {key}")

    np.savez(output / "capture.npz", **capture_values)
    np.savez(output / "session_inputs.npz", **feed)
    source_model_identity = identify(model_path)
    inventory_identity = identify(inventory_path)
    profile_identity = identify(ROOT / "configs/model_preparation/navigator_dma_8x8_reference.json")
    render_generated(output, blocks, profile_identity, inventory_identity, source_model_identity,
                     expanded=expanded, linear_pos=args.linear_pos)
    table_manifest_hash = sha256(output / "manifest.json")
    control = build_control_profile(output, blocks, schedules, table_manifest_hash,
                                    expanded=expanded, linear_pos=args.linear_pos)
    total_works = sum(block["work_count"] for block in blocks)
    expected_works = LINEAR_POS_WORK_COUNT if args.linear_pos else (EXPANDED_WORK_COUNT if expanded else None)
    if expected_works is not None and total_works != expected_works:
        raise ValueError(f"candidate schedules must contain {expected_works} unmangled work rows; got {total_works}")

    generator_paths = [Path(__file__).resolve(),
                       ROOT / "scripts/model_preparation/compile_work_schedule.py",
                       ROOT / "scripts/model_preparation/reference_pack.py",
                       ROOT / "scripts/model_preparation/generate_hal_projection_tables.py",
                       ROOT / "scripts/model_preparation/audit_gemm_mapping.py",
                       ROOT / "configs/model_preparation/navigator_dma_8x8_reference.json",
                       inventory_path, M6_PROFILE]
    manifest = {
        "schema_version": 1, "state": "REFERENCE_READY",
        "scope": ("opt_in_linear_pos_gemm_candidate" if args.linear_pos else
                  "opt_in_expanded_gemm_candidate" if expanded else "opt_in_ffn_batch_candidate"),
        "deployable": False, "source_model": source_model_identity,
        "audio": identify(audio_path), "tokens": identify(tokens_path),
        "p1_005_capture": identify(p1_capture_path), "inventory": inventory_identity,
        "schedule_profile": profile_identity, "m6_profile_template": identify(M6_PROFILE),
        "generators_and_contracts": [identify(path) for path in generator_paths],
        "graph": identify(model_out), "capture_graph": identify(capture_graph_path),
        "mode": "linear_pos" if args.linear_pos else "expanded" if expanded else "legacy",
        "session_inputs": identify(output / "session_inputs.npz"),
        "capture": identify(output / "capture.npz"),
        "candidate_manifest_sha256": table_manifest_hash,
        "tables_manifest": identify(output / "tables_manifest.json"),
        "control_profile": identify(output / "control_profile.json"),
        "control_profile_rows": len(control["works"]), "graph_guard": graph_guard["guard"],
        "custom_op": {"domain": "asr.test.hal", "op": "FixedMatMulIntegerBatch", "version": 1,
                      "attribute": "projection_id"},
        "projection_count": len(blocks), "schedule_work_rows": total_works,
        "blocks": blocks,
        "generated_files": {
            relative: {"bytes": (output / relative).stat().st_size, "sha256": sha256(output / relative)}
            for relative in ["model.ffn_batch_test_hal.onnx", "capture_graph.onnx", "capture.npz",
                             "session_inputs.npz", "control_profile.json", "tables_manifest.json",
                             "generated/ffn_batch_profiles.inc", "generated/ffn_batch_codecs.inc",
                             "generated/ffn_batch_shapes.inc"]
        },
    }
    write_json(output / "manifest.json", manifest)
    print(output)


if __name__ == "__main__":
    main()
