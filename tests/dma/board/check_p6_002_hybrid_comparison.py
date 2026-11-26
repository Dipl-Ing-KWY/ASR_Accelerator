#!/usr/bin/env python3
"""Check paired Navigator stream results and prove that each HYBRID decode used PL."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/benchmark"))
from summarize_navigator_cpu_backlog import summarize

WORKS = 96
SAMPLES = 305835


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(line, prefix):
    return dict(token.split("=", 1) for token in line[len(prefix):].split())


def load_markers(path, prefix):
    return [fields(line, prefix) for line in path.read_text(encoding="utf-8").splitlines()
            if line.startswith(prefix)]


def keyed(rows):
    jobs = {}
    for row in rows:
        job = int(row["job_id"])
        require(job > 0 and job not in jobs, f"invalid or repeated job ID {job}")
        jobs[job] = row
    return jobs


def stream(path):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    require(rows and rows[-1]["type"] == "final", "stream did not end with final")
    require(all(row["type"] == "partial" for row in rows[:-1]), "unexpected stream event")
    require(any(row["text"] for row in rows[:-1]), "stream produced no nonempty partial")
    require(all(a["observed_ns"] < b["observed_ns"] and a["samples"] <= b["samples"]
                for a, b in zip(rows, rows[1:])), "stream order or sample index regressed")
    require(len({(row["epoch"], row["generation"]) for row in rows}) == 1,
            "epoch or stream generation changed")
    final = rows[-1]
    require(final["text"] and final["samples"] == SAMPLES, "final did not cover locked PCM")
    return rows


def verify_jobs(user_rows, kernel_rows, decode_calls):
    user = keyed(user_rows)
    kernel = keyed(kernel_rows)
    require(list(user) == list(kernel), "HAL and M5 job identities or ordering differ")
    require(list(user) == sorted(user), "M5 job identities regressed")
    require(len(user) == decode_calls * 2 and decode_calls > 0, "expected two PL calls for each Decode")
    calls = {}
    invocations = set()
    for job, call in user.items():
        kern = kernel[job]
        projection = int(call["projection"])
        chunk = int(call["chunk"])
        invocation = int(call["invocation"])
        require(projection in (1, 2) and projection == int(kern["projection"]),
                f"projection mismatch for job {job}")
        require(int(call["works"]) == WORKS and
                all(int(kern[key]) == WORKS for key in ("works", "tx", "rx", "m6", "irq_done")) and
                int(kern["irq_error"]) == 0,
                f"incomplete PL execution for job {job}")
        require(invocation > 0 and invocation not in invocations, "invalid or repeated ORT invocation")
        invocations.add(invocation)
        calls.setdefault(chunk, []).append(projection)
    require(list(calls) == list(range(1, decode_calls + 1)), "missing or out-of-order decode chunk")
    require(all(sorted(pair) == [1, 2] for pair in calls.values()), "wrong projection pair in a decode")
    return len(user)


def irq_counts(path):
    totals = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.search(r"^\s*\d+:\s+([0-9 ]+?)\s+GIC-0\s+(61|62|63)\s+", line)
        if match:
            irq = int(match[2])
            require(irq not in totals, f"duplicate GIC interrupt {irq}")
            totals[irq] = sum(int(value) for value in match[1].split())
    require(totals.keys() == {61, 62, 63}, "missing accelerator IRQ mapping")
    return totals


def verify(root):
    cpu = root / "cpu"
    hybrid = root / "hybrid"
    threads = (root / "thread-config.txt").read_text(encoding="utf-8").strip()
    require(threads in ("threads=1", "threads=2"), "missing pinned thread configuration")
    require((hybrid / "adapter.exit").read_text(encoding="utf-8").strip() == "0", "HYBRID process failed")
    expected_checks = {
        "/run/media/mmcblk0p1/p1-003-smoke/model.int8.onnx",
        "/run/media/mmcblk0p1/p1-003-smoke/tokens.txt",
        "/run/media/mmcblk0p1/p1-003-smoke/runtime/libonnxruntime.so",
        "/tmp/asr_fixed_hal03/model.offline.onnx",
        "/tmp/asr_cpu_trace01/microphone.pcm32le",
        "/lib/firmware/asr/asr-navigator-joint-probe.bin",
    }
    require(expected_checks == set(re.findall(r"^(.+): OK$", (root / "input-checks.log").read_text(),
                                             flags=re.MULTILINE)), "missing board input identity checks")
    cpu_rows = stream(cpu / "results.jsonl")
    hybrid_rows = stream(hybrid / "results.jsonl")
    for path, fixed in ((cpu, "0"), (hybrid, "1")):
        require(load_markers(path / "recognizer.log", "ASR_ORT_CONFIG ") == [
            {"intra_op_threads": threads[-1], "fixed_backend": fixed}
        ], "actual ORT thread or backend configuration differs from the requested mode")
    require(cpu_rows[-1]["chunk"] == hybrid_rows[-1]["chunk"], "backend changed Decode count")
    require(cpu_rows[-1]["text"] == hybrid_rows[-1]["text"], "final transcript mismatch")
    require(not load_markers(cpu / "recognizer.log", "ASR_HYBRID_HAL "), "CPU_ONLY unexpectedly called PL")
    ready = load_markers(hybrid / "kernel.log", "ASR_HYBRID M5_READY ")
    require(len(ready) == 1 and all(ready[0].get(key) == value for key, value in {
        "ip": "4d365359", "abi": "80000001", "build": "f6000004", "config": "f6000304",
        "tx_bytes_out": "3736320", "tx_bytes_ffn3": "983808", "rx_bytes": "24576", "works": "96",
    }.items()), "loaded PL does not match the fixed projection contract")
    require(not load_markers(hybrid / "kernel.log", "ASR_HYBRID M5_OFFLINE "),
            "executor entered quarantine during benchmark")
    kernel = load_markers(hybrid / "kernel.log", "ASR_HYBRID M5 ")
    user = load_markers(hybrid / "recognizer.log", "ASR_HYBRID_HAL ")
    calls = verify_jobs(user, kernel, hybrid_rows[-1]["chunk"])
    timing = keyed(load_markers(hybrid / "recognizer.log", "ASR_HYBRID_HAL_TIMING "))
    require(list(timing) == [int(item["job_id"]) for item in user], "missing PL call timing record")
    elapsed_ns = 0
    first_nonempty = next(row for row in hybrid_rows if row["text"])
    for item in user:
        tick = timing[int(item["job_id"])]
        elapsed = int(tick["complete_ns"]) - int(tick["submit_ns"])
        require(elapsed > 0 and elapsed == int(tick["elapsed_ns"]), "invalid PL call duration")
        if int(item["chunk"]) <= first_nonempty["chunk"]:
            require(int(tick["complete_ns"]) < first_nonempty["observed_ns"],
                    "first partial preceded its PL completion")
        elapsed_ns += elapsed
    before = irq_counts(hybrid / "irq-before.txt")
    after = irq_counts(hybrid / "irq-after.txt")
    irq_delta = {irq: after[irq] - old for irq, old in before.items()}
    require(all(delta >= calls * WORKS for delta in irq_delta.values()),
            "physical interrupt counts do not cover reported work")
    metrics = {mode: summarize(path, replay=True) for mode, path in (("CPU_ONLY", cpu), ("HYBRID", hybrid))}
    for mode, item in metrics.items():
        require(0 < item["first_nonempty_s"] < item["capture_s"],
                f"{mode} did not emit a nonempty partial during the paced input window")
    prefixes = [{row["chunk"]: row["text"] for row in records if row["type"] == "partial"}
                for records in (cpu_rows, hybrid_rows)]
    common = set(prefixes[0]) & set(prefixes[1])
    return {"threads": int(threads[-1]), "pl_calls": calls, "pl_works": calls * WORKS,
            "hal_submit_to_assembled_output_s": elapsed_ns / 1e9,
            "gic_irq_delta": irq_delta, "final_transcripts_equal": True,
            "shared_partial_chunks": len(common),
            "matching_shared_partial_chunks": sum(prefixes[0][i] == prefixes[1][i] for i in common),
            "metrics": metrics}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board_evidence", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.board_evidence), indent=2, ensure_ascii=False))
    except (AssertionError, OSError, ValueError, KeyError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
