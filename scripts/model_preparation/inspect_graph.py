#!/usr/bin/env python3
"""Inventory a frozen ONNX graph and export its separately optimized ORT graph."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE_MANIFEST = REPO_ROOT / "model" / "metadata" / "model_source_manifest.json"


class GraphError(RuntimeError):
    pass


def sha256_file(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            size += len(block)
            digest.update(block)
    return size, digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def write_json_artifact(path: Path, value: Any) -> dict[str, Any]:
    content = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return {"path": repo_path(path), "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}


def repo_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return resolved.as_posix()


def check_manifest(model_path: Path, model_sha256: str, manifest_path: Path) -> dict[str, Any]:
    try:
        manifest_bytes = manifest_path.read_bytes()
        manifest = json.loads(manifest_bytes)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GraphError(f"cannot read source manifest {manifest_path}: {exc}") from exc
    model_rel = repo_path(model_path)
    found = [entry for entry in manifest.get("files", []) if entry.get("path") == model_rel]
    if len(found) != 1:
        raise GraphError(f"source manifest must contain exactly one entry for {model_rel}; found {len(found)}")
    entry = found[0]
    expected = entry.get("installed_sha256") or entry.get("sha256")
    if expected != model_sha256 or entry.get("verification_status") != "VERIFIED":
        raise GraphError(f"model hash does not match verified source manifest: {model_rel}")
    if manifest.get("verification_status") != "SOURCE_FILES_VERIFIED":
        raise GraphError("source manifest is not marked SOURCE_FILES_VERIFIED")
    return {
        "path": repo_path(manifest_path),
        "sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "model_path": model_rel,
        "model_sha256": model_sha256,
        "manifest_verification_status": manifest["verification_status"],
    }


def dim_value(dim: Any) -> dict[str, Any]:
    if dim.HasField("dim_value"):
        return {"value": int(dim.dim_value), "source": "dim_value"}
    if dim.HasField("dim_param"):
        return {"symbol": dim.dim_param, "source": "dim_param"}
    return {"value": None, "source": "unknown"}


def type_info(value_info: Any) -> dict[str, Any]:
    t = value_info.type
    if t.HasField("tensor_type"):
        tensor = t.tensor_type
        return {
            "name": value_info.name,
            "kind": "tensor",
            "dtype": tensor.elem_type,
            "dtype_name": _tensor_dtype_name(tensor.elem_type),
            "rank": len(tensor.shape.dim) if tensor.HasField("shape") else None,
            "dims": [dim_value(d) for d in tensor.shape.dim] if tensor.HasField("shape") else None,
        }
    return {"name": value_info.name, "kind": "non_tensor", "type_repr": str(t).strip()}


def _tensor_dtype_name(elem_type: int) -> str:
    try:
        import onnx

        return onnx.TensorProto.DataType.Name(elem_type)
    except Exception:
        return f"ONNX_DTYPE_{elem_type}"


def tensor_summary(tensor: Any) -> dict[str, Any]:
    return {
        "name": tensor.name,
        "dtype": int(tensor.data_type),
        "dtype_name": _tensor_dtype_name(int(tensor.data_type)),
        "dims": [int(value) for value in tensor.dims],
        "data_location": "EXTERNAL" if tensor.data_location == 1 else "INLINE",
        "external_data": [{"key": item.key, "value": item.value} for item in tensor.external_data],
        "raw_data_bytes": len(tensor.raw_data) if tensor.raw_data else None,
    }


def _text(value: bytes) -> str:
    return value.decode("utf-8", errors="replace")


def attribute_summary(attribute: Any) -> dict[str, Any]:
    import onnx

    result: dict[str, Any] = {"name": attribute.name, "type": onnx.AttributeProto.AttributeType.Name(attribute.type)}
    if attribute.type == onnx.AttributeProto.FLOAT:
        result["value"] = float(attribute.f)
    elif attribute.type == onnx.AttributeProto.INT:
        result["value"] = int(attribute.i)
    elif attribute.type == onnx.AttributeProto.STRING:
        result["value"] = _text(attribute.s)
    elif attribute.type == onnx.AttributeProto.FLOATS:
        result["value"] = [float(value) for value in attribute.floats]
    elif attribute.type == onnx.AttributeProto.INTS:
        result["value"] = [int(value) for value in attribute.ints]
    elif attribute.type == onnx.AttributeProto.STRINGS:
        result["value"] = [_text(value) for value in attribute.strings]
    elif attribute.type == onnx.AttributeProto.TENSOR:
        result["value"] = tensor_summary(attribute.t)
    elif attribute.type == onnx.AttributeProto.TENSORS:
        result["value"] = [tensor_summary(value) for value in attribute.tensors]
    elif attribute.type == onnx.AttributeProto.GRAPH:
        result["value"] = {"name": attribute.g.name, "node_count": len(attribute.g.node)}
    elif attribute.type == onnx.AttributeProto.GRAPHS:
        result["value"] = [{"name": graph.name, "node_count": len(graph.node)} for graph in attribute.graphs]
    elif attribute.type == onnx.AttributeProto.SPARSE_TENSOR:
        sparse = attribute.sparse_tensor
        result["value"] = {"dims": [int(v) for v in sparse.dims], "values": tensor_summary(sparse.values), "indices": tensor_summary(sparse.indices)}
    elif attribute.type == onnx.AttributeProto.TYPE_PROTO:
        result["value"] = str(attribute.tp).strip()
    elif attribute.type == onnx.AttributeProto.TYPE_PROTOS:
        result["value"] = [str(value).strip() for value in attribute.type_protos]
    return result


def node_inventory(model: Any) -> list[dict[str, Any]]:
    opset_by_domain = {entry.domain: int(entry.version) for entry in model.opset_import}
    nodes: list[dict[str, Any]] = []
    for index, node in enumerate(model.graph.node):
        domain = node.domain or "ai.onnx"
        node_name = node.name or f"{node.op_type}_{index}"
        nodes.append(
            {
                "index": index,
                "stable_id": f"{domain}::{node.op_type}::{index:05d}:{node_name}",
                "name": node.name,
                "domain": domain,
                "op_type": node.op_type,
                "opset": opset_by_domain.get(node.domain),
                "inputs": list(node.input),
                "outputs": list(node.output),
                "attributes": [attribute_summary(attribute) for attribute in node.attribute],
                "doc_string": node.doc_string or None,
            }
        )
    return nodes


def op_counts(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counter = Counter((node["domain"], node["op_type"], node["opset"]) for node in nodes)
    return [
        {"domain": domain, "op_type": op_type, "opset": opset, "count": count}
        for (domain, op_type, opset), count in sorted(counter.items(), key=lambda item: item[0])
    ]


def node_correspondence(original_nodes: list[dict[str, Any]], optimized_nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Map exported nodes using tensor producer names that survive ORT rewriting."""
    producer = {edge: node for node in original_nodes for edge in node["outputs"] if edge}
    comparable = ("name", "domain", "op_type", "opset", "attributes", "inputs", "outputs")
    relation = []
    for optimized in optimized_nodes:
        anchors = {edge: producer[edge] for edge in optimized["outputs"] if edge in producer}
        sources = {node["stable_id"]: node for node in anchors.values()}
        status = "UNRESOLVED"
        if sources:
            status = "SHARED_OUTPUT_ANCHOR"
            if len(sources) == 1:
                original = next(iter(sources.values()))
                if all(original[key] == optimized[key] for key in comparable):
                    status = "UNCHANGED_NODE_FIELDS"
        relation.append({
            "optimized_node": optimized["stable_id"],
            "status": status,
            "original_output_producers": {edge: node["stable_id"] for edge, node in anchors.items()},
        })
    return relation


