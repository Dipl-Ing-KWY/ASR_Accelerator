"""Check both orders of the single-clip no-trace Navigator experiment."""
import json
from pathlib import Path
import statistics
import sys

repo = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(repo / "tests" / "dma" / "board"))
from check_t5_streaming_pair import (
    compare_text_events, load_markers, require, stream, verify_irq_delta, verify_process,
    verify_ready, verify_replay_source,
)

root = Path(sys.argv[1])
reference = stream(root / "warm_cpu" / "results.jsonl")
cases = {}
modes = ("cpu", "t5", "u2", "both")
for label in ("warm_cpu", "warm_t5", *(f"{order}_{mode}"
                                     for order in ("a", "b") for mode in modes)):
    path = root / label
    require((path / "adapter.exit").read_text().strip() == "0", f"{label}: exit")
    events = stream(path / "results.jsonl")
    compare_text_events(reference, events)
    source = verify_replay_source(path)
    require(events[-1]["chunk"] == 30, f"{label}: Decode count")
    cpu = label.endswith("_cpu")
    verify_process(path, "cpu" if cpu else "t5")
    require(not load_markers(path / "recognizer.log", "ASR_HYBRID_OP_PROFILE "),
            f"{label}: projection trace unexpectedly active")
    if cpu:
        irq = {}
        require(not load_markers(path / "kernel.log", "ASR_HYBRID M5 "),
                f"{label}: unexpected PL activity")
    else:
        verify_ready(path, "t5")
        irq = verify_irq_delta(path, 1440)
    first = next(event for event in events if event["type"] == "partial" and event["text"])
    cases[label] = {
        "events": len(events),
        "samples": events[-1]["samples"],
        "start_to_final_ns": events[-1]["observed_ns"] - source["start_ns"],
        "first_ns": first["observed_ns"] - source["start_ns"],
        "tail_ns": events[-1]["observed_ns"] - source["nominal_close_ns"],
        "irq_deltas": irq,
    }
require((root / "restore.result").read_text().strip() == "DETACHED_TEST_OVERLAY_IDLE", "cleanup")
results = {
    mode: {
        "median_start_to_final_ns": statistics.median(
            cases[f"{order}_{mode}"]["start_to_final_ns"] for order in ("a", "b")
        ),
        "paired_delta_to_cpu_ns": [
            cases[f"{order}_{mode}"]["start_to_final_ns"] -
            cases[f"{order}_cpu"]["start_to_final_ns"] for order in ("a", "b")
        ],
    }
    for mode in modes
}
print(json.dumps({"runs": cases, "summary": results}, indent=2))
