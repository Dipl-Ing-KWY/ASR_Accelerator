#!/usr/bin/env python3
"""Independently check CPU_ONLY warm-recognizer evidence for Issue #15.

Expected evidence layout (all paths are inputs; this checker never operates a board):

  evidence/serial.stderr, warm.log, warm-idle.log, pid, start-tick
  evidence/sessions/s1/capture/{kernel.log,ingest.log,results.jsonl,pcm.sha256,adapter.exit,...}
  evidence/sessions/s2/capture/...
  evidence/gui/s1/{wire.jsonl,gui-state.jsonl,result.json}
  evidence/gui/s2/{wire.jsonl,gui-state.jsonl,result.json}
  [optional] evidence/cold/s1/{pcm.sha256,results.jsonl}
  [optional] evidence/cold/s2/{pcm.sha256,results.jsonl}

Board and PC clocks are deliberately kept separate. Only board monotonic
timestamps are subtracted from other board monotonic timestamps; host timings
come from the GUI and UART recorder's host monotonic clock.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests" / "dma" / "board"))
from check_p6_001_mic_live import (  # noqa: E402
    check_ingest,
    check_kernel,
    check_stdout,
    read_field_lines,
    read_markers,
    uint,
)
from check_navigator_console import irq_count  # noqa: E402


class EvidenceError(ValueError):
    pass


def require(ok: bool, message: str) -> None:
    if not ok:
        raise EvidenceError(message)


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise EvidenceError(f"{path}:{line_no}: invalid JSON: {exc}") from exc
        require(isinstance(value, dict), f"{path}:{line_no}: expected JSON object")
        rows.append(value)
    return rows


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_pcm_hash(capture: Path) -> str:
    path = capture / "pcm.sha256"
    require(path.is_file(), f"missing captured PCM hash: {path}")
    match = re.search(r"\b([0-9a-fA-F]{64})\b", path.read_text(encoding="ascii"))
    require(match is not None, f"invalid PCM SHA-256 record: {path}")
    return match.group(1).lower()


def get_pcm(capture: Path) -> tuple[str, str | None]:
    """Return recorded PCM identity and bytes hash if raw PCM is retained."""
    digest = read_pcm_hash(capture)
    candidates = [capture / "pcm.raw", capture / "capture.pcm", capture / "pcm.s16le"]
    raw = next((p for p in candidates if p.is_file()), None)
    if raw:
        require(sha256_file(raw) == digest, f"raw PCM hash differs from pcm.sha256: {raw}")
    return digest, str(raw) if raw else None


def wire_rows(path: Path) -> list[tuple[str, int, bytes]]:
    result = []
    for n, row in enumerate(read_jsonl(path), 1):
        try:
            direction, at_ns = row["direction"], row["at_ns"]
            raw = bytes.fromhex(row["bytes_hex"])
        except (KeyError, TypeError, ValueError) as exc:
            raise EvidenceError(f"{path}:{n}: malformed wire row: {exc}") from exc
        require(direction in ("rx", "tx") and isinstance(at_ns, int) and at_ns >= 0,
                f"{path}:{n}: invalid direction/timestamp")
        result.append((direction, at_ns, raw))
    return result


def decode_wire(path: Path) -> list[tuple[str, int, dict]]:
    pending = {"rx": bytearray(), "tx": bytearray()}
    frames = []
    for direction, at_ns, data in wire_rows(path):
        buf = pending[direction]
        buf.extend(data)
        while b"\n" in buf:
            line, _, rest = buf.partition(b"\n")
            pending[direction] = bytearray(rest)
            buf = pending[direction]
            line = line.removesuffix(b"\r")
            if line:
                try:
                    message = json.loads(line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise EvidenceError(f"non-JSON {direction} frame in {path}: {exc}") from exc
                require(isinstance(message, dict), f"non-object {direction} frame in {path}")
                frames.append((direction, at_ns, message))
    require(not any(pending.values()), f"incomplete UART frame in {path}")
    return frames


def gui_click_ns(path: Path, label: str) -> int:
    rows = read_jsonl(path)
    matches = [row for row in rows if row.get("label") == f"before-{label}"]
    require(len(matches) == 1, f"{path}: expected one before-{label} GUI snapshot")
    value = matches[0].get("at_ns")
    require(isinstance(value, int) and value > 0, f"{path}: invalid click timestamp")
    return value


def check_idle(path: Path, worker_pid: int, start_tick: int) -> dict:
    rows = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        fields = dict(item.split("=", 1) for item in raw.split() if "=" in item)
        if fields:
            rows.append(fields)
    phases = {row.get("phase"): row for row in rows}
    require(all(phase in phases for phase in ("before", "ready", "after")),
            "warm-idle.log must contain phase=before, phase=ready, and phase=after snapshots")
    before, ready, after = (phases[phase] for phase in ("before", "ready", "after"))
    for phase, row in (("before", before), ("ready", ready), ("after", after)):
        require(row.get("mic") == "absent", f"{phase}: microphone device was present")
        irq = row.get("hp1_irq")
        require(irq is not None, f"{phase}: missing HP1 IRQ observation")
        require(irq == "absent" or re.fullmatch(r"[0-9]+", irq),
                f"{phase}: malformed HP1 IRQ observation {irq!r}")
        require(row.get("mic_start_count") is not None and
                re.fullmatch(r"[0-9]+", row["mic_start_count"]),
                f"{phase}: malformed microphone start counter")
    require(before["mic_start_count"] == ready["mic_start_count"],
            "microphone started during model preload")
    require(before["hp1_irq"] == ready["hp1_irq"], "HP1 IRQ observation changed during model preload")
    require(ready.get("pid") == str(worker_pid) and after.get("pid") == str(worker_pid),
            "worker PID changed between warm-ready and post-session snapshots")
    require(ready.get("start_tick") == str(start_tick) and after.get("start_tick") == str(start_tick),
            "worker process start tick changed between snapshots")
    return {"device_absent_before_ready_and_after": True,
            "hp1_irq_before": before["hp1_irq"], "hp1_irq_ready": ready["hp1_irq"],
            "hp1_irq_after": after["hp1_irq"],
            "mic_start_count_at_ready": int(ready["mic_start_count"]),
            "mic_start_count_after": int(after["mic_start_count"]),
            "worker_pid_stable": True}


def marker_fields(path: Path, prefix: str) -> list[dict[str, str]]:
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        at = line.find(prefix + " ")
        if at < 0:
            continue
        fields = {}
        for token in line[at + len(prefix) + 1:].split():
            if "=" in token:
                key, value = token.split("=", 1)
                require(key not in fields, f"duplicate {prefix} field {key}")
                fields[key] = value
        records.append(fields)
    return records


def parse_t_ns(fields: dict[str, str], what: str) -> int:
    value = fields.get("t_ns", "")
    require(re.fullmatch(r"[0-9]+", value) is not None, f"{what}: missing integer t_ns")
    return int(value)


def capture_result(capture: Path, session: str, periods: int, period_samples: int,
                   expected_samples: int, require_live: bool) -> dict:
    for name in ("kernel.log", "ingest.log", "results.jsonl", "adapter.exit"):
        require((capture / name).is_file(), f"{session}: missing {capture / name}")
    require((capture / "adapter.exit").read_text().strip() == "0",
            f"{session}: recognizer child did not exit cleanly")
    recognizer_log = capture / "recognizer.log"
    if recognizer_log.is_file():
        config_lines = recognizer_log.read_text(encoding="utf-8", errors="replace").splitlines()
        require("ASR_ORT_CONFIG intra_op_threads=2 fixed_backend=0" in config_lines,
                f"{session}: unexpected ORT thread/backend configuration")
    hw = check_kernel(capture / "kernel.log", periods, period_samples)
    ingested, samples, eof_ns = check_ingest(capture / "ingest.log", hw, periods, period_samples)
    require(samples == expected_samples and
            samples == (hw["samples"] + 2) // 3,
            f"{session}: ASR sample count {samples} differs from frozen window or DMA input")
    irq_delta = irq_count(capture / "irq-after.txt", 64) - irq_count(capture / "irq-before.txt", 64)
    require(irq_delta == periods, f"{session}: HP1 interrupt count differs from completed periods")
    stdout = check_stdout(capture / "results.jsonl", hw, ingested, samples, eof_ns, require_live)
    final = [item for item in read_jsonl(capture / "results.jsonl") if item.get("type") == "final"]
    require(len(final) == 1 and isinstance(final[0].get("text"), str) and final[0]["text"].strip(),
            f"{session}: expected one nonempty healthy final")
    pcm_hash, raw_pcm = get_pcm(capture)
    return {"final_text": final[0]["text"], "pcm_sha256": pcm_hash,
            "raw_pcm_path": raw_pcm, "samples": samples,
            "period0_t_ns": hw["periods"][0], "dma_start_t_ns": hw["start"],
            "dma_stop_t_ns": hw["stop"], "hp1_irq_delta": irq_delta, "m4_partial_count": stdout[0],
            "live_nonempty": stdout[1], "m4_final_observed_ns": final[0]["observed_ns"]}


def check_cold_reference(root: Path, session: str, warm: dict, expected_samples: int) -> dict | None:
    reference = root / "cold" / session
    if not reference.exists():
        return None
    capture = reference / "capture"
    if capture.is_dir():
        pcm_hash = read_pcm_hash(capture)
        result_path = capture / "results.jsonl"
    else:
        pcm_hash = read_pcm_hash(reference)
        result_path = reference / "results.jsonl"
    require(result_path.is_file(), f"{session}: cold CPU reference lacks results.jsonl")
    finals = [item for item in read_jsonl(result_path) if item.get("type") == "final"]
    require(len(finals) == 1 and isinstance(finals[0].get("text"), str) and finals[0]["text"].strip(),
            f"{session}: cold CPU reference must contain exactly one nonempty final")
    require(finals[0].get("samples") == expected_samples,
            f"{session}: cold CPU reference sample count is invalid")
    require(warm["pcm_sha256"] == pcm_hash,
            f"{session}: warm/cold PCM capture hash mismatch")
    require(warm["final_text"] == finals[0]["text"],
            f"{session}: warm/cold CPU_ONLY final text mismatch")
    return {"pcm_match": True, "final_match": True,
            "cold_final_text": finals[0]["text"], "pcm_sha256": pcm_hash}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, help="root of one immutable evidence run")
    parser.add_argument("--samples", type=int, required=True,
                        help="frozen CPU_ONLY finite sample count")
    parser.add_argument("--periods", type=int, required=True,
                        help="frozen SG period count for this capture profile")
    parser.add_argument("--period-samples", type=int, required=True,
                        help="frozen samples per SG period")
    args = parser.parse_args()
    root = args.evidence.resolve(strict=True)
    require(args.samples > 0 and args.periods > 0 and args.period_samples > 0,
            "sample and period limits must be positive")

    serial_log = root / "serial.stderr"
    warm_log = root / "warm.log"
    idle_log = root / "warm-idle.log"
    for path in (serial_log, warm_log, idle_log, root / "pid", root / "start-tick"):
        require(path.is_file(), f"missing evidence file: {path}")
    worker_pid = int((root / "pid").read_text(encoding="ascii").strip())
    start_tick = int((root / "start-tick").read_text(encoding="ascii").strip())
    require(worker_pid > 0 and start_tick > 0, "invalid worker pid/start-tick metadata")
    idle = check_idle(idle_log, worker_pid, start_tick)

    warm_lines = warm_log.read_text(encoding="utf-8", errors="replace").splitlines()
    model_loaded = marker_fields(warm_log, "ASR_WARM_MODEL_LOADED")
    require(warm_lines.count("ASR_ORT_CONFIG intra_op_threads=2 fixed_backend=0") == 1,
            "warm.log does not prove the fixed CPU_ONLY ORT execution mode")
    ready = marker_fields(warm_log, "ASR_WARM_READY")
    require(len(model_loaded) == 1 and len(ready) == 1,
            "warm.log must prove one successful ASR_WARM_MODEL_LOADED and one ASR_WARM_READY")
    require(model_loaded[0].get("status") == "success",
            "recognizer preload did not complete successfully")
    model_load_start = int(model_loaded[0].get("start_ns", "0"))
    model_load_end = int(model_loaded[0].get("end_ns", "0"))
    warm_ready_ns = parse_t_ns(ready[0], "ASR_WARM_READY")
    require(0 < model_load_start <= model_load_end <= warm_ready_ns,
            "ASR_WARM_MODEL_LOADED interval is invalid or ends after warm-ready")

    accepts = marker_fields(serial_log, "P8_SERIAL_START")
    require(len(accepts) == 2, f"expected exactly two accepted starts, got {len(accepts)}")
    sessions = {}
    for fields in accepts:
        session, request_id = fields.get("session", ""), fields.get("id", "")
        require(session in ("s1", "s2") and request_id,
                f"invalid P8_SERIAL_START identity: {fields}")
        require(session not in sessions, f"duplicate accepted start for {session}")
        sessions[session] = {"id": request_id, "accept_ns": parse_t_ns(fields, "P8_SERIAL_START")}
    require(set(sessions) == {"s1", "s2"}, "accepted sessions must be s1 and s2")
    require(warm_ready_ns < sessions["s1"]["accept_ns"] < sessions["s2"]["accept_ns"],
            "expected warm-ready, first start and subsequent start in order")

    session_marks = marker_fields(warm_log, "ASR_WARM_SESSION")
    stream_ready_marks = marker_fields(warm_log, "ASR_WARM_STREAM_READY")
    feed_marks = marker_fields(warm_log, "ASR_WARM_FEED")
    starts = [row for row in session_marks if "start_ns" in row]
    ends = [row for row in session_marks if "end_ns" in row]
    require(len(starts) == 2 and len(ends) == 2 and
            len(stream_ready_marks) == 2 and len(feed_marks) == 2,
            "warm.log must contain start/stream-ready/feed/end markers for both sessions")
    starts.sort(key=lambda row: int(row["start_ns"]))
    ends_by_seq = {row.get("stream_seq"): row for row in ends}
    ready_by_seq = {row.get("stream_seq"): row for row in stream_ready_marks}
    feed_by_stream = {row.get("stream"): row for row in feed_marks}
    require(len(ends_by_seq) == 2 and len(ready_by_seq) == 2 and len(feed_by_stream) == 2,
            "warm stream sequence markers are missing or duplicated")
    for index, session in enumerate(("s1", "s2")):
        created = starts[index]
        accepted = sessions[session]["accept_ns"]
        stream_id = created.get("stream_seq", "")
        require(stream_id and stream_id in ready_by_seq and stream_id in feed_by_stream and
                stream_id in ends_by_seq,
                f"{session}: missing fresh stream-ready/feed/end sequence {stream_id!r}")
        ready_mark = ready_by_seq[stream_id]
        fed = feed_by_stream[stream_id]
        ended = ends_by_seq[stream_id]
        created_ns = int(created["start_ns"])
        ready_ns = parse_t_ns(ready_mark, f"ASR_WARM_STREAM_READY {session}")
        fed_ns = parse_t_ns(fed, f"ASR_WARM_FEED {session}")
        ended_ns = int(ended.get("end_ns", "0"))
        require(accepted <= created_ns <= ready_ns <= fed_ns <= ended_ns,
                f"{session}: accepted/start/stream-ready/feed/end chronology is invalid")
        require(fed.get("samples", "0").isdecimal() and int(fed["samples"]) > 0,
                f"{session}: first-feed marker contains no input samples")
        require(ended.get("status") == "success", f"{session}: stream cleanup failed")
        sessions[session].update(stream_id=stream_id, stream_create_ns=created_ns,
                                 stream_ready_ns=ready_ns, first_feed_ns=fed_ns,
                                 stream_end_ns=ended_ns)

        gui_dir = root / "gui" / session
        for name in ("wire.jsonl", "gui-state.jsonl", "result.json"):
            require((gui_dir / name).is_file(), f"{session}: missing {gui_dir / name}")
        gui_states = read_jsonl(gui_dir / "gui-state.jsonl")
        gui_result = json.loads((gui_dir / "result.json").read_text(encoding="utf-8"))
        frames = decode_wire(gui_dir / "wire.jsonl")
        click_ns = gui_click_ns(gui_dir / "gui-state.jsonl", "start")
        host_tx = [(at, msg) for direction, at, msg in frames if direction == "tx" and
                   msg.get("op") == "start" and msg.get("id") == sessions[session]["id"]]
        replies = [(at, msg) for direction, at, msg in frames if direction == "rx" and
                   msg.get("type") == "reply" and msg.get("id") == sessions[session]["id"]]
        require(len(host_tx) == 1 and len(replies) == 1,
                f"{session}: expected one physical start request and its reply")
        ack_ns, reply = replies[0]
        require(reply.get("ok") is True and reply.get("session") == session,
                f"{session}: start reply did not accept the expected session")
        require(click_ns <= host_tx[0][0] <= ack_ns,
                f"{session}: host click/request/reply order is invalid")
        partials = [(at, msg) for direction, at, msg in frames if direction == "rx" and
                    msg.get("type") == "partial" and msg.get("session") == session and
                    isinstance(msg.get("text"), str) and msg["text"].strip()]
        finals = [(at, msg) for direction, at, msg in frames if direction == "rx" and
                  msg.get("type") == "final" and msg.get("session") == session]
        terminal = [(at, msg) for direction, at, msg in frames if direction == "rx" and
                    msg.get("type") == "state" and msg.get("session") == session and
                    msg.get("state") == "READY" and msg.get("outcome") == "COMPLETED"]
        require(partials and len(finals) == 1 and len(terminal) == 1,
                f"{session}: missing nonempty partial, unique final, or healthy terminal state")
        capture = root / "sessions" / session / "capture"
        warm_result = capture_result(capture, session, args.periods, args.period_samples,
                                     args.samples, require_live=True)
        require(warm_result["dma_start_t_ns"] >= ready_ns,
                f"{session}: DMA started before its isolated stream was ready")
        require(fed_ns >= warm_result["dma_start_t_ns"],
                f"{session}: input reached the new stream before kernel DMA START")
        first_partial_ns = min(at for at, _ in partials)
        final_ns = finals[0][0]
        require(reply.get("session") == finals[0][1].get("session") and
                finals[0][1].get("text") == warm_result["final_text"],
                f"{session}: GUI UART final differs from independent CPU_ONLY M4 final")
        require(any(isinstance(row.get("partial"), str) and row["partial"].strip()
                    for row in gui_states),
                f"{session}: GUI state evidence has no nonempty live partial")
        require(any(row.get("state") == "READY" and row.get("outcome") == "COMPLETED" and
                    row.get("final") == warm_result["final_text"]
                    for row in gui_states),
                f"{session}: GUI state evidence lacks the matching final and successful cleanup")
        require(gui_result.get("session") == session and
                gui_result.get("final_text") == warm_result["final_text"] and
                gui_result.get("status") == "PASS",
                f"{session}: result.json does not bind the successful session/final")
        require(final_ns <= terminal[0][0], f"{session}: completed state preceded final")
        require(ended_ns >= warm_result["dma_stop_t_ns"],
                f"{session}: runtime cleanup marker preceded DMA stop")
        require(warm_result["dma_start_t_ns"] >= accepted,
                f"{session}: kernel DMA START preceded accepted serial start")
        require(warm_result["period0_t_ns"] >= warm_result["dma_start_t_ns"],
                f"{session}: first DMA period preceded DMA START")
        board_accept_to_dma = warm_result["dma_start_t_ns"] - accepted
        board_accept_to_period = warm_result["period0_t_ns"] - accepted
        host_click_to_reply = ack_ns - click_ns
        warm_result["timing"] = {
            "board_accept_to_dma_start_ns": warm_result["dma_start_t_ns"] - accepted,
            "board_accept_to_first_period_seq0_ns": board_accept_to_period,
            "host_click_to_start_reply_ns": host_click_to_reply,
            "host_click_to_dma_start_bound_ns": {
                "minimum": board_accept_to_dma,
                "maximum": host_click_to_reply + board_accept_to_dma,
                "basis": "click precedes board accept, which precedes host reply; duration bounds only",
            },
            "host_click_to_first_period_seq0_bound_ns": {
                "minimum": board_accept_to_period,
                "maximum": host_click_to_reply + board_accept_to_period,
            },
            "host_click_to_first_nonempty_partial_ns": first_partial_ns - click_ns,
            "host_click_to_final_ns": final_ns - click_ns,
            "host_start_reply_ns": ack_ns,
            "host_click_ns": click_ns,
            "board_accept_t_ns": accepted,
            "board_dma_start_t_ns": warm_result["dma_start_t_ns"],
            "board_period0_t_ns": warm_result["period0_t_ns"],
            "clock_domains": "board and host values are reported separately; no cross-domain subtraction",
        }
        warm_result["cold_reference"] = check_cold_reference(root, session, warm_result, args.samples)
        sessions[session]["warm_capture"] = warm_result

    require(sessions["s1"]["stream_id"] != sessions["s2"]["stream_id"],
            "the two starts reused the same inference stream")
    require(sessions["s1"]["stream_end_ns"] < sessions["s2"]["accept_ns"],
            "the second start overlapped the first stream")
    first, second = (sessions[key]["warm_capture"] for key in ("s1", "s2"))
    require(first["pcm_sha256"] != second["pcm_sha256"] and first["final_text"] != second["final_text"],
            "the two stimuli must produce distinct captures and transcripts")
    result = {
        "status": "PASS", "issue": 15, "profile": "navigator_mic_finite",
        "runtime_mode": "CPU_ONLY", "worker_pid": worker_pid,
        "recognizer_create_count": 1,
        "model_load_start_t_ns": model_load_start, "model_load_end_t_ns": model_load_end,
        "warm_ready_t_ns": warm_ready_ns,
        "start_tick": start_tick, "idle_checks": idle, "sessions": sessions,
        "acceptance": {
            "one_preloaded_recognizer": True,
            "same_worker_for_both_starts": True,
            "new_empty_stream_per_start": True,
            "audio_feed_after_accept_only": True,
            "clean_final_and_cleanup_per_session": True,
        },
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (EvidenceError, OSError, KeyError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