def external_data_inventory(model: Any, model_path: Path) -> dict[str, Any]:
    initializers = []
    seen: set[str] = set()
    entries: list[dict[str, Any]] = []
    for tensor in model.graph.initializer:
        if tensor.data_location != 1:
            continue
        data = {item.key: item.value for item in tensor.external_data}
        location = data.get("location")
        item: dict[str, Any] = {"tensor_name": tensor.name, "location": location, "offset": data.get("offset"), "length": data.get("length")}
        if not location:
            item["status"] = "INVALID_MISSING_LOCATION"
        else:
            rel = PurePosixPath(location)
            if rel.is_absolute() or "\\" in location or any(part in {".", ".."} for part in rel.parts):
                item["status"] = "INVALID_UNSAFE_PATH"
            else:
                path = (model_path.parent / Path(*rel.parts)).resolve()
                try:
                    path.relative_to(model_path.parent.resolve())
                except ValueError:
                    item["status"] = "INVALID_PATH_ESCAPE"
                else:
                    if path not in seen:
                        seen.add(str(path))
                        if path.is_file() and not path.is_symlink():
                            size, digest = sha256_file(path)
                            item.update({"status": "VERIFIED_FILE_PRESENT", "file": repo_path(path), "file_bytes": size, "file_sha256": digest})
                        else:
                            item.update({"status": "MISSING_FILE", "file": repo_path(path)})
                    else:
                        item["status"] = "SHARED_EXTERNAL_FILE"
        entries.append(item)
    return {"external_initializer_count": len(entries), "references": entries, "all_external_data_verified": all(item["status"] in {"VERIFIED_FILE_PRESENT", "SHARED_EXTERNAL_FILE"} for item in entries)}


