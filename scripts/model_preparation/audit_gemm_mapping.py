"""Inventory profiled GEMM boundaries and check the fixed 8x8 transport budget."""

import argparse
from collections import defaultdict
from functools import lru_cache
import json
import math
from pathlib import Path
import re

import onnx
from onnx import TensorProto, numpy_helper

from compile_work_schedule import PROFILE, compile_schedule, load_profile
from derive_numeric_contract import SOURCE_LOCK, identify
from fixed_projection_config import CONFIG, load_projection_config


MATRIX_OPS = {"DynamicQuantizeMatMul", "MatMulIntegerToFloat", "MatMul"}


@lru_cache(maxsize=None)
def transport(m, k, n, side):
    profile = load_profile()
    tile = profile["tile"]
    if side == 16:
        # Capacity model for the candidate. Keep the 96-work and 4 MiB
        # ceilings and model the required M7 layout and 17-bit BTT.
        tile.update(rows=16, cols=16)
        profile["transport"]["btt_bits"] = 17
        profile["capacities"].update(max_tx_packet_bytes=(1 << 17) - 1,
                                     max_rx_packet_bytes=(1 << 17) - 1,
                                     m7_slice_operand_bytes=2048, m7_output_tile_bytes=1024)
    work_count = ((m + side - 1) // side) * ((n + side - 1) // side)
    try:
        schedule = compile_schedule(m, k, n, profile=profile)
    except ValueError as exc:
        return dict(fits=False, work_count=work_count, reason=str(exc))
    works = schedule["works"]
    return dict(fits=True, work_count=len(works), tx_bytes=sum(w["input_bytes"] for w in works),
                max_tx_bytes=max(w["input_bytes"] for w in works),
                staging_bytes=schedule["staging"]["total_bytes"])


def observed_signature(args):
    return json.dumps([args["input_type_shape"], args["output_type_shape"]], sort_keys=True)


def inspect_integer(node, nodes_by_output, initializers, profile_op, signature):
    inputs, outputs = json.loads(signature)
    if node.op_type != "MatMulInteger" or len(node.input) != 4:
        return {"boundary": "different_integer_operator"}
    a, b, za, zb = node.input
    quant = nodes_by_output.get(a)
    weight, zero = initializers.get(b), initializers.get(zb)
    if (quant is None or quant.op_type != "DynamicQuantizeLinear"
            or [quant.output[i] for i in (0, 2)] != [a, za]
            or weight is None or weight.data_type != TensorProto.INT8 or len(weight.dims) != 2
            or zero is None or zero.data_type != TensorProto.INT8 or len(zero.dims) != 0
            or numpy_helper.to_array(zero).item() != 0):
        return {"boundary": "different_integer_quantization"}
    input_type = "float" if profile_op == "DynamicQuantizeMatMul" else "uint8"
    a_shape, y_shape = inputs[0].get(input_type), outputs[0].get("float")
    k, n = weight.dims
    if (not a_shape or not y_shape or a_shape[:-1] != y_shape[:-1]
            or a_shape[-1] != k or y_shape[-1] != n or min(a_shape) <= 0):
        return {"boundary": "unresolved_profile_shape"}
    m = math.prod(a_shape[:-1])
    return dict(boundary="u8_dynamic_za_s8_zb0_i32", a_shape=a_shape, y_shape=y_shape,
                m=m, k=k, n=n, mac_per_call=m * k * n,
                weight_initializer=b, weight_bytes=k * n, activation_quantizer=quant.name,
                transport_8x8=transport(m, k, n, 8), transport_16x16_model=transport(m, k, n, 16))


def family(name):
    parts = name.strip("/").split("/")
    if parts[0].startswith("feed_forward") and len(parts) > 2:
        return parts[0] + "/" + re.sub(r"_\d+$", "", parts[1])
    prefix = re.sub(r"_\d+$", "", parts[0])
    if prefix in {"out", "ctc_output", "in_proj", "out_proj", "linear_pos"}:
        return prefix
    return "other_projection"


def audit(model_path, trace_path, summary_path):
    model_id = identify(model_path)
    lock = json.loads(SOURCE_LOCK.read_text(encoding="utf-8"))
    expected = next(f["sha256"] for f in lock["expected_files"] if f["path"] == "model.int8.onnx")
    if model_id["sha256"] != expected:
        raise ValueError("model SHA-256 differs from fixed source lock")
    current = {b["node"] for b in load_projection_config()["blocks"]}
    model = onnx.load(model_path, load_external_data=False)
    producers = {o: n for n in model.graph.node for o in n.output}
    initializers = {t.name: t for t in model.graph.initializer}
    names = {n.name: n for n in model.graph.node}
    trace = json.loads(trace_path.read_text(encoding="utf-8-sig"))
    summary = json.loads(summary_path.read_text(encoding="utf-8-sig"))["ort_profile"]
    total_us = 0
    grouped = defaultdict(list)
    for event in trace:
        name = event.get("name", "")
        if event.get("cat") != "Node" or not name.endswith("_kernel_time"):
            continue
        args = event["args"]
        if args.get("provider") != "CPUExecutionProvider":
            raise ValueError("expected a CPU-only trace")
        total_us += event["dur"]
        if args["op_name"] in MATRIX_OPS:
            grouped[name.removesuffix("_kernel_time"), args["op_name"]].append(event)

    if total_us != summary["duration_us"]:
        raise ValueError("trace and summary total kernel time differ")
    checks = {(r["name"], r["op_name"]): r for r in summary["nodes"] if r["op_name"] in MATRIX_OPS}
    if checks.keys() != grouped.keys():
        raise ValueError("trace and summary node sets differ")
    inventory = []
    for name, op in sorted(grouped):
        events = grouped[name, op]
        duration = sum(event["dur"] for event in events)
        if (len(events), duration) != (checks[name, op]["calls"], checks[name, op]["duration_us"]):
            raise ValueError(f"trace and summary timings differ for {name}")
        signatures = sorted({observed_signature(event["args"]) for event in events})
        row = dict(node=name, profile_op=op, current_pl=name in current, family=family(name),
                   calls=len(events), cpu_kernel_total_us=duration, cpu_kernel_avg_us=duration / len(events),
                   source_op=names[name].op_type, profiled_signatures=[json.loads(s) for s in signatures])
        if op == "MatMul":
            row["boundary"] = "separate_fp32_matmul"
        elif len(signatures) != 1:
            row["boundary"] = "multiple_profile_shapes"
        else:
            row.update(inspect_integer(names[name], producers, initializers, op, signatures[0]))
        inventory.append(row)
    if {r["node"] for r in inventory if r["current_pl"]} != current:
        raise ValueError("current whitelist incomplete in trace")
    return dict(deployable=False, scope="observed CPU shapes and offline schedule capacity",
                capacity_16x16_model="17-bit BTT, K=64, at most 96 works, 4 MiB staging",
                sources={k: identify(p) for k, p in dict(model=model_path, trace=trace_path,
                    summary=summary_path, whitelist=CONFIG, profile=PROFILE, script=Path(__file__),
                    schedule_compiler=Path(__file__).with_name("compile_work_schedule.py")).items()},
                total_cpu_kernel_us=total_us, nodes=inventory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("model", "trace", "summary", "output"):
        parser.add_argument("--" + option, type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.model, args.trace, args.summary)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(result, output, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
