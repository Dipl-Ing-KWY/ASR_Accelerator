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
                  source_hash: str | None = None) -> dict:
    meta = read_json(path)
    require(meta.get("requested_backend") == requested,
            f"{path.parent.name} requested_backend identity mismatch")
    require(type(meta.get("actual_ort_backend")) is int and
            meta["actual_ort_backend"] == ort_backend,
            f"{path.parent.name} actual ORT backend identity mismatch")
    if source_hash is not None:
        require(meta.get("source_capture_sha256") == source_hash,
                "CPU replay does not identify the archived capture SHA-256")
    return meta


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


def verify_capture(run: Path, periods: int, require_partials: bool) -> dict:
    require((run / "adapter.exit").read_text(encoding="ascii").strip() == "0",
            f"{run.name} capture, shutdown or replay returned a failure")
    kernel = check_kernel(run / "kernel.log", periods, PERIOD_SAMPLES)
    ingest, final_samples, eof_ns = check_ingest(
        run / "ingest.log", kernel, periods, PERIOD_SAMPLES)
    partials, nonempty, changed = check_stdout(
        run / "results.jsonl", kernel, ingest, final_samples, eof_ns, require_partials)
    verify_stream_identity(run / "recognizer.log", 1)
    require(kernel["samples"] == periods * PERIOD_SAMPLES,
            "capture sample count differs from the configured SG periods")
    return {"kernel": kernel, "ingest": ingest, "final_samples": final_samples,
            "eof_ns": eof_ns, "partials": partials, "nonempty_partials": nonempty,
            "changed_partial_pairs": changed}


def verify_live_hybrid_jobs(run: Path, capture: dict, decode_events: list[dict]) -> dict:
    recognizer = run / "recognizer.log"
    kernel_log = run / "kernel.log"
    user_rows = load_markers(recognizer, "ASR_HYBRID_HAL ")
    m5_rows = load_markers(kernel_log, "ASR_HYBRID M5 ")
    m5_profiles = load_markers(kernel_log, "ASR_HYBRID PROFILE ")
    require(user_rows and m5_rows, "live HYBRID run has no completed M5 projection jobs")
    # Decode count is inferred from the recognizer's partial/final boundaries.
    # Chunk zero is not a model call; each unique output chunk is represented
    # by the corresponding paired projections in HAL telemetry.
    chunk_ids = sorted({int(row["chunk"]) for row in user_rows})
    require(chunk_ids == list(range(1, len(chunk_ids) + 1)),
            "HYBRID HAL Decode chunk IDs are incomplete or out of order")
    decode_calls = len(chunk_ids)
    require(decode_calls > 0, "no Decode was associated with the recording")
    completed_jobs = verify_jobs(user_rows, m5_rows, decode_calls)
    profiles = {int(row["job_id"]): row for row in m5_profiles}
    require(len(profiles) == len(m5_profiles) and profiles.keys() ==
            {int(row["job_id"]) for row in m5_rows},
            "M5 monotonic interval profiles do not cover the completed jobs exactly")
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
            "m5_job_intervals": len(intervals),
            "m5_jobs_completed_before_last_open": completed_before_last_open,
            "m5_jobs_drained_after_last_open": len(intervals) - completed_before_last_open,
            "m5_jobs_with_hp1_period_callback": jobs_with_audio_callback}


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
           live_root: Path | None = None) -> dict:
    short = short_root if short_root is not None else root / "short"
    live = live_root if live_root is not None else root / "live"
    if (short / "short").is_dir():
        short = short / "short"
    if (live / "live").is_dir():
        live = live / "live"
    short_meta = verify_runner(short / "runner.json", "HYBRID", 1)
    live_meta = verify_runner(live / "runner.json", "HYBRID", 1)
    require(short_meta.get("mic_module_unloaded") is True,
            "short capture did not prove MIC module unload")
    require(live_meta.get("mic_module_unloaded") is True and
            live_meta.get("projection_module_unloaded") is True,
            "live run did not prove safe MIC and projection module unload")
    short_capture = verify_capture(short, SHORT_PERIODS, False)
    live_capture = verify_capture(live, LIVE_PERIODS, True)
    short_hash = verify_archive(short, SHORT_PERIODS * PERIOD_SAMPLES)
    live_hash = verify_archive(live, LIVE_PERIODS * PERIOD_SAMPLES)
    require(short_meta.get("capture_sha256") == short_hash,
            "short runner identity does not match its archived PCM")
    require(live_meta.get("capture_sha256") == live_hash,
            "live runner identity does not match its archived PCM")

    live_rows = stream_rows(live / "results.jsonl")
    hybrid_jobs = verify_live_hybrid_jobs(live, live_capture, live_rows)
    irq_delta = verify_irq_delta(live, hybrid_jobs["m5_jobs"] * WORKS_PER_PROJECTION)

    replay = live / "cpu-replay"
    replay_meta = verify_runner(replay / "runner.json", "CPU_ONLY", 0, live_hash)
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


def verify_short(root: Path) -> dict:
    run = root / "short" if (root / "short").is_dir() else root
    meta = verify_runner(run / "runner.json", "HYBRID", 1)
    require(meta.get("mic_module_unloaded") is True,
            "short capture did not prove MIC module unload")
    capture = verify_capture(run, SHORT_PERIODS, False)
    digest = verify_archive(run, SHORT_PERIODS * PERIOD_SAMPLES)
    require(meta.get("capture_sha256") == digest,
            "short runner identity does not match its archived PCM")
    rows = stream_rows(run / "results.jsonl")
    # Short synthetic-duration speech need not produce live partial text, but
    # backend identity and the single final remain part of the capture proof.
    return {"status": "PASS", "periods": SHORT_PERIODS,
            "capture_sha256": digest, "events": len(rows),
            "final_samples": capture["final_samples"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board_evidence", type=Path)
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
            result = verify_short(args.board_evidence)
        elif args.short_root:
            result = verify(args.board_evidence, args.short_root, args.live_root)
        else:
            result = verify(args.board_evidence)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (EvidenceError, OSError, ValueError, KeyError, TypeError) as exc:
        print(f"FAIL: MIC_HYBRID {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