def build_value_tables(model: Any, inferred_model: Any | None) -> tuple[dict[str, dict[str, Any]], dict[str, str], set[str]]:
    values: dict[str, dict[str, Any]] = {}
    source_kind: dict[str, str] = {}
    graph_input_names = {value.name for value in model.graph.input}
    initializer_names = {value.name for value in model.graph.initializer}
    for container_name, graph in (("original", model.graph), ("inferred", inferred_model.graph if inferred_model is not None else None)):
        if graph is None:
            continue
        for value in list(graph.input) + list(graph.output) + list(graph.value_info):
            info = type_info(value)
            existing = values.get(info["name"])
            if existing is None or (existing.get("rank") is None and info.get("rank") is not None):
                values[info["name"]] = info
    for initializer in model.graph.initializer:
        summary = tensor_summary(initializer)
        values[initializer.name] = {
            "name": initializer.name,
            "kind": "initializer",
            "dtype": summary["dtype"],
            "dtype_name": summary["dtype_name"],
            "rank": len(summary["dims"]),
            "dims": [{"value": dim, "source": "initializer"} for dim in summary["dims"]],
        }
        source_kind[initializer.name] = "initializer"
    for name in graph_input_names:
        source_kind.setdefault(name, "graph_input")
    for name in values:
        source_kind.setdefault(name, "computed_tensor")
    return values, source_kind, initializer_names


def initializer_small_values(model: Any, names: set[str]) -> dict[str, Any]:
    import numpy as np
    from onnx import numpy_helper

    values: dict[str, Any] = {}
    for tensor in model.graph.initializer:
        if tensor.name not in names or "scale" not in tensor.name.lower() and "zero" not in tensor.name.lower():
            continue
        summary: dict[str, Any] = {"dtype_name": _tensor_dtype_name(int(tensor.data_type)), "dims": [int(value) for value in tensor.dims]}
        try:
            array = numpy_helper.to_array(tensor)
            if array.size <= 64:
                summary["values"] = array.reshape(-1).tolist()
            else:
                summary["value_sha256"] = hashlib.sha256(array.tobytes(order="C")).hexdigest()
                summary["element_count"] = int(array.size)
        except Exception as exc:
            summary["values_status"] = f"UNAVAILABLE: {exc}"
        values[tensor.name] = summary
    return values


