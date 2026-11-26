#!/usr/bin/env python3
"""Independent checker for P6-002 live MIC -> HYBRID and exact PCM replay.

Each capture directory contains the P6-001 capture/ingest/recognizer evidence,
plus the byte-exact PCM32LE archive and the HYBRID backend/job evidence. The
live directory also contains a CPU_ONLY replay of that same archived PCM.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from check_p6_001_mic_live import (EvidenceError, check_ingest, check_kernel,
                                    check_stdout)
from check_p6_002_hybrid_comparison import load_markers, verify_jobs

SHORT_PERIODS = 2
LIVE_PERIODS = 224
PERIOD_SAMPLES = 4096
WORKS_PER_PROJECTION = 96
ARRAY_IDENTITY = {
    8: {"build": "f6000004", "config": "f6000304",
        "works": str(WORKS_PER_PROJECTION), "array_side": None, "tile_bytes": None},
    16: {"fixture": "f6001000", "build": "f6000010", "config": "f6000310",
         "works": "24", "array_side": "16", "tile_bytes": "1024"},
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(value, dict), f"{path.name} must contain a JSON object")
    return value


def verify_archive(run: Path, expected_samples: int) -> str:
    pcm = run / "capture.pcm32le"
    digest_path = run / "capture.sha256"
    data = pcm.read_bytes()
    require(len(data) == expected_samples * 4,
            f"{run.name} PCM archive length does not match captured samples")
    actual = hashlib.sha256(data).hexdigest()
    claimed = digest_path.read_text(encoding="ascii").strip().lower()
    require(re.fullmatch(r"[0-9a-f]{64}", claimed) is not None,
            f"{run.name} capture.sha256 must contain one SHA-256 hex digest")
    require(claimed == actual, f"{run.name} PCM archive SHA-256 mismatch")
    return actual


def verify_runner(path: Path, requested: str, ort_backend: int,
                  source_hash: str | None = None,
                  array_side: int = 8) -> dict:
    meta = read_json(path)
    require(meta.get("requested_backend") == requested,
            f"{path.parent.name} requested_backend identity mismatch")
    require(type(meta.get("actual_ort_backend")) is int and
            meta["actual_ort_backend"] == ort_backend,
            f"{path.parent.name} actual ORT backend identity mismatch")
    if source_hash is not None:
        require(meta.get("source_capture_sha256") == source_hash,
                "CPU replay does not identify the archived capture SHA-256")
    if (requested == "HYBRID" and array_side != 8) or "array_side" in meta:
        require(meta.get("array_side", 8) == array_side,
                f"{path.parent.name} array_side identity mismatch")
    return meta


def verify_array_identity(run: Path, array_side: int) -> dict:
    require(array_side in ARRAY_IDENTITY, "array_side must be 8 or 16")
    rows = load_markers(run / "kernel.log", "ASR_HYBRID M5_READY ")
    expected = ARRAY_IDENTITY[array_side]
    require(len(rows) == 1, "kernel log must contain exactly one M5_READY identity")
    row = rows[0]
    common = {"ip": "4d365359", "abi": "80000001", "build": expected["build"],
              "config": expected["config"],
              "works": expected["works"], "rx_bytes": "24576"}
    if array_side == 16:
        common.update(fixture=expected["fixture"], array_side="16", tile_bytes="1024",
                      tx_bytes_out="1867968", tx_bytes_ffn3="491712")
    else:
        common.update(tx_bytes_out="3736320", tx_bytes_ffn3="983808")
    require(all(row.get(key) == value for key, value in common.items()),
            f"loaded PL identity or {array_side}x{array_side} work geometry differs")
    return row


def stream_rows(path: Path) -> list[dict]:
    events = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise EvidenceError(f"{path.name}:{line_no} invalid JSON: {exc}") from exc
        require(isinstance(row, dict), f"{path.name}:{line_no} must be a JSON object")
        events.append(row)
    return events


def verify_stream_identity(recognizer_log: Path, backend: int) -> None:
    rows = load_markers(recognizer_log, "ASR_ORT_CONFIG ")
    require(len(rows) == 1 and rows[0].get("fixed_backend") == str(backend)
            and rows[0].get("intra_op_threads") == "2",
            f"{recognizer_log.parent.name} actual ORT backend or thread count differs")


def verify_16x16_work_windows(kernel_log: Path, m5_rows: list[dict],
                              profiles: dict[int, dict], capture: dict) -> dict:
    vectors = load_markers(kernel_log, "ASR_HYBRID PROFILE_VECTOR ")
    by_job: dict[int, dict[str, tuple[int, list[int]]]] = {}
    expected_metrics = {"m6_start_monotonic_ns", "pl_irq_delta_ns_from_start",
                        "tx_callback_delta_ns_from_start",
                        "rx_callback_delta_ns_from_start", "m6_elapsed_cycles_raw"}
    for row in vectors:
        job = int(row["job_id"])
        metric = row["metric"]
        first = int(row["first"])
        values = [int(value) for value in row["values"].split(",") if value]
        require(job in profiles and metric in expected_metrics and first == 0 and
                len(values) == 24 and metric not in by_job.setdefault(job, {}),
                "16x16 work profile vector is missing, duplicated or malformed")
        by_job[job][metric] = (first, values)
    require(by_job.keys() == profiles.keys() and
            all(set(metrics) == expected_metrics for metrics in by_job.values()),
            "16x16 M5 profiles lack start and IRQ-end vectors for every work")

    callback_times = sorted(capture["kernel"]["periods"].values())
    require(len(callback_times) >= 2,
            "16x16 overlap check requires at least two physical HP1 callbacks")
    first_callback, last_callback = callback_times[0], callback_times[-1]
    work_windows_during_capture = 0
    exact_period_overlaps = 0
    windows_with_period_overlap = 0
    m6_elapsed_ns = 0
    for job in m5_rows:
        job_id = int(job["job_id"])
        job_start, job_end = int(profiles[job_id]["start_ns"]), int(profiles[job_id]["end_ns"])
        starts = by_job[job_id]["m6_start_monotonic_ns"][1]
        irq_deltas = by_job[job_id]["pl_irq_delta_ns_from_start"][1]
        tx_deltas = by_job[job_id]["tx_callback_delta_ns_from_start"][1]
        rx_deltas = by_job[job_id]["rx_callback_delta_ns_from_start"][1]
        elapsed_cycles = by_job[job_id]["m6_elapsed_cycles_raw"][1]
        tx_times = [start + delta for start, delta in zip(starts, tx_deltas)]
        rx_times = [start + delta for start, delta in zip(starts, rx_deltas)]
        irq_times = [start + delta for start, delta in zip(starts, irq_deltas)]
        require(all(value > 0 for value in starts) and
                all(value > 0 for value in irq_deltas) and
                all(value > 0 for value in tx_deltas) and
                all(value > 0 for value in rx_deltas) and
                all(value > 0 for value in elapsed_cycles) and
                all(a < b for a, b in zip(starts, starts[1:])) and
                all(a < b for times in (tx_times, rx_times, irq_times)
                    for a, b in zip(times, times[1:])),
                f"16x16 work timestamps are not positive and strictly ordered for job {job_id}")
        m6_elapsed_ns += sum(elapsed_cycles) * 10  # M6 clock is 100 MHz.
        for start, tx_time, rx_time, irq_end in zip(starts, tx_times, rx_times, irq_times):
            require(job_start <= start < tx_time <= job_end and
                    job_start <= start < rx_time <= job_end,
                    f"16x16 TX/RX callback timestamp falls outside M5 job {job_id}")
            require(job_start <= start < irq_end <= job_end,
                    f"16x16 M6/IRQ interval falls outside M5 job {job_id}")
            if start <= last_callback and irq_end >= first_callback:
                work_windows_during_capture += 1
            overlaps = [period for period in callback_times if start <= period <= irq_end]
            if overlaps:
                windows_with_period_overlap += 1
                exact_period_overlaps += len(overlaps)
    require(work_windows_during_capture > 0,
            "no 16x16 M6/IRQ work window overlaps the continuous HP1 callback span")
    return {"work_windows_during_hp1_callback_span": work_windows_during_capture,
            "work_windows_with_exact_hp1_callback_overlap": windows_with_period_overlap,
            "exact_hp1_callback_overlaps": exact_period_overlaps,
            "m6_output_handshake_elapsed_ns_at_100mhz": m6_elapsed_ns}


def signature(rows: list[dict]) -> list[tuple]:
    require(rows, "recognizer stream is empty")
    require(all(row.get("type") in ("partial", "final") for row in rows),
            "recognizer stream has an unexpected event")
    require(sum(row["type"] == "final" for row in rows) == 1,
            "recognizer stream must contain exactly one final")
    require(rows[-1]["type"] == "final", "final must be the last recognizer event")
    result = []
    previous_samples = -1
    for row in rows:
        for key in ("chunk", "samples", "last_sample_index", "text"):
            require(key in row, f"recognizer event missing {key}")
        require(row["last_sample_index"] == row["samples"] - 1,
                "recognizer sample boundary is inconsistent")
        require(type(row["chunk"]) is int and type(row["samples"]) is int and
                type(row["last_sample_index"]) is int and row["samples"] > 0 and
                row["samples"] >= previous_samples,
                "recognizer chunk or sample boundaries regress")
        require(isinstance(row["text"], str), "recognizer text must be a string")
        previous_samples = row["samples"]
        result.append((row["type"], row["chunk"], row["samples"],
                       row["last_sample_index"], row["text"]))
    return result


def verify_capture(run: Path, periods: int, require_partials: bool,
                   array_side: int = 8) -> dict:
    require((run / "adapter.exit").read_text(encoding="ascii").strip() == "0",
            f"{run.name} capture, shutdown or replay returned a failure")
    kernel = check_kernel(run / "kernel.log", periods, PERIOD_SAMPLES)
    ingest, final_samples, eof_ns = check_ingest(
        run / "ingest.log", kernel, periods, PERIOD_SAMPLES)
    partials, nonempty, changed = check_stdout(
        run / "results.jsonl", kernel, ingest, final_samples, eof_ns, require_partials)
    verify_stream_identity(run / "recognizer.log", 1)
    verify_array_identity(run, array_side)
    require(kernel["samples"] == periods * PERIOD_SAMPLES,
            "capture sample count differs from the configured SG periods")
    return {"kernel": kernel, "ingest": ingest, "final_samples": final_samples,
            "eof_ns": eof_ns, "partials": partials, "nonempty_partials": nonempty,
            "changed_partial_pairs": changed}


def verify_projection_jobs(user_rows: list[dict], m5_rows: list[dict],
                           decode_calls: int, array_side: int) -> int:
    require(decode_calls > 0 and user_rows and m5_rows,
            "HYBRID run has no completed M5 projection jobs")
    if array_side == 8:
        return verify_jobs(user_rows, m5_rows, decode_calls)
    works = int(ARRAY_IDENTITY[array_side]["works"])
    user = {int(row["job_id"]): row for row in user_rows}
    m5 = {int(row["job_id"]): row for row in m5_rows}
    require(len(user) == len(user_rows) and len(m5) == len(m5_rows) and
            list(user) == list(m5) == sorted(user),
            "16x16 HAL/M5 job identities or ordering differ")
    require(len(user) == decode_calls * 2,
            "16x16 requires two PL projection jobs for every Decode")
    by_chunk = {}
    for job_id, call in user.items():
        kernel = m5[job_id]
        projection = int(call["projection"])
        require(int(call["works"]) == works and
                projection in (1, 2) and projection == int(kernel["projection"]) and
                all(int(kernel[key]) == works for key in ("works", "tx", "rx", "m6", "irq_done")) and
                int(kernel["irq_error"]) == 0,
                f"incomplete 16x16 PL execution for job {job_id}")
        by_chunk.setdefault(int(call["chunk"]), []).append(projection)
    require(list(by_chunk) == list(range(1, decode_calls + 1)) and
            all(sorted(pair) == [1, 2] for pair in by_chunk.values()),
            "16x16 Decode chunks lack the OUT/FFN3 projection pair")
    return len(user)


def verify_live_hybrid_jobs(run: Path, capture: dict, decode_events: list[dict],
                            array_side: int = 8) -> dict:
    kernel_log = run / "kernel.log"
    user_rows = load_markers(run / "recognizer.log", "ASR_HYBRID_HAL ")
    m5_rows = load_markers(kernel_log, "ASR_HYBRID M5 ")
    m5_profiles = load_markers(kernel_log, "ASR_HYBRID PROFILE ")
    decode_calls = len({int(row["chunk"]) for row in user_rows})
    works_per_projection = int(ARRAY_IDENTITY[array_side]["works"])
    completed_jobs = verify_projection_jobs(user_rows, m5_rows, decode_calls, array_side)
    profiles = {int(row["job_id"]): row for row in m5_profiles}
    require(len(profiles) == len(m5_profiles) and profiles.keys() ==
            {int(row["job_id"]) for row in m5_rows},
            "M5 monotonic interval profiles do not cover the completed jobs exactly")
    detailed_windows = (verify_16x16_work_windows(kernel_log, m5_rows, profiles, capture)
                       if array_side == 16 else None)
    start_ns = capture["kernel"]["start"]
    last_open_ns = capture["kernel"]["last_open"]
    final_rows = [row for row in decode_events if row.get("type") == "final"]
    require(len(final_rows) == 1 and int(final_rows[0]["chunk"]) == decode_calls,
            "final Decode chunk does not equal the HAL-derived Decode count")
    published = {}
    for row in decode_events:
        if row.get("type") not in ("partial", "final"):
            continue
        published.setdefault(int(row["chunk"]), []).append(int(row["observed_ns"]))
    intervals = []
    completed_before_last_open = 0
    jobs_with_audio_callback = 0
    for row in m5_rows:
        job_id = int(row["job_id"])
        profile = profiles[job_id]
        start = int(profile["start_ns"])
        end = int(profile["end_ns"])
        chunk = int(next(call["chunk"] for call in user_rows
                         if int(call["job_id"]) == job_id))
        require(start_ns < start < end,
                f"M5 job {job_id} has an invalid interval or starts before MIC START")
        require(chunk in published and any(end < observed for observed in published[chunk]),
                f"M5 job {job_id} did not complete before publication of Decode chunk {chunk}")
        if end < last_open_ns:
            completed_before_last_open += 1
            if any(start < period_ns < end for period_ns in capture["kernel"]["periods"].values()):
                jobs_with_audio_callback += 1
        intervals.append((start, end))
    require(completed_before_last_open > 0,
            "no M5 job completed between MIC START and the last-open audio bound")
    require(jobs_with_audio_callback > 0,
            "no HP1 period callback was observed inside an in-recording M5 interval")
    return {"decode_calls": decode_calls, "m5_jobs": completed_jobs,
            "works_per_projection": works_per_projection,
            "m5_job_intervals": len(intervals),
            "m5_jobs_completed_before_last_open": completed_before_last_open,
            "m5_jobs_drained_after_last_open": len(intervals) - completed_before_last_open,
            "m5_jobs_with_hp1_period_callback": jobs_with_audio_callback,
            **(detailed_windows or {})}


def irq_counts_with_mic(path: Path) -> dict[int, int]:
    totals = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.search(r"^\s*\d+:\s+([0-9 ]+?)\s+GIC-0\s+(61|62|63|64)\s+", line)
        if match:
            irq = int(match[2])
            require(irq not in totals, f"duplicate GIC interrupt {irq}")
            totals[irq] = sum(int(value) for value in match[1].split())
    require(totals.keys() == {61, 62, 63, 64},
            "expected HP0 TX/RX, M6, and HP1 microphone IRQ counters")
    return totals


def verify_irq_delta(run: Path, m5_jobs: int) -> dict:
    before = irq_counts_with_mic(run / "irq-before.txt")
    after = irq_counts_with_mic(run / "irq-after.txt")
    delta = {irq: after[irq] - count for irq, count in before.items()}
    require(set(delta) == {61, 62, 63, 64}, "expected four distinct board IRQ counters")
    require(all(value > 0 for value in delta.values()),
            "one or more distinct HP0/HP1/M6 IRQ counters did not advance")
    # Each completed work produces one TX, RX and PL-completion interrupt.
    require(all(delta[irq] >= m5_jobs for irq in (61, 62, 63)),
            "HP0/M6 IRQ deltas do not cover each completed M5 work")
    require(delta[64] > 0, "HP1 microphone IRQ did not advance during recording")
    return delta


def compare_streams(live_rows: list[dict], replay_rows: list[dict]) -> dict:
    live_sig = signature(live_rows)
    replay_sig = signature(replay_rows)
    live_final, replay_final = live_rows[-1], replay_rows[-1]
    require(live_final["text"] == replay_final["text"],
            "CPU_ONLY replay final text differs from live HYBRID")
    require(live_final["samples"] == replay_final["samples"],
            "CPU_ONLY replay final sample boundary differs from live HYBRID")
    live_text = [(row[0], row[1], row[4]) for row in live_sig]
    replay_text = [(row[0], row[1], row[4]) for row in replay_sig]
    require(live_text == replay_text, "CPU_ONLY replay text or Decode order differs")
    # Pipe scheduling may split partial delivery at different sample watermarks.
    # Preserve those values in the report while requiring ordered in-range
    # watermarks and exact final coverage from both streams.
    return {
        "common_text_chunks": len({row[1] for row in live_text}),
        "sample_boundary_differences": sum(a[2] != b[2] for a, b in zip(live_sig, replay_sig))
        if len(live_sig) == len(replay_sig) else None,
        "live_events": len(live_sig), "replay_events": len(replay_sig),
    }


def verify_replay_ingest(live_log: Path, replay_log: Path, final_samples: int) -> None:
    source = load_markers(replay_log, "MIC_REPLAY ")
    require(len(source) == 1 and source[0].get("periods") == str(LIVE_PERIODS),
            "CPU replay did not consume the complete archived PCM cadence")
    fields = ("seq", "input_frames", "output_frames", "total_output_frames")
    live = load_markers(live_log, "MIC_INGEST ")
    replay = load_markers(replay_log, "MIC_INGEST ")
    require(len(live) == len(replay) == LIVE_PERIODS and
            [tuple(row[key] for key in fields) for row in live] ==
            [tuple(row[key] for key in fields) for row in replay],
            "CPU replay preprocessing produced different period/sample totals")
    eof = load_markers(replay_log, "MIC_EOF ")
    require(len(eof) == 1 and eof[0].get("total_output_frames") == str(final_samples),
            "CPU replay resampler drain did not cover the expected sample count")


def verify(root: Path, short_root: Path | None = None,
           live_root: Path | None = None, array_side: int = 8) -> dict:
    short = short_root if short_root is not None else root / "short"
    live = live_root if live_root is not None else root / "live"
    if (short / "short").is_dir():
        short = short / "short"
    if (live / "live").is_dir():
        live = live / "live"
    require(array_side in ARRAY_IDENTITY, "array_side must be 8 or 16")
    short_meta = verify_runner(short / "runner.json", "HYBRID", 1, array_side=array_side)
    live_meta = verify_runner(live / "runner.json", "HYBRID", 1, array_side=array_side)
    require(short_meta.get("mic_module_unloaded") is True,
            "short capture did not prove MIC module unload")
    require(live_meta.get("mic_module_unloaded") is True and
            live_meta.get("projection_module_unloaded") is True,
            "live run did not prove safe MIC and projection module unload")
    short_capture = verify_capture(short, SHORT_PERIODS, False, array_side)
    live_capture = verify_capture(live, LIVE_PERIODS, True, array_side)
    short_hash = verify_archive(short, SHORT_PERIODS * PERIOD_SAMPLES)
    live_hash = verify_archive(live, LIVE_PERIODS * PERIOD_SAMPLES)
    require(short_meta.get("capture_sha256") == short_hash,
            "short runner identity does not match its archived PCM")
    require(live_meta.get("capture_sha256") == live_hash,
            "live runner identity does not match its archived PCM")

    live_rows = stream_rows(live / "results.jsonl")
    hybrid_jobs = verify_live_hybrid_jobs(live, live_capture, live_rows, array_side)
    irq_delta = verify_irq_delta(
        live, hybrid_jobs["m5_jobs"] * hybrid_jobs["works_per_projection"])

    replay = live / "cpu-replay"
    replay_meta = verify_runner(replay / "runner.json", "CPU_ONLY", 0, live_hash,
                                array_side=array_side)
    verify_stream_identity(replay / "recognizer.log", 0)
    require(not load_markers(replay / "recognizer.log", "ASR_HYBRID_HAL "),
            "CPU_ONLY replay emitted PL jobs")
    verify_replay_ingest(live / "ingest.log", replay / "ingest.log", live_capture["final_samples"])
    replay_rows = stream_rows(replay / "results.jsonl")
    comparison = compare_streams(live_rows, replay_rows)
    require(replay_meta.get("replay_input") in ("capture.pcm32le", "../capture.pcm32le"),
            "CPU replay does not identify the archived PCM input")

    return {
        "status": "PASS", "short_periods": SHORT_PERIODS,
        "live_periods": LIVE_PERIODS, "short_capture_sha256": short_hash,
        "live_capture_sha256": live_hash, "live_hybrid": hybrid_jobs,
        "live_irq_delta": irq_delta,
        "live_nonempty_partials": live_capture["nonempty_partials"],
        "live_changed_nonempty_partials": live_capture["changed_partial_pairs"],
        "live_final_samples": live_capture["final_samples"],
        "cpu_replay_equal": True, "stream_comparison": comparison,
        "live_decode_final_text": live_rows[-1]["text"],
    }


def verify_short(root: Path, array_side: int = 8) -> dict:
    run = root / "short" if (root / "short").is_dir() else root
    require(array_side in ARRAY_IDENTITY, "array_side must be 8 or 16")
    meta = verify_runner(run / "runner.json", "HYBRID", 1, array_side=array_side)
    require(meta.get("mic_module_unloaded") is True,
            "short capture did not prove MIC module unload")
    capture = verify_capture(run, SHORT_PERIODS, False, array_side)
    digest = verify_archive(run, SHORT_PERIODS * PERIOD_SAMPLES)
    require(meta.get("capture_sha256") == digest,
            "short runner identity does not match its archived PCM")
    rows = stream_rows(run / "results.jsonl")
    # Short synthetic-duration speech need not produce live partial text, but
    # backend identity and the single final remain part of the capture proof.
    result = {"status": "PASS", "periods": SHORT_PERIODS,
              "capture_sha256": digest, "events": len(rows),
              "final_samples": capture["final_samples"]}
    if array_side == 16:
        require(meta.get("projection_module_unloaded") is True,
                "short capture did not prove projection executor unload")
        works = int(ARRAY_IDENTITY[array_side]["works"])
        jobs = verify_projection_jobs(load_markers(run / "recognizer.log", "ASR_HYBRID_HAL "),
                                      load_markers(run / "kernel.log", "ASR_HYBRID M5 "),
                                      int(rows[-1]["chunk"]), array_side)
        result.update(m5_jobs=jobs, irq_delta=verify_irq_delta(run, jobs * works))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board_evidence", type=Path)
    parser.add_argument("--array-side", type=int, choices=(8, 16), default=8,
                        help="physical systolic array side (default: 8)")
    parser.add_argument("--short-only", action="store_true",
                        help="validate only the two-period short capture directory")
    parser.add_argument("--short-root", type=Path,
                        help="short capture directory, when evidence downloads are separate")
    parser.add_argument("--live-root", type=Path,
                        help="live capture directory, when evidence downloads are separate")
    args = parser.parse_args()
    try:
        if args.short_only and (args.short_root or args.live_root):
            parser.error("--short-only cannot be combined with --short-root/--live-root")
        if (args.short_root is None) != (args.live_root is None):
            parser.error("provide both --short-root and --live-root")
        if args.short_only:
            result = verify_short(args.board_evidence, args.array_side)
        elif args.short_root:
            result = verify(args.board_evidence, args.short_root, args.live_root,
                            args.array_side)
        else:
            result = verify(args.board_evidence, array_side=args.array_side)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (EvidenceError, OSError, ValueError, KeyError, TypeError) as exc:
        print(f"FAIL: MIC_HYBRID {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
