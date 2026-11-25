"""Derive the host reference contract and compare the measured P1-005 candidates."""

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

ROOT = Path(__file__).resolve().parents[2]
SOURCE_LOCK = ROOT / "configs/model_preparation/fixed_source.json"
PROJECTION_CONFIG = ROOT / "configs/model_preparation/fixed_projection_reference.json"


def identify(path):
    return {"path": path.resolve().relative_to(ROOT).as_posix()
            if path.resolve().is_relative_to(ROOT) else str(path.resolve()),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def summarize_candidates(candidates, nodes, weights, events):
    rows = []
    for name, op, a_shape, w_shape, y_shape in candidates:
        node = nodes[name]
        selected = [e for e in events if e.get("name") == f"{name}_kernel_time"]
        if not selected or any(
            e["args"]["op_name"] != op or e["args"]["provider"] != "CPUExecutionProvider"
            or e["args"]["input_type_shape"][0] != {"float": a_shape}
            or e["args"]["output_type_shape"] != [{"float": y_shape}]
            for e in selected
        ):
            raise ValueError(f"profile lacks consistent CPU shape/dispatch for {name}")
        weight = weights[node.input[1]]
        expected = "Conv" if op == "Conv" else "MatMulInteger"
        weight_type = np.float32 if op == "Conv" else np.int8
        if node.op_type != expected or weight.shape != tuple(w_shape) or weight.dtype != weight_type:
            raise ValueError(f"unexpected original op/weight for {name}")
        macs = math.prod(y_shape) * (w_shape[1] if op == "Conv" else w_shape[0])
        durations = [e["dur"] for e in selected]
        rows.append({
            "node": name, "original_op": expected, "profiled_cpu_op": op,
            "profiled_input_shape": a_shape, "original_weight_shape": w_shape,
            "profiled_output_shape": y_shape, "calls": len(durations),
            "cpu_kernel_us": durations, "cpu_kernel_total_us": sum(durations),
            "macs_per_call": macs, "weight_bytes": weight.nbytes,
        })
    return rows


def derive(model_path, profile_path, node_name="/out/MatMul_quant"):
    model_id = identify(model_path)
    lock = json.loads(SOURCE_LOCK.read_text(encoding="utf-8"))
    expected = next(x for x in lock["expected_files"] if x["path"] == "model.int8.onnx")
    if model_id["sha256"] != expected["sha256"]:
        raise ValueError("source does not match the project model lock")
    model = onnx.load(model_path, load_external_data=False)
    nodes = {node.name: node for node in model.graph.node}
    events = json.loads(profile_path.read_text(encoding="utf-8-sig"))
    projections = json.loads(PROJECTION_CONFIG.read_text(encoding="utf-8"))
    if projections["schema_version"] != 1:
        raise ValueError("unsupported projection reference config")
    candidates = [
        (block["node"], "DynamicQuantizeMatMul", block["a_shape"], block["b_shape"], block["y_shape"])
        for block in projections["blocks"]
    ]
    if node_name not in {row[0] for row in candidates}:
        raise ValueError(f"unsupported fixed projection {node_name}")
    candidates.append(
        ("/pointwise_conv1/Conv", "Conv", [1, 128, 32, 19], [384, 128, 1, 1], [1, 384, 32, 19])
    )
    producers = {out: node for node in model.graph.node for out in node.output}
    core = nodes[node_name]
    dql = producers[core.input[0]]
    prefix = node_name.removesuffix("/MatMul_quant")
    scales = nodes[f"{prefix}/MatMul_quant_scales_mul"]
    cast = nodes[f"{prefix}/MatMul_output_0_output_quantized_cast"]
    rescale = nodes[f"{prefix}/MatMul_quant_output_scale_mul"]
    add, = [node for node in model.graph.node if rescale.output[0] in node.input]
    fixed_nodes = (dql, scales, core, cast, rescale, add)
    initializers = {t.name: t for t in model.graph.initializer}
    names = {nodes[name].input[1] for name, *_ in candidates}
    names.update((core.input[3], scales.input[1], add.input[0]))
    weights = {name: numpy_helper.to_array(initializers[name]) for name in sorted(names)}
    a, b, za, zb = core.input
    y, = core.output
    weight, b_zero, b_scale, bias = (weights[name] for name in (b, zb, scales.input[1], add.input[0]))
    if [(n.domain, n.op_type) for n in fixed_nodes] != [
        ("", op) for op in ("DynamicQuantizeLinear", "Mul", "MatMulInteger", "Cast", "Mul", "Add")
    ] or not (
        list(dql.output) == [a, scales.input[0], za] and list(cast.input) == [y]
        and list(rescale.input) == [cast.output[0], scales.output[0]] and add.input[1] == rescale.output[0]
        and helper.get_attribute_value(cast.attribute[0]) == TensorProto.FLOAT
        and b_zero.shape == () and b_zero.dtype == np.int8 and b_zero.item() == 0
        and b_scale.shape == () and b_scale.dtype == np.float32
        and np.isfinite(b_scale) and b_scale > 0
        and bias.shape == (192,) and bias.dtype == np.float32
    ):
        raise ValueError("unexpected integer core boundary or surrounding quantization")

    candidates = summarize_candidates(candidates, nodes, weights, events)
    selected = next(row for row in candidates if row["node"] == node_name)
    a_shape, y_shape = selected["profiled_input_shape"], selected["profiled_output_shape"]
    if a_shape[:-1] != y_shape[:-1] or a_shape[-1] != weight.shape[0] or y_shape[-1] != weight.shape[1]:
        raise ValueError("projection cannot be represented as independent rows with shared B")
    product_bound = 255 * 128
    acc_bound = weight.shape[0] * product_bound
    raw_bytes = {
        "A": math.prod(a_shape), "B": weight.nbytes, "A_zero_point": 1, "B_zero_point": 1,
        "Y": math.prod(y_shape) * np.dtype(np.int32).itemsize,
    }
    return {
        "schema_version": 1, "scope": "host_cpu_reference_only", "deployable": False,
        "source_model": {**model_id, "opset": next(x.version for x in model.opset_import if not x.domain)},
        "source_lock": identify(SOURCE_LOCK), "generator": identify(Path(__file__)),
        "reference_config": identify(PROJECTION_CONFIG),
        "profile": {"source": identify(profile_path), "scope": "observed optimized CPU kernel timing",
                    "node_kernel_total_us": sum(e["dur"] for e in events if e.get("cat") == "Node"
                                                and e["name"].endswith("_kernel_time")),
                    "candidates": candidates},
        "boundary": {
            "node": node_name, "source_op": "ai.onnx::MatMulInteger",
            "replacement": "asr.ref::FixedMatMulInteger", "custom_domain_version": 1,
            "inputs": [
                {"name": a, "dtype": "uint8", "shape": a_shape, "source": "runtime", "layout": "row-major [...,K]"},
                {"name": b, "dtype": "int8", "shape": list(weight.shape), "source": "initializer", "layout": "K,N"},
                {"name": za, "dtype": "uint8", "shape": [], "source": "runtime", "range": [0, 255], "axis": None},
                {"name": zb, "dtype": "int8", "shape": [], "source": "initializer", "value": 0, "axis": None},
            ],
            "outputs": [{"name": y, "dtype": "int32", "shape": y_shape, "layout": "row-major [...,N]"}],
        },
        "arithmetic": {
            "equation": "Y[...,n] = sum_k((int(A[...,k]) - int(Za)) * int(B[k,n]))",
            "weight_limits": {"storage": [-128, 127], "observed": [int(weight.min()), int(weight.max())]},
            "centered_a_range": [-255, 255], "centered_a_min_signed_bits": 9,
            "centered_b_range": [-128, 127], "centered_b_min_signed_bits": 8,
            "product_range": [-product_bound, product_bound], "product_min_signed_bits": 16,
            "accumulator_range": [-acc_bound, acc_bound],
            "accumulator_min_signed_bits": acc_bound.bit_length() + 1,
            "reference_accumulator_dtype": "int64", "rounding": "none", "saturation": "none",
        },
        "outside_integer_core": {
            "preserved_nodes": [n.name for n in fixed_nodes if n is not core],
            "activation_quantizer": {"scale": dql.output[1], "dtype": "float32", "shape": [],
                                     "source": "runtime", "axis": None},
            "weight_scale": {"name": scales.input[1], "dtype": "float32", "shape": [],
                             "source": "initializer", "value": b_scale.item(), "axis": None},
            "bias": {"name": add.input[0], "dtype": "float32", "shape": list(bias.shape),
                     "source": "initializer", "axis": -1},
            "postprocess": "cast_fp32(Y) * (activation_scale * weight_scale) + bias[N]",
        },
        "payload_estimate": {
            "scope": "raw unpadded tensor payload, no descriptors or duplicated tiles",
            "tensor_bytes": raw_bytes, "per_invocation_all_bytes": sum(raw_bytes.values()),
            "per_invocation_if_weight_and_weight_zp_retained_bytes": raw_bytes["A"] + raw_bytes["Y"] + 1,
            "work_count": "TBD P1-006", "max_staging_bytes": "TBD P1-006",
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--arm-profile", type=Path, required=True)
    parser.add_argument("--node", default="/out/MatMul_quant", help="fixed original projection node")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    contract = derive(args.model, args.arm_profile, args.node)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(contract, stream, indent=2)
        stream.write("\n")
    print(args.output)


if __name__ == "__main__":
    main()
