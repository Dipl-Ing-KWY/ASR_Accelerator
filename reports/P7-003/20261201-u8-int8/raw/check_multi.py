"""Check independent replay identity, stream equivalence, IRQs, and paired latency."""
import json
from pathlib import Path
import statistics
import sys

repo = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(repo / "tests" / "dma" / "board"))
import check_t5_streaming_pair as t5

root = Path(sys.argv[1])
fixtures = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
modes = ("cpu", "t5", "u2", "both")
metrics = {}
for clip, identity in fixtures.items():
    t5.SAMPLES = identity["output_samples"]
    prefix = f"clip{clip}_"
    reference = t5.stream(root / f"{prefix}a_cpu" / "results.jsonl")
    count = int(reference[-1]["chunk"])
    cases = {}
    t5.require(count > 0, f"{clip}: empty decode")
    for order in ("a", "b"):
        for mode in modes:
            label = f"{prefix}{order}_{mode}"
            run = root / label
            events = t5.stream(run / "results.jsonl")
            t5.compare_text_events(reference, events)
            t5.verify_process(run, "cpu" if mode == "cpu" else "t5")
            t5.require(not t5.load_markers(run / "recognizer.log", "ASR_HYBRID_OP_PROFILE "),
                       f"{label}: projection trace unexpectedly active")
            source, = t5.load_markers(run / "ingest.log", "MIC_REPLAY ")
            start = int(source["start_ns"])
            close = int(source["nominal_close_ns"])
            t5.require(int(source["periods"]) == identity["periods"], f"{label}: periods")
            expected_duration_ns = identity["input_frames"] * 10**9 // 48000
            t5.require(close - start == expected_duration_ns, f"{label}: duration")
            eof, = t5.load_markers(run / "ingest.log", "MIC_EOF ")
            t5.require(int(eof["total_output_frames"]) == t5.SAMPLES, f"{label}: EOF")
            if mode != "cpu":
                t5.verify_ready(run, "t5")
                irq = t5.verify_irq_delta(run, count * 48)
            else:
                irq = {}
                t5.require(not t5.load_markers(run / "kernel.log", "ASR_HYBRID M5 "),
                           f"{label}: unexpected PL activity")
            first = next(event for event in events if event["type"] == "partial" and event["text"])
            cases[f"{order}_{mode}"] = {
                "complete_ns": events[-1]["observed_ns"] - start,
                "rtf": (events[-1]["observed_ns"] - start) / expected_duration_ns,
                "first_ns": first["observed_ns"] - start,
                "tail_ns": events[-1]["observed_ns"] - close,
                "irq_deltas": irq,
            }
    summary = {
        mode: {
            "median_complete_ns": statistics.median(
                cases[f"{order}_{mode}"]["complete_ns"] for order in ("a", "b")
            ),
            "paired_delta_to_cpu_ns": [
                cases[f"{order}_{mode}"]["complete_ns"] - cases[f"{order}_cpu"]["complete_ns"]
                for order in ("a", "b")
            ],
        }
        for mode in modes
    }
    metrics[clip] = {"samples": t5.SAMPLES, "decodes": count, "events": len(reference),
                     "runs": cases, "summary": summary}
t5.require((root / "restore.result").read_text().strip() == "DETACHED_TEST_OVERLAY_IDLE", "cleanup")
print(json.dumps(metrics, indent=2))
