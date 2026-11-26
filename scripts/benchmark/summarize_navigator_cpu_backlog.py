#!/usr/bin/env python3
"""Summarize measured CPU_ONLY audio and model work without adding overlapping durations."""
import argparse
import json
from pathlib import Path
from statistics import median


def fields(line):
    return dict(item.split("=", 1) for item in line.split()[1:])


def seconds(ns):
    return round(ns / 1e9, 6)


def overlap(records, start_key, end_key, boundary=0):
    return sum(max(0, int(row[end_key]) - max(boundary, int(row[start_key]))) for row in records)


def summarize(root, replay=False):
    trace = (root / "ingest.log").read_text(encoding="utf-8").splitlines()
    recognizer_log = root / "recognizer.log"
    recognizer_trace = (recognizer_log.read_text(encoding="utf-8").splitlines()
                        if recognizer_log.is_file() else trace)
    events = [json.loads(line) for line in (root / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    if replay:
        source, = [fields(line) for line in trace if line.startswith("MIC_REPLAY ")]
        start = int(source["start_ns"])
        close = int(source["nominal_close_ns"])
        periods = int(source["periods"])
        dma_stop = None
    else:
        kernel = (root / "kernel.log").read_text(encoding="utf-8").splitlines()
        start_row, = [fields(line.split(" ", 1)[1]) for line in kernel if line.startswith("ASR_MIC START ")]
        start = int(start_row["t_ns"])
        periods = int(start_row["periods"])
        close, = [int(fields(line.split(" ", 1)[1])["t_ns"])
                  for line in kernel if line.startswith("ASR_MIC SOURCE_CLOSED ")]
        dma_stop, = [int(fields(line.split(" ", 1)[1])["t_ns"])
                     for line in kernel if line.startswith("ASR_MIC STOP ")]
    ingest = [fields(line) for line in trace if line.startswith("MIC_INGEST ")]
    frontend = [fields(line) for line in trace if line.startswith("MIC_PROFILE ")]
    eof, = [fields(line) for line in trace if line.startswith("MIC_EOF ")]
    stages = {}
    for line in recognizer_trace:
        if line.startswith("ASR_PROFILE "):
            row = fields(line)
            stages.setdefault(row["stage"], []).append(row)
    final, = [event for event in events if event["type"] == "final"]
    first = next(event for event in events if event["type"] == "partial" and event["text"])
    assert [int(row["seq"]) for row in frontend] == [int(row["seq"]) for row in ingest]
    assert len(frontend) == periods and start < close
    assert dma_stop is None or close < dma_stop
    assert int(eof["total_output_frames"]) == final["samples"]
    fed_at_stop = max((int(row["total_output_frames"]) for row in ingest if int(row["t_ns"]) <= close), default=0)
    decoded_at_stop = max((event["samples"] for event in events if event["observed_ns"] <= close), default=0)
    report = {
        "timing_basis": "paced_replay" if replay else "physical_capture",
        "capture_s": seconds(close - start),
        "first_nonempty_s": seconds(first["observed_ns"] - start),
        "nonempty_partials_during_capture": sum(
            event["type"] == "partial" and bool(event["text"]) and start <= event["observed_ns"] < close
            for event in events
        ),
        "final_after_capture_s": seconds(final["observed_ns"] - close),
        "safe_dma_stop_after_capture_s": None if dma_stop is None else seconds(dma_stop - close),
        "pipe_eof_after_capture_s": seconds(int(eof["t_ns"]) - close),
        "samples": final["samples"],
        "samples_written_after_capture": final["samples"] - fed_at_stop,
        "samples_not_yet_in_result_at_capture_stop": final["samples"] - decoded_at_stop,
        "recognizer_main_thread_stages": {},
        "producer_stages": {},
        "final_text": final["text"],
    }
    for name, rows in stages.items():
        report["recognizer_main_thread_stages"][name] = {
            "calls": len(rows),
            "wall_s": seconds(overlap(rows, "start_ns", "end_ns")),
            "wall_after_capture_s": seconds(overlap(rows, "start_ns", "end_ns", close)),
            "calling_thread_cpu_s": seconds(sum(int(row["cpu_ns"]) for row in rows)),
            "median_wall_s": seconds(median(int(row["end_ns"]) - int(row["start_ns"]) for row in rows)),
        }
    for name, begin, end in (
        ("read_capture", "read_start_ns", "frontend_start_ns"),
        ("normalize_record_and_resample", "frontend_start_ns", "pipe_start_ns"),
        ("write_pipe", "pipe_start_ns", "pipe_done_ns"),
    ):
        report["producer_stages"][name] = {
            "wall_s": seconds(overlap(frontend, begin, end)),
            "wall_after_capture_s": seconds(overlap(frontend, begin, end, close)),
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--replay", action="store_true", help="Use the paced input's nominal stop time")
    arguments = parser.parse_args()
    print(json.dumps(summarize(arguments.evidence, replay=arguments.replay), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
