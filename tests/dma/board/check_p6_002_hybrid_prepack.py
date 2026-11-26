#!/usr/bin/env python3
"""Verify the legacy/cached PreparedJob pair and summarize exclusive pack phases."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from check_p6_002_hybrid_comparison import load_markers, verify as verify_comparison
from check_p6_002_hybrid_profile import num, require, unique_by, verify as verify_profile


def stream_signature(path: Path) -> list[tuple]:
    rows = (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines())
    return [(row["type"], row["chunk"], row["samples"], row["text"]) for row in rows]


def check_run(root: Path, mode: str) -> dict:
    measured = verify_profile(root)
    log = root / "hybrid" / "recognizer.log"
    pack = unique_by(load_markers(log, "ASR_PROJECTION_PACK_PHASE "), "invocation", "pack invocation")
    op = unique_by(load_markers(log, "ASR_HYBRID_OP_PROFILE "), "invocation", "ORT invocation")
    jobs = unique_by(load_markers(log, "ASR_HYBRID_HAL "), "invocation", "HAL invocation")
    require(list(pack) == list(op) == list(jobs), f"{mode} pack/ORT/HAL invocations differ")

    phases = ("lookup_ns", "init_ns", "weight_ns", "dynamic_ns")
    totals = dict.fromkeys(phases, 0)
    hits = {1: 0, 2: 0}
    misses = {1: 0, 2: 0}
    template_bytes = {}
    pack_total_ns = 0
    cold_ns = 0
    for invocation, row in pack.items():
        job = jobs[invocation]
        projection = int(job["projection"])
        chunk = int(job["chunk"])
        require(num(row, "chunk") == chunk == num(op[invocation], "chunk"),
                f"pack chunk mismatch for invocation {invocation}")
        require(row["mode"] == mode, f"unexpected pack strategy for invocation {invocation}")
        hit = num(row, "cache_hit")
        require(hit == int(mode == "cached" and chunk > 1),
                f"unexpected cache hit/miss for projection {projection}, chunk {chunk}")
        require((num(row, "weight_ns") == 0) == bool(hit),
                f"weight packing time conflicts with cache state for invocation {invocation}")
        resident = num(row, "template_bytes")
        require((resident > 0) == (mode == "cached") and
                resident == template_bytes.setdefault(projection, resident),
                f"unexpected template size for projection {projection}, chunk {chunk}")
        part_total_ns = sum(num(row, phase) for phase in phases)
        elapsed_ns = num(op[invocation], "pack_ns")
        require(part_total_ns <= elapsed_ns, f"pack phases exceed ORT wall for invocation {invocation}")
        for phase in phases:
            totals[phase] += num(row, phase)
        hits[projection] += hit
        if mode == "cached" and not hit:
            misses[projection] += 1
            cold_ns += elapsed_ns
        pack_total_ns += elapsed_ns
    require(measured["comparison"]["threads"] == 2, f"{mode} requires the fixed 2-thread replay")
    return {"comparison": measured["comparison"],
            "pack_total_ns": pack_total_ns, "pack_phases_ns": totals,
            "pack_residual_ns": pack_total_ns - sum(totals.values()),
            "cache_hits": hits, "cache_misses": misses, "template_bytes": template_bytes,
            "cold_pack_ns": cold_ns}


def check_pair(legacy: Path, cached: Path) -> dict:
    legacy_result = check_run(legacy, "legacy")
    cached_result = check_run(cached, "cached")
    reference = stream_signature(legacy / "cpu" / "results.jsonl")
    for capture in (legacy / "hybrid", cached / "cpu", cached / "hybrid"):
        require(stream_signature(capture / "results.jsonl") == reference,
                f"partial/final text or sample boundary differs for {capture}")
    return {"stream_signatures_equal": True, "legacy": legacy_result, "cached": cached_result}


def check_control(root: Path, reference: list[tuple]) -> dict:
    comparison = verify_comparison(root)
    require(comparison["threads"] == 2, "latency control requires the fixed 2-thread replay")
    for backend in ("cpu", "hybrid"):
        evidence = root / backend
        require(not load_markers(evidence / "recognizer.log", "ASR_PROJECTION_PACK_PHASE "),
                f"per-phase timing remained enabled in {evidence}")
        require(stream_signature(evidence / "results.jsonl") == reference,
                f"control text or sample boundary differs for {evidence}")
    return comparison


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("legacy", type=Path)
    parser.add_argument("cached", type=Path)
    parser.add_argument("--control-legacy", type=Path)
    parser.add_argument("--control-cached", type=Path)
    args = parser.parse_args()
    if (args.control_legacy is None) != (args.control_cached is None):
        parser.error("provide both control replay directories")
    try:
        result = check_pair(args.legacy, args.cached)
        if args.control_legacy:
            reference = stream_signature(args.legacy / "cpu" / "results.jsonl")
            result["control_legacy"] = check_control(args.control_legacy, reference)
            result["control_cached"] = check_control(args.control_cached, reference)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (AssertionError, OSError, ValueError, KeyError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
