"""Independently audit the Navigator CPU_CUSTOM streamed replay and its timings."""
from hashlib import sha256
import json
from pathlib import Path
import statistics
import sys

repo = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(repo / "tests" / "dma" / "board"))
import check_t5_streaming_pair as t5

root = Path(sys.argv[1])
reference = t5.stream(root / "a_cpu" / "results.jsonl")
cases = {}
for label in ("raw_oracle", "a_cpu", "a_custom", "b_custom", "b_cpu"):
    run = root / label
    events = t5.stream(run / "results.jsonl")
    t5.compare_text_events(reference, events)
    source = t5.verify_replay_source(run)
    custom = not label.endswith("_cpu")
    t5.verify_process(run, "t5" if custom else "cpu")
    t5.require(events[-1]["chunk"] == 30, f"{label}: Decode count")
    for path in (run / "irq-before.txt", run / "irq-after.txt"):
        text = path.read_text()
        t5.require(all(name not in text for name in ("asr-m6-joint", "40400000.dma")),
                   f"{label}: projection DMA or M6 IRQ attached")
    timing = None
    if custom:
        config, = t5.load_markers(run / "recognizer.log", "ASR_CPU_CUSTOM_CONFIG ")
        t5.require(config.get("outer_intra_op_threads") == "2" and
                   config.get("inner_intra_op_threads") == "2" and
                   config.get("inner_inter_op_threads") == "1" and
                   config.get("inner_spinning") == "disabled",
                   f"{label}: thread policy")
        oracle_case = label == "raw_oracle"
        t5.require(config.get("verify_first") == str(int(oracle_case)),
                   f"{label}: first-call oracle setting")
        counts, = t5.load_markers(run / "recognizer.log", "ASR_CPU_CUSTOM_COUNTS ")
        t5.require(counts["out"] == counts["ffn3"] == "30", f"{label}: op counts")
        timing = {name: int(counts[f"{name}_ns"]) / 30 for name in ("out", "ffn3")}
        oracle = [
            line for line in (run / "recognizer.log").read_text(encoding="utf-8").splitlines()
            if line.startswith("ASR_CPU_CUSTOM_ORACLE ")
        ]
        if oracle_case:
            expected = {f"ASR_CPU_CUSTOM_ORACLE projection={name} checked=6144 outputs"
                        " status=PASS int64_dot=1" for name in ("out", "ffn3")}
            t5.require(set(oracle) == expected and len(oracle) == 2, "independent raw oracle")
        else:
            t5.require(not oracle, f"{label}: oracle in timed run")
    start = source["start_ns"]
    first = next(event for event in events if event["type"] == "partial" and event["text"])
    cases[label] = {"events": len(events), "samples": events[-1]["samples"],
                    "first_ns": first["observed_ns"] - start,
                    "complete_ns": events[-1]["observed_ns"] - start,
                    "nested_ort_ns_per_call": timing}
optimized = {
    name: sha256((root / f"{name}.arm-optimized.onnx").read_bytes()).hexdigest()
    for name in ("out", "ffn3")
}
paired = [
    cases[f"{order}_custom"]["complete_ns"] - cases[f"{order}_cpu"]["complete_ns"]
    for order in ("a", "b")
]
print(json.dumps({"runs": cases, "optimized_graphs_sha256": optimized,
                  "paired_custom_delta_ns": paired, "median_custom_delta_ns":
                  statistics.median(paired)}, indent=2))
