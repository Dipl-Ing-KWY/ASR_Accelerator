"""Check transcript, physical completions, and timing for the paired U1 run."""
import json
from pathlib import Path
import sys

repo = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(repo / "tests" / "dma" / "board"))
from check_t5_streaming_pair import (
    compare_text_events, projection_timing, require, stream, verify_irq_delta,
    verify_jobs, verify_process, verify_ready, verify_replay_source,
)

root = Path(sys.argv[1])
reference = stream(Path(sys.argv[2]))
results = {}
for label in ("t5_on", "exact_on"):
    run = root / label
    require((run / "adapter.exit").read_text().strip() == "0", f"{label}: exit")
    events = stream(run / "results.jsonl")
    compare_text_events(reference, events)
    source = verify_replay_source(run)
    verify_process(run, "t5")
    verify_ready(run, "t5")
    require(events[-1]["chunk"] == 30, f"{label}: Decode count")
    require(verify_jobs(run, "t5", 30, events) == 1440, f"{label}: physical work count")
    phases = projection_timing(run)
    results[label] = {
        "events": len(events),
        "samples": events[-1]["samples"],
        "start_to_final_ns": events[-1]["observed_ns"] - source["start_ns"],
        "irq_deltas": verify_irq_delta(run, 1440),
        "verify_ns_per_decode": sum(
            row["m5_kernel_profile_ns_and_cycles"]["full_buffer_verify_ns"]
            for row in phases.values()
        ) / 30,
        "custom_op_ns_per_decode": sum(
            row["custom_op_profile_ns"]["total_ns"] for row in phases.values()
        ) / 30,
        "projection_timing": phases,
    }
require((root / "restore.result").read_text().strip() == "DETACHED_TEST_OVERLAY_IDLE", "cleanup")
print(json.dumps(results, indent=2))
