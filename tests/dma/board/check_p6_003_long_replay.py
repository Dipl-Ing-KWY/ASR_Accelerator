#!/usr/bin/env python3
"""Verify a sustained recognizer session with continuously paced archived MIC PCM."""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

from check_p6_002_hybrid_comparison import irq_counts, load_markers, require, verify_jobs


PERIODS = 896
FRAMES_PER_PERIOD = 4096
OUTPUT_SAMPLES = (PERIODS * FRAMES_PER_PERIOD + 2) // 3
WORKS_PER_JOB = 96
# Trial guardrails allow internal arena growth during initialization and early Decode.
MAX_RSS_GROWTH_KIB = 16 * 1024
MAX_RSS_KIB = 300 * 1024


def read_memory(path: Path) -> dict:
    with path.open(newline="", encoding="utf-8") as stream:
        rows = [{key: int(value) for key, value in row.items()} for row in csv.DictReader(stream)]
    require(len(rows) >= 16 and len({row["pid"] for row in rows}) == 1,
            "missing continuous single-process RSS observations")
    require(all(a["uptime_ms"] < b["uptime_ms"] for a, b in zip(rows, rows[1:])),
            "process sample time must increase")
    require(all(0 < row["vmrss_kib"] <= row["vmhwm_kib"] and row["threads"] > 0
                for row in rows), "invalid /proc resource sample")
    midpoint = rows[len(rows) // 2]["vmrss_kib"]
    plateau_growth = max(row["vmrss_kib"] for row in rows[len(rows) // 2:]) - midpoint
    high_water = max(row["vmhwm_kib"] for row in rows)
    require(plateau_growth <= MAX_RSS_GROWTH_KIB and high_water <= MAX_RSS_KIB,
            "recognizer exceeds the trial RSS bounds")
    return {"observations": len(rows), "peak_kib": high_water,
            "second_half_growth_kib": plateau_growth, "last_kib": rows[-1]["vmrss_kib"]}


def stream(run: Path, fixed: int) -> tuple[list, list, dict]:
    log = run / "recognizer.log"
    config = load_markers(log, "ASR_ORT_CONFIG ")
    require(config == [{"intra_op_threads": "2", "fixed_backend": str(fixed)}],
            "backend or thread identity mismatch")
    require((run / "adapter.exit").read_text(encoding="ascii").strip() == "0",
            "long feeder did not complete")
    ingest = run / "ingest.log"
    source, = load_markers(ingest, "MIC_REPLAY ")
    eof, = load_markers(ingest, "MIC_EOF ")
    begin, close = int(source["start_ns"]), int(source["nominal_close_ns"])
    require(int(source["periods"]) == PERIODS and
            close - begin == PERIODS * FRAMES_PER_PERIOD * 1_000_000_000 // 48000,
            "nominal pacing or period count differs")
    periods = load_markers(ingest, "MIC_INGEST ")
    require([int(row["seq"]) for row in periods] == list(range(PERIODS)),
            "period sequence was lost or duplicated")
    watermark = 0
    for row in periods:
        require(int(row["input_frames"]) == FRAMES_PER_PERIOD, "input block size changed")
        watermark += int(row["output_frames"])
        require(watermark == int(row["total_output_frames"]), "resampling watermark disagrees")
    require(watermark + int(eof["flush_frames"]) == int(eof["total_output_frames"]) == OUTPUT_SAMPLES,
            "output sample count or tail drain differs")
    rows = [json.loads(line) for line in (run / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    require(len(rows) > 2 and rows[-1]["type"] == "final"
            and all(row["type"] == "partial" for row in rows[:-1]), "expected one terminal final")
    require([row["chunk"] for row in rows[:-1]] == list(range(1, rows[-1]["chunk"] + 1)),
            "Decode chunks are missing or duplicate")
    require(all(a["observed_ns"] < b["observed_ns"] and a["samples"] <= b["samples"]
                for a, b in zip(rows, rows[1:])), "clock or sample watermark regressed")
    require(len({(row["epoch"], row["generation"]) for row in rows}) == 1
            and rows[-1]["samples"] == OUTPUT_SAMPLES
            and all(row["last_sample_index"] == row["samples"] - 1 for row in rows),
            "one uninterrupted recognizer session must cover every sample")
    require(any(begin < row["observed_ns"] < close and row["text"] for row in rows[:-1]),
            "no nonempty partial within the sustained input window")
    require(rows[-1]["observed_ns"] >= int(eof["t_ns"]), "final preceded feeder drain")
    stats = {"samples": OUTPUT_SAMPLES, "decode_chunks": rows[-1]["chunk"],
             "nominal_input_s": (close - begin) / 1e9,
             "eof_after_nominal_end_s": (int(eof["t_ns"]) - close) / 1e9,
             "memory": read_memory(run / "process.csv")}
    return rows, periods, stats


def verify(root: Path, original: Path) -> dict:
    data = original.read_bytes()
    require(len(data) == PERIODS // 4 * FRAMES_PER_PERIOD * 4, "wrong source PCM size")
    replay_hash = hashlib.sha256(data * 4).hexdigest()
    require((root / "replay.sha256").read_text(encoding="ascii").split()[0] == replay_hash
            and (root / "replay-recheck.log").read_text(encoding="ascii").strip().endswith(": OK"),
            "board replay is not the four exact copies of the locked PCM")
    cpu_rows, cpu_periods, cpu = stream(root / "cpu", 0)
    hybrid_rows, hybrid_periods, hybrid = stream(root / "hybrid", 1)
    fields = ("type", "chunk", "text")
    require([tuple(row[key] for key in fields) for row in cpu_rows] ==
            [tuple(row[key] for key in fields) for row in hybrid_rows], "CPU and HYBRID transcripts differ")
    require([row["output_frames"] for row in cpu_periods] ==
            [row["output_frames"] for row in hybrid_periods], "PCM conversion differs by backend")
    h = root / "hybrid"
    require(not load_markers(root / "cpu/recognizer.log", "ASR_HYBRID_HAL "), "CPU replay called PL")
    jobs = verify_jobs(load_markers(h / "recognizer.log", "ASR_HYBRID_HAL "),
                       load_markers(h / "kernel.log", "ASR_HYBRID M5 "), hybrid["decode_chunks"])
    before, after = irq_counts(h / "irq-before.txt"), irq_counts(h / "irq-after.txt")
    delta = {irq: after[irq] - old for irq, old in before.items()}
    require(all(count == jobs * WORKS_PER_JOB for count in delta.values()),
            "physical PL/HP0 IRQ counts do not match each work")
    require(not load_markers(h / "kernel.log", "ASR_HYBRID M5_OFFLINE "), "executor went offline")
    return {"status": "PASS", "replay_sha256": replay_hash, "periods": PERIODS,
            "cpu": cpu, "hybrid": hybrid, "pl_jobs": jobs, "irq_delta": delta,
            "matching_transcript_events": len(cpu_rows),
            "rss_guardrails_kib": {"peak": MAX_RSS_KIB, "second_half_growth": MAX_RSS_GROWTH_KIB}}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("original_capture", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.evidence, args.original_capture), indent=2))
    except (KeyError, OSError, TypeError, ValueError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