def quantization_site_inventory(model: Any, tensors: dict[str, dict[str, Any]], source_kind: dict[str, str]) -> list[dict[str, Any]]:
    producers: dict[str, tuple[dict[str, Any], int]] = {}
    nodes = node_inventory(model)
    for node in nodes:
        for output_index, name in enumerate(node["outputs"]):
            if name:
                producers[name] = (node, output_index)
    quantized_types = {"DynamicQuantizeLinear", "QuantizeLinear", "DequantizeLinear", "MatMulInteger", "QLinearMatMul", "QLinearConv", "ConvInteger"}
    result: list[dict[str, Any]] = []
    for node in nodes:
        if node["op_type"] not in quantized_types:
            continue
        slots: list[str]
        if node["op_type"] == "DynamicQuantizeLinear":
            slots = ["x", "y", "y_scale", "y_zero_point"][: len(node["inputs"])]
        elif node["op_type"] in {"QuantizeLinear", "DequantizeLinear"}:
            slots = ["x", "y_scale", "y_zero_point"][: len(node["inputs"])]
        elif node["op_type"] == "MatMulInteger":
            slots = ["A", "B", "A_zero_point", "B_zero_point"][: len(node["inputs"])]
        elif node["op_type"] == "QLinearMatMul":
            slots = ["A", "A_scale", "A_zero_point", "B", "B_scale", "B_zero_point", "Y_scale", "Y_zero_point"][: len(node["inputs"])]
        else:
            slots = [f"input_{index}" for index in range(len(node["inputs"]))]
        inputs = []
        for slot, name in zip(slots, node["inputs"]):
            info = tensors.get(name, {"name": name})
            producer = producers.get(name)
            relation = None
            if producer is not None:
                producer_node, output_index = producer
                relation = {"producer_stable_id": producer_node["stable_id"], "producer_op_type": producer_node["op_type"], "producer_output_index": output_index}
            inputs.append({"slot": slot, "name": name, "dtype_name": info.get("dtype_name"), "dims": info.get("dims"), "source": source_kind.get(name, "empty_optional_input"), "producer": relation})
        attributes = {attribute["name"]: attribute.get("value") for attribute in node["attributes"]}
        result.append(
            {
                "stable_id": node["stable_id"],
                "op_type": node["op_type"],
                "domain": node["domain"],
                "opset": node["opset"],
                "inputs": inputs,
                "outputs": node["outputs"],
                "attributes": attributes,
                "interpretation_note": "Recorded ONNX tensor sources/types and graph edges only; hardware signedness/support is not inferred from model name or initializer dtype.",
            }
        )
    return result


def graph_summary(model: Any, path: Path, digest: str, nodes: list[dict[str, Any]], external: dict[str, Any]) -> dict[str, Any]:
    import onnx

    initializer_dtype_counts = Counter(_tensor_dtype_name(int(value.data_type)) for value in model.graph.initializer)
    return {
        "path": repo_path(path),
        "sha256": digest,
        "bytes": path.stat().st_size,
        "ir_version": int(model.ir_version),
        "opset_imports": [{"domain": entry.domain or "ai.onnx", "version": int(entry.version)} for entry in model.opset_import],
        "metadata_props": {entry.key: entry.value for entry in model.metadata_props},
        "node_count": len(nodes),
        "initializer_count": len(model.graph.initializer),
        "initializer_dtype_counts": dict(sorted(initializer_dtype_counts.items())),
        "graph_inputs": [type_info(value) for value in model.graph.input if value.name not in {initializer.name for initializer in model.graph.initializer}],
        "graph_outputs": [type_info(value) for value in model.graph.output],
        "external_data": external,
        "checker_status": "NOT_RUN",
    }


