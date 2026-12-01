"""Verify no-trace Navigator pairs only after checking the actual FCLK0."""
import json
from pathlib import Path
import re
import statistics
import sys

repo = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(repo / "tests" / "dma" / "board"))
import check_t5_streaming_pair as t5

root = Path(sys.argv[1])
modes = ("cpu", "t5", "u2", "both", "u6")
clock = {}
for point in ("t5-a", "u6", "t5-b", "restored"):
    expected = 50000000 if point == "restored" else 100000000
    line = (root / f"fclk-{point}.txt").read_text().strip()
    t5.require("gate=0x00000000" in line, f"{point}: FCLK0 gated")
    rate = int(re.search(r"actual_hz=(\d+)", line)[1])
    t5.require(abs(rate - expected) <= 10, f"{point}: FCLK0 differs from its fixed target")
    clock[point] = rate
t5.require((root / "restore.result").read_text().strip() == "RESTORED_T5_50MHZ_IDLE",
           "restoration")

reference = t5.stream(root / "warm_cpu" / "results.jsonl")
runs = {}
labels = ("warm_cpu", "warm_t5", *(f"{order}_{mode}"
                                  for order in ("a", "b") for mode in modes))
for label in labels:
    path = root / label
    events = t5.stream(path / "results.jsonl")
    t5.compare_text_events(reference, events)
    t5.require(events[-1]["chunk"] == 30, f"{label}: Decode count")
    source = t5.verify_replay_source(path)
    cpu = label.endswith("_cpu")
    t5.verify_process(path, "cpu" if cpu else "t5")
    t5.require(not t5.load_markers(path / "recognizer.log", "ASR_HYBRID_OP_PROFILE "),
               f"{label}: unexpected projection trace")
    if cpu:
        t5.require(not t5.load_markers(path / "kernel.log", "ASR_HYBRID M5 "),
                   f"{label}: CPU submitted accelerator work")
        irqs = {}
    else:
        t5.verify_ready(path, "t5")
        irqs = t5.verify_irq_delta(path, 1440)
    first = next(event for event in events if event["type"] == "partial" and event["text"])
    duration = source["nominal_close_ns"] - source["start_ns"]
    latency = events[-1]["observed_ns"] - source["start_ns"]
    runs[label] = {"start_to_final_ns": latency, "rtf": latency / duration,
                   "first_ns": first["observed_ns"] - source["start_ns"],
                   "tail_ns": latency - duration, "events": len(events),
                   "samples": events[-1]["samples"], "irq_deltas": irqs}
metrics = {}
for mode in modes:
    deltas = [
        runs[f"{order}_{mode}"]["start_to_final_ns"] -
        runs[f"{order}_cpu"]["start_to_final_ns"]
        for order in ("a", "b")
    ]
    metrics[mode] = {
        "median_start_to_final_ns": statistics.median(
            runs[f"{order}_{mode}"]["start_to_final_ns"] for order in ("a", "b")
        ),
        "paired_delta_to_cpu_ns": deltas,
    }
print(json.dumps({"fclk0_hz": clock, "runs": runs, "summary": metrics}, indent=2))
