"""Audit current-board evidence against the frozen T5 numerical and stream predicates."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import statistics
import sys
import tempfile

repo = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(repo / "tests" / "dma" / "board"))
from check_t5_navigator_board_pair import load_reference, verify_run
from check_t5_streaming_pair import (
    compare_text_events, load_markers, projection_timing, require, stream,
    verify_irq_delta, verify_jobs, verify_process, verify_ready, verify_replay_source,
)
from summarize_navigator_cpu_backlog import summarize

EXPECTED_IMAGE = {
    "t5": "64e28eedb0e558ae66a6d48c5a9778e83fdabec1742011e46df351415519988e",
    "u6": "74126319fba7258f8141349eb5c42ac1769b2ad73eb9e81d0be4f42fde83de08",
}
NUM_PREFIX = r"^((?:ASR_P6_002_FULL_REPLAY(?:_TRACE)?) )([^ ]+)( )"
STREAMS = ("cpu_off", "cpu_on", "t5_off", "t5_on", "u6_off", "u6_on", "u1_on", "u2_on")


def check_numeric(folder, profile, point, expected):
    tag = f"u6live_{profile}_{point}"
    conventional = f"T5_panel_{point}"
    with tempfile.TemporaryDirectory() as work:
        scratch = Path(work)
        for name in ("full.log", "terminal.log"):
            source = (folder / name).read_text(encoding="utf-8")
            def adapt(match):
                require(match[2] == tag, f"{folder.name}: mixed diagnostic run ID")
                return match[1] + conventional + match[3]
            normalized = re.sub(NUM_PREFIX, adapt, source, flags=re.MULTILINE)
            (scratch / name).write_text(normalized, encoding="utf-8")
        result = verify_run(scratch, f"panel-{point}", expected, actual_package_mode=True)
    result["run_id"] = tag
    return result


def parse_stream(root, run_name, reference):
    run = root / run_name
    require((run / "adapter.exit").read_text().strip() == "0", f"{run_name}: stream returned failure")
    events = stream(run / "results.jsonl")
    compare_text_events(reference, events)
    source = verify_replay_source(run)
    profile_on = run_name.endswith("_on")
    cpu = run_name.startswith("cpu_")
    jobs = int(events[-1]["chunk"])
    verify_process(run, "cpu" if cpu else "t5")
    if cpu:
        require(not load_markers(run / "kernel.log", "ASR_HYBRID M5 "), "CPU submitted PL work")
        irqs = {}
        phases = None
    else:
        verify_ready(run, "t5")
        irqs = verify_irq_delta(run, jobs * 48)
        phases = None
        if profile_on:
            require(verify_jobs(run, "t5", jobs, events) == jobs*48, "wrong T5 job count")
            phases = projection_timing(run)
    first = next(event for event in events if event["type"] == "partial" and event["text"])
    if profile_on:
        timing = summarize(run, replay=True)
    else:
        close = source["nominal_close_ns"]
        last_before_close = max(
            (event["samples"] for event in events if event["observed_ns"] <= close),
            default=0,
        )
        timing = {
            "capture_s": (close - source["start_ns"]) / 1e9,
            "samples_not_yet_in_result_at_capture_stop": events[-1]["samples"] - last_before_close,
        }
    return {
        "decode_calls": jobs, "events": len(events),
        "first_ns": first["observed_ns"] - source["start_ns"],
        "start_to_final_ns": events[-1]["observed_ns"] - source["start_ns"],
        "tail_ns": events[-1]["observed_ns"] - source["nominal_close_ns"],
        "irq_deltas": irqs, "threads": 2,
        "instrumentation": "on" if profile_on else "off",
        "projection_timing": phases, "stream_timing": timing,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board_output", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--kit-sha", required=True, type=Path)
    parser.add_argument("--extra-sha", required=True, type=Path)
    args = parser.parse_args()
    folder = args.board_output
    require((folder / "bundle.sha256").read_bytes() == args.kit_sha.read_bytes(),
            "board kit manifest differs from host")
    require((folder / "extra.sha256").read_bytes() == args.extra_sha.read_bytes(),
            "board U0 extra kit manifest differs from host")
    cpu_boundaries = {}
    for point in ("p1", "p2"):
        samples = [int(x) for x in (folder / f"{point}.cpu-boundary.ns").read_text().splitlines()]
        require(len(samples) == 100 and min(samples) > 0, f"{point}: invalid ARM CPU sample set")
        cpu_boundaries[point] = {
            "p50_ns": statistics.median(samples), "p95_ns": sorted(samples)[94],
            "optimized_onnx_sha256": hashlib.sha256(
                (folder / f"{point}.arm-optimized.onnx").read_bytes()).hexdigest(),
        }
    reference = stream(folder / "cpu_off" / "results.jsonl")
    numbers, streams, errors = {}, {}, {}
    for profile, image in EXPECTED_IMAGE.items():
        try:
            require((folder / f"{profile}.image.sha256").read_text().split()[0] == image,
                    f"{profile}: board FPGA image file SHA mismatch")
            numbers[profile] = {
                point: check_numeric(folder / f"{profile}.{point}", profile, point,
                                     load_reference(args.bundle, point))
                for point in ("out", "ffn3")
            }
        except (ValueError, OSError, AssertionError, IndexError) as error:
            errors[profile] = str(error)
    for name in STREAMS:
        try:
            streams[name] = parse_stream(folder, name, reference)
        except (ValueError, OSError, AssertionError, IndexError, KeyError) as error:
            errors[name] = str(error)
    result = {
        "status": "PASS" if not errors else "PARTIAL",
        "images": EXPECTED_IMAGE, "full_replay": numbers, "stream": streams,
        "arm_cpu_boundary": cpu_boundaries,
        "errors": errors, "bound_reference_asset_sha": hashlib.sha256(
            (args.bundle / "manifest.json").read_bytes()).hexdigest(),
        "cleanup": (folder / "restore.result").read_text().strip(),
    }
    print(json.dumps(result, indent=2, sort_keys=True))
    return bool(errors) or result["cleanup"] != "DETACHED_TEST_OVERLAY_IDLE"


if __name__ == "__main__":
    sys.exit(main())
