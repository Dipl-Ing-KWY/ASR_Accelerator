#!/usr/bin/env python3
"""Build a non-overlapping node ledger from one sequential ORT CPU EP trace."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path


FIXED_PROJECTIONS = {"/out/MatMul_quant", "/feed_forward3/out_proj/MatMul_quant"}
INTEGER_MATMUL = {"DynamicQuantizeMatMul", "MatMulInteger", "MatMulIntegerToFloat"}


def build_ledger(raw):
    nodes = {}
    boundaries = defaultdict(Counter)
    thread_pools = defaultdict(Counter)
    event_sources = set()
    graph_runs = 0
    for event in json.loads(raw):
        name = event["name"]
        if event["cat"] == "Session" and name == "model_run":
            key = "graph"
            graph_runs += 1
        elif event["cat"] == "Node" and name.endswith("_kernel_time"):
            args = event["args"]
            if args["provider"] != "CPUExecutionProvider":
                raise ValueError(f"{name}: expected the CPU execution provider")
            name = name.removesuffix("_kernel_time")
            key = (name, str(args["node_index"]), args["op_name"])
            node = nodes.setdefault(key, {"calls": 0, "kernel_us": 0, "shapes_and_bytes": {}})
            signature = {field: args.get(field) for field in (
                "input_type_shape", "output_type_shape", "activation_size",
                "parameter_size", "output_size"
            )}
            variant = node["shapes_and_bytes"].setdefault(
                json.dumps(signature, sort_keys=True), {"calls": 0, **signature}
            )
            variant["calls"] += 1
            node["calls"] += 1
            node["kernel_us"] += event["dur"]
            scheduling = args.get("thread_scheduling_stats") or {}
            main_thread = scheduling.get("main_thread", {})
            pool = main_thread.get("thread_pool_name")
            if pool:
                stats = thread_pools[pool]
                stats["events_with_pool_stats"] += 1
                stats["events_with_worker_activity"] += any(
                    worker.get("num_run", 0) > 0
                    for worker in scheduling.get("sub_threads", {}).values()
                )
        else:
            continue
        start, duration = event["ts"], event["dur"]
        if (event["ph"] != "X" or type(start) is not int or start < 0 or
                type(duration) is not int or duration < 0):
            raise ValueError(f"{name}: expected a complete event with integer microseconds")
        event_sources.add((event["pid"], event["tid"]))
        if duration:
            boundaries[start][key] += 1
            boundaries[start + duration][key] -= 1

    active = Counter()
    totals = Counter()
    classes = {
        "fixed_projections": {key for key in nodes if key[0] in FIXED_PROJECTIONS},
        "integer_matmul": {key for key in nodes if key[2] in INTEGER_MATMUL},
        "conv": {key for key in nodes if key[2] == "Conv"},
    }
    if {key[0] for key in classes["fixed_projections"]} != FIXED_PROJECTIONS:
        raise ValueError("fixed projection names missing from the optimized CPU graph")
    if len(event_sources) != 1 or not graph_runs or not boundaries:
        raise ValueError("expected one sequential ORT trace with model_run events")
    class_times = defaultdict(Counter)
    previous = min(boundaries)
    for timestamp, changes in sorted(boundaries.items()):
        elapsed = timestamp - previous
        if elapsed:
            node_keys = set(active) - {"graph"}
            graph = active["graph"]
            if graph > 1 or (not graph and node_keys):
                raise ValueError("expected one active original graph for every kernel interval")
            if graph:
                totals["graph_us"] += elapsed
                if node_keys:
                    totals["kernel_union_us"] += elapsed
                if sum(active[key] for key in node_keys) > 1:
                    totals["kernel_overlap_us"] += elapsed
                for label, keys in classes.items():
                    if node_keys & keys:
                        class_times[label]["union_us"] += elapsed
                        if node_keys <= keys:
                            class_times[label]["exclusive_us"] += elapsed
        for key, delta in changes.items():
            active[key] += delta
            if active[key] == 0:
                del active[key]
        previous = timestamp
    if active or not totals["graph_us"]:
        raise ValueError("unbalanced interval boundaries or missing graph time")
    totals["kernel_sum_us"] = sum(node["kernel_us"] for node in nodes.values())
    totals["graph_without_kernel_us"] = totals["graph_us"] - totals["kernel_union_us"]

    candidates = {}
    for label, keys in classes.items():
        timings = class_times[label]
        candidates[label] = {
            "nodes": len(keys),
            "calls": sum(nodes[key]["calls"] for key in keys),
            "exclusive_us": timings["exclusive_us"],
            "union_us": timings["union_us"],
            "exclusive_graph_fraction": timings["exclusive_us"] / totals["graph_us"],
            "union_graph_fraction": timings["union_us"] / totals["graph_us"],
        }
    return {
        "trace_sha256": sha256(raw).hexdigest(),
        "graph_runs": graph_runs,
        "timing_us": dict(totals, kernel_overlap_us=totals["kernel_overlap_us"]),
        "attribution": "Same-clock model_run intervals. Exclusive time excludes overlap with other nodes. "
                       "Fractions describe historical graph wall. End-to-end critical-path fraction is TBD.",
        "bytes": "ORT event byte metadata for each observed input/output signature, not memory traffic.",
        "thread_pool": thread_pools,
        "candidate_groups": candidates,
        "nodes": [
            {"name": name, "node_index": index, "op": op, "calls": node["calls"],
             "kernel_us": node["kernel_us"], "shapes_and_bytes": list(node["shapes_and_bytes"].values())}
            for (name, index, op), node in sorted(
                nodes.items(), key=lambda item: (-item[1]["kernel_us"], item[0])
            )
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    ledger = build_ledger(args.trace.read_bytes())
    with args.out.open("x", encoding="utf-8", newline="\n") as output:
        output.write(json.dumps(ledger, ensure_ascii=False, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