def output_dir_for_run(path: Path) -> None:
    if path.exists() and any(path.iterdir()):
        raise GraphError(f"output-dir is not empty; use a new run directory: {path}")
    path.mkdir(parents=True, exist_ok=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True, help="frozen original ONNX file")
    parser.add_argument("--source-manifest", type=Path, default=DEFAULT_SOURCE_MANIFEST)
    parser.add_argument("--output-dir", type=Path, required=True, help="fresh reports/<task>/<run> directory")
    parser.add_argument("--optimization-level", choices=("DISABLE", "BASIC", "EXTENDED", "ALL"), default="EXTENDED")
    parser.add_argument("--no-ort-optimized-model", action="store_true", help="inventory only; ORT execution graph is marked NOT_RUN")
    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> dict[str, Any]:
    try:
        import onnx
        import onnxruntime as ort
    except ImportError as exc:
        raise GraphError(f"missing required ONNX/ONNX Runtime dependency: {exc}") from exc

    model_path = args.model.resolve()
    if not model_path.is_file() or model_path.is_symlink():
        raise GraphError(f"model path is not a regular file: {model_path}")
    model_bytes, model_hash = sha256_file(model_path)
    source_evidence = check_manifest(model_path, model_hash, args.source_manifest.resolve())
    output_dir = args.output_dir.resolve()
    output_dir_for_run(output_dir)
    try:
        model = onnx.load(model_path, load_external_data=False)
    except Exception as exc:
        raise GraphError(f"cannot parse original ONNX graph: {exc}") from exc
    if model_bytes == 0:
        raise GraphError("model file is empty")

    start = time.perf_counter()
    inference: dict[str, Any]
    inferred_model = None
    try:
        inferred_model = onnx.shape_inference.infer_shapes(model, strict_mode=False, data_prop=True)
        inference = {"status": "SUCCEEDED", "elapsed_seconds": time.perf_counter() - start, "strict_mode": False, "data_prop": True}
    except Exception as exc:
        inference = {"status": "FAILED", "elapsed_seconds": time.perf_counter() - start, "error": f"{type(exc).__name__}: {exc}", "strict_mode": False, "data_prop": True}

    original_nodes = node_inventory(model)
    external = external_data_inventory(model, model_path)
    values, source_kind, initializer_names = build_value_tables(model, inferred_model)
    q_sites = quantization_site_inventory(model, values, source_kind)
    q_counts = Counter(site["op_type"] for site in q_sites)
    base_summary = graph_summary(model, model_path, model_hash, original_nodes, external)
    base_summary["checker_status"] = "SUCCEEDED"
    try:
        onnx.checker.check_model(model, full_check=False)
    except Exception as exc:
        base_summary["checker_status"] = "FAILED"
        base_summary["checker_error"] = f"{type(exc).__name__}: {exc}"

    all_tensors = [values[name] for name in sorted(values)]
    unresolved = []
    for tensor in all_tensors:
        if tensor.get("rank") is None or tensor.get("dims") is None or any(dim.get("source") == "unknown" for dim in tensor.get("dims", [])):
            unresolved.append(tensor["name"])
    raw_dir = output_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    tensors_artifact = write_json_artifact(raw_dir / "tensors.json", all_tensors)
    quantization_artifact = write_json_artifact(raw_dir / "quantization_sites.json", q_sites)
    contracts = {
        "schema_version": 1,
        "model_sha256": model_hash,
        "source_manifest": source_evidence,
        "shape_inference": inference,
        "tensor_count": len(all_tensors),
        "unresolved_shape_tensor_names": unresolved,
        "tensors_artifact": tensors_artifact,
        "initializer_quant_parameters": initializer_small_values(model, initializer_names),
        "quantization_sites_artifact": quantization_artifact,
        "quantization_site_counts": dict(sorted(q_counts.items())),
        "support_status": "ANALYSIS_ONLY_NO_HARDWARE_SELECTION",
    }
    runtime_graph: dict[str, Any] = {"status": "NOT_RUN", "reason": "disabled by --no-ort-optimized-model"}
    ort_optimized_path = raw_dir / "ort_optimized_model.onnx"
    if not args.no_ort_optimized_model:
        raw_dir.mkdir(parents=True, exist_ok=True)
        level_names = {
            "DISABLE": ort.GraphOptimizationLevel.ORT_DISABLE_ALL,
            "BASIC": ort.GraphOptimizationLevel.ORT_ENABLE_BASIC,
            "EXTENDED": ort.GraphOptimizationLevel.ORT_ENABLE_EXTENDED,
            "ALL": ort.GraphOptimizationLevel.ORT_ENABLE_ALL,
        }
        options = ort.SessionOptions()
        options.graph_optimization_level = level_names[args.optimization_level]
        options.optimized_model_filepath = str(ort_optimized_path)
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        ort_start = time.perf_counter()
        try:
            session = ort.InferenceSession(str(model_path), sess_options=options, providers=["CPUExecutionProvider"])
            # Force Session creation and retain ordered runtime I/O metadata.
            ort_inputs = [{"name": item.name, "type": item.type, "shape": item.shape} for item in session.get_inputs()]
            ort_outputs = [{"name": item.name, "type": item.type, "shape": item.shape} for item in session.get_outputs()]
            if not ort_optimized_path.is_file():
                raise GraphError("ORT session loaded but did not emit the requested optimized model")
            optimized_bytes, optimized_hash = sha256_file(ort_optimized_path)
            optimized_model = onnx.load(ort_optimized_path, load_external_data=False)
            optimized_nodes = node_inventory(optimized_model)
            optimized_nodes_artifact = write_json_artifact(raw_dir / "ort_optimized_nodes.json", optimized_nodes)
            correspondence = node_correspondence(original_nodes, optimized_nodes)
            correspondence_summary = {
                "status_counts": dict(sorted(Counter(record["status"] for record in correspondence).items())),
                "artifact": write_json_artifact(raw_dir / "ort_node_correspondence.json", correspondence),
                "scope": "Original output producers identified from shared tensor names. Fusion membership is unverified.",
            }
            runtime_graph = {
                "status": "SUCCEEDED",
                "elapsed_session_init_seconds": time.perf_counter() - ort_start,
                "ort_version": ort.__version__,
                "provider_requested": "CPUExecutionProvider",
                "providers_used": session.get_providers(),
                "graph_optimization_level": args.optimization_level,
                "intra_op_num_threads": 1,
                "inter_op_num_threads": 1,
                "runtime_inputs": ort_inputs,
                "runtime_outputs": ort_outputs,
                "optimized_model": {"path": repo_path(ort_optimized_path), "bytes": optimized_bytes, "sha256": optimized_hash},
                "optimized_graph": {
                    "node_count": len(optimized_nodes),
                    "operator_counts": op_counts(optimized_nodes),
                    "node_inventory_artifact": optimized_nodes_artifact,
                    "node_correspondence": correspondence_summary,
                    "difference_vs_original_node_count": len(optimized_nodes) - len(original_nodes),
                    "external_data": external_data_inventory(optimized_model, ort_optimized_path),
                },
            }
        except Exception as exc:
            if ort_optimized_path.exists():
                ort_optimized_path.unlink()
            runtime_graph = {
                "status": "FAILED",
                "elapsed_session_init_seconds": time.perf_counter() - ort_start,
                "ort_version": ort.__version__,
                "provider_requested": "CPUExecutionProvider",
                "graph_optimization_level": args.optimization_level,
                "error": f"{type(exc).__name__}: {exc}",
            }

    environment = {
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
        "onnx_version": onnx.__version__,
        "onnxruntime_version": ort.__version__,
        "provider": "CPUExecutionProvider",
    }
    inventory = {
        "schema_version": 1,
        "source": {"model_path": repo_path(model_path), "model_sha256": model_hash, "source_manifest": source_evidence},
        "environment": environment,
        "original_graph": base_summary,
        "original_operator_counts": op_counts(original_nodes),
        "original_nodes_artifact": write_json_artifact(raw_dir / "original_nodes.json", original_nodes),
        "ort_optimized_execution_graph": runtime_graph,
        "quantization_op_counts": dict(sorted(q_counts.items())),
        "analysis_status": "STATIC_GRAPH_INVENTORY_COMPLETE" if base_summary["checker_status"] == "SUCCEEDED" else "STATIC_GRAPH_INVENTORY_WITH_CHECKER_ERROR",
        "hardware_candidate_selection": "NOT_PERFORMED",
    }
    write_json(output_dir / "operator_inventory.json", inventory)
    write_json(output_dir / "tensor_contracts.json", contracts)
    if base_summary["checker_status"] != "SUCCEEDED":
        raise GraphError(f"ONNX checker failed; inventory files were written: {base_summary.get('checker_error')}")
    if runtime_graph["status"] == "FAILED":
        raise GraphError(f"ORT optimized graph export failed; inventory files were written: {runtime_graph.get('error')}")
    if runtime_graph["status"] == "SUCCEEDED":
        optimized_graph = runtime_graph["optimized_graph"]
        write_json(
            output_dir / "ort_optimized_operator_inventory.json",
            {
                "schema_version": 1,
                "source_model_sha256": model_hash,
                "environment": environment,
                "optimization_config": {
                    "ort_version": ort.__version__,
                    "provider_requested": "CPUExecutionProvider",
                    "providers_used": runtime_graph["providers_used"],
                    "graph_optimization_level": args.optimization_level,
                    "intra_op_num_threads": 1,
                    "inter_op_num_threads": 1,
                },
                "optimized_model": runtime_graph["optimized_model"],
                "optimized_graph": {
                    "node_count": optimized_graph["node_count"],
                    "operator_counts": optimized_graph["operator_counts"],
                    "difference_vs_original_node_count": optimized_graph["difference_vs_original_node_count"],
                    "node_inventory_artifact": optimized_graph["node_inventory_artifact"],
                    "node_correspondence": optimized_graph["node_correspondence"],
                    "external_data": optimized_graph["external_data"],
                },
            },
        )
    return inventory


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        result = run(args)
    except (GraphError, OSError, ValueError) as exc:
        print(f"inspect_graph: ERROR: {exc}", file=sys.stderr)
        return 2
    runtime = result["ort_optimized_execution_graph"]
    print(json.dumps({"status": result["analysis_status"], "original_nodes": result["original_graph"]["node_count"], "ort_optimized_status": runtime["status"], "ort_nodes": runtime.get("optimized_graph", {}).get("node_count"), "output_dir": repo_path(args.output_dir)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
