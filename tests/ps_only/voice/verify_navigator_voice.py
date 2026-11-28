#!/usr/bin/env python3
"""Check P9-T07 Navigator ASR -> TTS -> ASR board evidence (JSONL)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any


SCHEMA = "p9_t07.voice.v1"
EXPECTED_PERIODS = 224
EXPECTED_PERIOD_SAMPLES = 4096
EXPECTED_CAPTURE_SAMPLES = EXPECTED_PERIODS * EXPECTED_PERIOD_SAMPLES
EXPECTED_ASR_SAMPLES = 305835
MIN_QUIET_GUARD_MS = 50


class EvidenceError(Exception):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def events_of(events: list[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    return [event for event in events if event.get("event") == name]


def one(events: list[dict[str, Any]], name: str) -> dict[str, Any]:
    matches = events_of(events, name)
    require(len(matches) == 1, f"expected exactly one {name}, found {len(matches)}")
    return matches[0]


def epoch_events(events: list[dict[str, Any]], name: str, epoch: Any) -> list[dict[str, Any]]:
    return [event for event in events_of(events, name) if event.get("epoch") == epoch]


def truthy_fields(event: dict[str, Any], keys: tuple[str, ...], label: str) -> None:
    missing = [key for key in keys if event.get(key) is not True]
    require(not missing, f"{label} lacks positive proof for: {', '.join(missing)}")


def success(value: Any) -> bool:
    # P9-T04 TX UAPI reports result=1 for successful real playback. String
    # spellings are supported for runners that serialize enum names.
    return value in (1, "1", "success", "SUCCESS", "ok", "OK", "pass", "PASS")


def verify(events: list[dict[str, Any]], evidence_dir: Path) -> dict[str, Any]:
    require(bool(events), "empty event log")
    run_ids = {event.get("run_id") for event in events}
    require(len(run_ids) == 1 and None not in run_ids and "" not in run_ids,
            "events must carry one nonempty run_id")
    run_id = next(iter(run_ids))
    for index, event in enumerate(events, 1):
        require(event.get("schema") == SCHEMA, f"line {index}: schema must be {SCHEMA}")
        require(isinstance(event.get("event"), str), f"line {index}: missing event name")
        require(isinstance(event.get("mono_ns"), int), f"line {index}: mono_ns must be integer")
    times = [event["mono_ns"] for event in events]
    require(times == sorted(times), "event timestamps are not monotonic")
    require(len(events_of(events, "run_start")) == 1, "expected one run_start")
    require(len(events_of(events, "run_end")) == 1, "expected one run_end")
    require(events.index(events_of(events, "run_start")[0]) < events.index(events_of(events, "run_end")[0]),
            "run_end precedes run_start")
    end = one(events, "run_end")
    require(success(end.get("result", end.get("status"))), "run_end is not successful")

    starts = events_of(events, "asr_start")
    requests = events_of(events, "tts_request")
    require(len(starts) == 3, f"expected three finite MIC sessions, found {len(starts)}")
    require(len(requests) == 2, f"expected two TTS cycles, found {len(requests)}")
    require(len(starts) == len(requests) + 1,
            "initial repetition profile requires MIC -> TTS -> MIC -> TTS -> MIC")
    epochs = [item.get("epoch") for item in starts]
    require(None not in epochs and epochs[0] != epochs[1], "ASR epochs must be distinct and present")
    require(len(set(epochs)) == len(epochs), "logical ASR epoch reused")
    resident_pids = {start.get("resident_pid") for start in starts}
    require(len(resident_pids) == 1 and None not in resident_pids,
            "ASR recognizer process changed between captures")
    for ordinal, start in enumerate(starts, 1):
        require(start.get("source") == "finite_mic", f"ASR round {ordinal} is not finite MIC")
        require(start.get("periods") == EXPECTED_PERIODS,
                f"ASR round {ordinal}: expected {EXPECTED_PERIODS} finite periods")
        require(start.get("period_samples") == EXPECTED_PERIOD_SAMPLES,
                f"ASR round {ordinal}: expected {EXPECTED_PERIOD_SAMPLES} samples per period")
        captured = start.get("captured_samples", start.get("pcm_samples"))
        require(captured == EXPECTED_CAPTURE_SAMPLES,
                f"ASR round {ordinal}: capture count must be {EXPECTED_CAPTURE_SAMPLES}")
        require(start.get("accepted", True) is True, f"ASR round {ordinal} was not accepted")

    finals: list[dict[str, Any]] = []
    quiets: list[dict[str, Any]] = []
    for ordinal, epoch in enumerate(epochs, 1):
        efinals = epoch_events(events, "asr_final", epoch)
        eeofs = epoch_events(events, "asr_source_eof", epoch)
        equiets = epoch_events(events, "asr_quiescent", epoch)
        require(len(efinals) == 1, f"ASR epoch {epoch}: expected exactly one final, got {len(efinals)}")
        require(len(eeofs) == 1, f"ASR epoch {epoch}: expected one natural source EOF")
        require(len(equiets) == 1, f"ASR epoch {epoch}: expected one quiescence record")
        final, eof, quiet = efinals[0], eeofs[0], equiets[0]
        require(final["mono_ns"] > eof["mono_ns"], f"ASR epoch {epoch}: final must follow source EOF")
        start = starts[ordinal - 1]
        require(eof.get("captured_samples", start.get("captured_samples", start.get("pcm_samples")))
                == EXPECTED_CAPTURE_SAMPLES,
                f"ASR epoch {epoch}: EOF captured sample count mismatch")
        require(eof.get("accepted_samples_16k") == EXPECTED_ASR_SAMPLES,
                f"ASR epoch {epoch}: expected {EXPECTED_ASR_SAMPLES} accepted ASR samples")
        require(final.get("count") == 1, f"ASR epoch {epoch}: final count must be one")
        require(final.get("samples") == eof.get("accepted_samples_16k"),
                f"ASR epoch {epoch}: final samples do not match accepted input")
        require(final.get("last_sample_index") == final.get("samples", 0) - 1,
                f"ASR epoch {epoch}: final sample boundary is not zero-based inclusive")
        require(isinstance(final.get("text"), str), f"ASR epoch {epoch}: final text missing")
        require(quiet.get("stream_idle", quiet.get("stream_closed")) is True,
                f"ASR epoch {epoch} stream is not closed")
        require(quiet.get("model_idle") is True, f"ASR epoch {epoch} model is not idle")
        require(quiet.get("no_inflight_inference", quiet.get("worker_idle")) is True,
                f"ASR epoch {epoch} still has inference in flight")
        truthy_fields(quiet, ("dma_safe", "queue_empty", "leases_empty"),
                      f"ASR epoch {epoch} quiescence")
        require(final.get("backend_generation") == 1,
                f"ASR epoch {epoch}: warm backend generation must remain 1")
        require(final.get("warm_stream_seq") == epoch,
                f"ASR epoch {epoch}: warm stream sequence mismatch")
        require(quiet["mono_ns"] >= final["mono_ns"], f"ASR epoch {epoch}: quiescence precedes final")
        finals.append(final)
        quiets.append(quiet)

    capture_hashes = []
    mic_intervals = []
    for index, start in enumerate(starts, 1):
        digest = start.get("pcm_sha256")
        capture_dir = Path(start.get("directory", f"mic-{index}"))
        if not capture_dir.is_absolute():
            capture_dir = evidence_dir / capture_dir
        hash_file = capture_dir / "pcm.sha256"
        if digest is None:
            try:
                digest = hash_file.read_text(encoding="ascii").split()[0]
            except (OSError, IndexError) as error:
                raise EvidenceError(f"ASR capture {index}: missing post-capture pcm.sha256") from error
        require(isinstance(digest, str) and len(digest) == 64,
                f"ASR capture {index}: invalid PCM SHA-256")
        pcm_file = capture_dir / "capture.pcm32le"
        require(pcm_file.is_file() and pcm_file.stat().st_size == EXPECTED_CAPTURE_SAMPLES * 4,
                f"ASR capture {index}: raw PCM artifact missing or wrong size")
        actual_digest = hashlib.sha256(pcm_file.read_bytes()).hexdigest()
        require(actual_digest == digest,
                f"ASR capture {index}: pcm.sha256 does not match raw PCM")
        ingest = (capture_dir / "ingest.log").read_text(encoding="utf-8", errors="replace")
        eof_lines = [line for line in ingest.splitlines() if line.startswith("MIC_EOF ")]
        require(len(eof_lines) == 1, f"ASR capture {index}: expected one raw MIC_EOF record")
        eof_fields = dict(re.findall(r"([A-Za-z_]+)=([^\s]+)", eof_lines[0]))
        raw_eof_ns = int(eof_fields.get("t_ns", "-1"))
        require(raw_eof_ns > 0 and int(eof_fields.get("total_output_frames", "-1"))
                == EXPECTED_ASR_SAMPLES,
                f"ASR capture {index}: raw MIC_EOF timestamp/sample count is invalid")
        raw_results = []
        with (capture_dir / "results.jsonl").open("r", encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    row = json.loads(line)
                    if row.get("type") == "final":
                        raw_results.append(row)
        require(len(raw_results) == 1, f"ASR capture {index}: raw results must contain one final")
        raw_final = raw_results[0]
        require(raw_final.get("observed_ns", 0) > raw_eof_ns,
                f"ASR capture {index}: raw ASR final did not follow MIC_EOF")
        require(raw_final.get("samples") == EXPECTED_ASR_SAMPLES and
                raw_final.get("last_sample_index") == EXPECTED_ASR_SAMPLES - 1,
                f"ASR capture {index}: raw ASR final sample boundary mismatch")
        require(raw_final.get("text") == finals[index - 1].get("text"),
                f"ASR capture {index}: JSONL final differs from event summary")
        kernel_log = (capture_dir / "kernel.log").read_text(encoding="utf-8", errors="replace")
        physical_starts = re.findall(r"^ASR_MIC START t_ns=(\d+)\b", kernel_log, re.MULTILINE)
        physical_stops = re.findall(r"^ASR_MIC STOP t_ns=(\d+) .*\bsafe=1\b.*\bresult=0\b",
                                    kernel_log, re.MULTILINE)
        require(len(physical_starts) == len(physical_stops) == 1,
                f"ASR capture {index}: expected one physical START and safe successful STOP")
        physical_start, physical_stop = int(physical_starts[0]), int(physical_stops[0])
        require(start["mono_ns"] <= physical_start < physical_stop <= raw_eof_ns,
                f"ASR capture {index}: physical START/STOP do not match request and EOF")
        mic_intervals.append((physical_start, physical_stop))
        capture_hashes.append(digest)
    replay_id = starts[0].get("digital_replay_id")
    paired = bool(replay_id) and all(start.get("digital_replay_id") == replay_id for start in starts)
    if paired:
        require(all(value == capture_hashes[0] for value in capture_hashes),
                "same fixed-stimulus replay must have identical captured PCM hashes")
        require(all(final.get("text") == finals[0].get("text") for final in finals),
                "same fixed-stimulus replay must produce identical final text")
        require(all(final.get("last_sample_index") == finals[0].get("last_sample_index")
                    for final in finals),
                "same fixed-stimulus replay must have identical ASR sample boundaries")
    else:
        for epoch, final in zip(epochs, finals):
            require(final["text"].strip(), f"live MIC epoch {epoch}: final contains no speech text")

    total_frames = total_bytes = 0
    per_request = []
    for cycle, request in enumerate(requests):
        require(request.get("accepted", True) is True, f"TTS request {cycle + 1} was not accepted")
        require(isinstance(request.get("request_id"), (str, int)), "TTS request_id missing")
        require(isinstance(request.get("generation"), (str, int)), "TTS generation missing")
        require(isinstance(request.get("text"), str) and request["text"], "TTS text missing")
        require(request.get("text_scalars", len(request["text"])) <= 200,
                "TTS text exceeds profile limit")
        require(mic_intervals[cycle][0] < request["mono_ns"] < mic_intervals[cycle][1],
                f"TTS request {cycle + 1} was not queued during active finite capture")
        request_id, generation = request["request_id"], request["generation"]

        rejects = [event for event in events_of(events, "request_rejected")
                   if event.get("operation") == "start_asr" and event.get("request_id") == request_id]
        require(len(rejects) == 1,
                f"TTS request {request_id}: expected one start_asr rejection during active output")
        rejected = rejects[0]
        require(rejected.get("observed") in ("busy", "BUSY", "rejected", "REJECTED"),
                "start_asr during output was not rejected as BUSY")
        require(rejected.get("stage") in ("output_active", "tts_active", "output_draining"),
                "start_asr rejection did not occur during active/draining output")
        require(rejected.get("epoch_opened") is False,
                "rejected start_asr unexpectedly opened an epoch")

        scoped = lambda name: [event for event in events_of(events, name)
                               if event.get("request_id") == request_id]
        plans = scoped("tts_plan")
        require(len(plans) == 1, f"TTS request {request_id}: expected one plan")
        plan = plans[0]
        require(plan.get("generation") == generation, "TTS plan generation mismatch")
        require(plan["mono_ns"] > quiets[cycle]["mono_ns"],
                f"TTS request {request_id}: plan started before ASR natural EOF/quiescence")
        segments = scoped("tts_segment_ready")
        tx_results = scoped("tx_result")
        require(segments and len(tx_results) == len(segments),
                f"TTS request {request_id}: each segment must have one real TX result")
        segment_ids = [segment.get("segment_seq", segment.get("segment")) for segment in segments]
        require(segment_ids == list(range(len(segments))),
                "TTS segment sequence must start at zero and be contiguous")
        require(plan.get("segments") == len(segments),
                f"TTS request {request_id}: plan segment count mismatch")
        for segment in segments:
            require(segment.get("generation") == generation, "TTS segment generation mismatch")
            require(isinstance(segment.get("samples"), int) and segment["samples"] > 0,
                    "TTS segment sample count must be positive")
            rate = segment.get("sample_rate_hz", segment.get("rate_hz"))
            plan_rate = plan.get("sample_rate_hz", rate)
            require(rate == plan_rate, "TTS segment sample rate differs from plan")
            require(segment.get("samples", 0) <= rate * 10,
                    "TTS segment exceeds 10 second profile limit")

        submitted_frames = sent_frames = submitted_bytes = 0
        tx_ids = [result.get("segment_seq", result.get("segment")) for result in tx_results]
        require(sorted(tx_ids) == segment_ids,
                f"TTS request {request_id}: TX segment results do not match generated segments")
        for result in tx_results:
            require(result.get("generation", generation) == generation, "TX result generation mismatch")
            require(success(result.get("result")), "TX result is not successful")
            require(success(result.get("dma_result")), "TX DMA did not complete successfully")
            require("flags" in result and "reason" in result,
                    "TX result must include hardware flags and terminal reason")
            require(result.get("underrun", False) is False and
                    result.get("error", result.get("system_error", 0) != 0) is False,
                    "TX underrun/error reported")
            req, sent, byte_count = (result.get("request_frames"), result.get("sent_frames"),
                                     result.get("write_bytes"))
            require(isinstance(req, int) and req > 0 and isinstance(sent, int) and sent == req,
                    "TX sent frames must equal requested frames")
            flags = result["flags"]
            require(isinstance(flags, int) and flags & 0xFF000000 == 0xEC000000 and
                    flags & 0x00FFFFFF == sent and result["reason"] == 0,
                    "TX hardware must prove E-tag READY, drain/mute and exact frame count")
            require(byte_count == 4 * req, "TX write_bytes must match stereo S16LE frames")
            submitted_frames += req
            sent_frames += sent
            submitted_bytes += byte_count
        require(submitted_frames == sent_frames, "aggregate TX frame accounting does not reconcile")

        drains = scoped("playback_drained")
        guards = scoped("quiet_guard_elapsed")
        readies = scoped("asr_ready")
        require(len(drains) == len(guards) == len(readies) == 1,
                f"TTS request {request_id}: expected one drain, guard, and READY")
        drain, guard, ready = drains[0], guards[0], readies[0]
        require(drain.get("generation", generation) == generation, "playback drain generation mismatch")
        truthy_fields(drain, ("dma_no_further_read", "fifo_empty", "final_frame_observed",
                              "output_muted", "callbacks_released"),
                      "playback drain")
        require(drain.get("frames_submitted") == submitted_frames and
                drain.get("frames_sent") == sent_frames,
                "playback drain aggregate frame counts mismatch TX results")
        require(drain.get("segments_submitted") == len(segments) and
                drain.get("segments_sent") == len(segments),
                "playback drain segment counts mismatch generated segments")
        require(isinstance(guard.get("guard_ms"), (float, int)) and
                guard["guard_ms"] >= MIN_QUIET_GUARD_MS,
                f"quiet guard must be at least {MIN_QUIET_GUARD_MS} ms")
        require(guard["mono_ns"] >= drain["mono_ns"], "quiet guard completed before playback drain")
        require(ready["mono_ns"] >= guard["mono_ns"], "ASR READY preceded output guard completion")
        require(ready.get("compute_owner") == "none", "ASR READY requires compute_owner=none")
        require(ready.get("transition_borrow") is False, "ASR READY still has a transition borrow")
        require(starts[cycle + 1]["mono_ns"] > ready["mono_ns"],
                f"ASR session {cycle + 2} start preceded explicit READY")
        require(starts[cycle + 1]["mono_ns"] > drain["mono_ns"] and
                starts[cycle + 1]["mono_ns"] > guard["mono_ns"],
                "new MIC started before output was safely quiescent")
        require(mic_intervals[cycle + 1][0] > ready["mono_ns"],
                "physical MIC start preceded READY")
        per_request.append({"request_id": request_id, "segments": len(segments),
                            "tx_frames": sent_frames, "guard_ms": guard["guard_ms"],
                            "guard_report_to_mic_start_ms":
                                (mic_intervals[cycle + 1][0] - guard["mono_ns"]) / 1e6})
        total_frames += sent_frames
        total_bytes += submitted_bytes

    require(events.index(events_of(events, "run_end")[0]) > events.index(quiets[-1]),
            "run ended before final ASR quiescence")

    return {
        "status": "PASS",
        "run_id": run_id,
        "asr_epochs": epochs,
        "capture_samples_each": EXPECTED_CAPTURE_SAMPLES,
        "asr_samples_each": EXPECTED_ASR_SAMPLES,
        "tts_cycles": per_request,
        "tx_frames": total_frames,
        "tx_bytes": total_bytes,
        "paired_replay_comparison": bool(paired),
        "quiet_guard_ms": guard["guard_ms"],
    }


def read_events(path: Path) -> list[dict[str, Any]]:
    events = []
    try:
        with path.open("r", encoding="utf-8") as stream:
            for line_no, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    value = json.loads(line)
                except json.JSONDecodeError as error:
                    raise EvidenceError(f"line {line_no}: invalid JSON: {error}") from error
                if not isinstance(value, dict):
                    raise EvidenceError(f"line {line_no}: each JSONL row must be an object")
                events.append(value)
    except OSError as error:
        raise EvidenceError(f"cannot read {path}: {error}") from error
    return events


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event_log", type=Path, help="runner JSONL event log")
    parser.add_argument("--evidence-dir", type=Path,
                        help="root containing mic-N capture directories (defaults to event log directory)")
    parser.add_argument("--json-out", type=Path, help="also write the machine-readable verdict here")
    args = parser.parse_args()
    try:
        verdict = verify(read_events(args.event_log), args.evidence_dir or args.event_log.parent)
    except EvidenceError as error:
        verdict = {"status": "FAIL", "reason": str(error)}
        print(json.dumps(verdict, ensure_ascii=False, sort_keys=True))
        if args.json_out:
            args.json_out.write_text(json.dumps(verdict, ensure_ascii=False, indent=2) + "\n",
                                     encoding="utf-8")
        return 1
    print(json.dumps(verdict, ensure_ascii=False, sort_keys=True))
    if args.json_out:
        args.json_out.write_text(json.dumps(verdict, ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
