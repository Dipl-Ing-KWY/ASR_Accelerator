"""Independent P9-T01 acceptance helpers; no production tokenizer/model code."""

from __future__ import annotations

import json
import math
import struct
import unicodedata
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any


SPEC_COMMIT = "68fedf9817bde693e6ac3b7ded8fa589ce3e2e50"
MAX_REQUEST_BYTES = 1024
MAX_REQUEST_SCALARS = 200
MAX_SEGMENT_SCALARS = 40
MAX_SEGMENT_IDS = 256


class OracleFailure(AssertionError):
    pass


@dataclass(frozen=True)
class TextCheck:
    accepted: bool
    error: str | None
    byte_count: int
    scalar_count: int | None


def check_request_bytes(raw: bytes) -> TextCheck:
    """Check the wire bytes independently using strict UTF-8 and Unicode scalars."""
    if len(raw) > MAX_REQUEST_BYTES:
        return TextCheck(False, "TEXT_TOO_LARGE", len(raw), None)
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return TextCheck(False, "INVALID_TEXT", len(raw), None)
    if not text:
        return TextCheck(False, "INVALID_TEXT", len(raw), 0)
    if any(unicodedata.category(ch) == "Cc" for ch in text):
        return TextCheck(False, "INVALID_TEXT", len(raw), len(text))
    if len(text) > MAX_REQUEST_SCALARS:
        return TextCheck(False, "TEXT_TOO_LARGE", len(raw), len(text))
    return TextCheck(True, None, len(raw), len(text))


def _ids_in_segment(value: Any) -> int:
    """Count integer IDs in a flat or nested JSON token_ids list."""
    if not isinstance(value, list):
        raise OracleFailure("token_ids must be a JSON array")
    count = 0
    stack = list(value)
    while stack:
        item = stack.pop()
        if isinstance(item, bool):
            raise OracleFailure("boolean is not a token ID")
        if isinstance(item, int):
            count += 1
        elif isinstance(item, list):
            stack.extend(item)
        else:
            raise OracleFailure("token_ids must contain only integer IDs or nested arrays")
    return count


def validate_plan_event(event: dict[str, Any], request_raw: bytes) -> dict[str, Any]:
    """Check the frontend's complete preflight plan against independent bounds."""
    request = check_request_bytes(request_raw)
    if not request.accepted:
        raise OracleFailure(f"invalid request unexpectedly reached plan: {request.error}")
    if event.get("event") != "plan":
        raise OracleFailure("first successful JSONL event must be event=plan")
    segments = event.get("segments")
    if not isinstance(segments, list) or not segments:
        raise OracleFailure("plan must contain a non-empty segments array")
    original_parts: list[str] = []
    for expected_sequence, segment in enumerate(segments):
        if not isinstance(segment, dict):
            raise OracleFailure(f"segment {expected_sequence} must be an object")
        if segment.get("sequence") != expected_sequence:
            raise OracleFailure("plan segment sequence must start at zero and be contiguous")
        for field in ("text", "normalized_text"):
            value = segment.get(field)
            if not isinstance(value, str) or not value:
                raise OracleFailure(f"segment {expected_sequence} has missing/empty {field}")
            if any(unicodedata.category(ch) == "Cc" for ch in value):
                raise OracleFailure(f"segment {expected_sequence} contains a control character")
        original_parts.append(segment["text"])
        if len(segment["text"]) > MAX_SEGMENT_SCALARS:
            raise OracleFailure(f"segment {expected_sequence} exceeds 40 original Unicode scalars")
        if len(segment["normalized_text"]) > MAX_SEGMENT_SCALARS:
            raise OracleFailure(f"segment {expected_sequence} exceeds 40 normalized Unicode scalars")
        if "token_ids" not in segment:
            raise OracleFailure(f"segment {expected_sequence} has no actual frontend token_ids")
        count = _ids_in_segment(segment["token_ids"])
        if count > MAX_SEGMENT_IDS:
            raise OracleFailure(f"segment {expected_sequence} has {count} IDs, limit is 256")
    if "".join(original_parts) != request_raw.decode("utf-8", errors="strict"):
        raise OracleFailure("plan segment text does not preserve the full request in order")
    return {"segment_count": len(segments), "request_scalars": request.scalar_count}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise OracleFailure(f"invalid JSONL line {line_number}: {exc}") from exc
        if not isinstance(event, dict):
            raise OracleFailure(f"JSONL line {line_number} is not an object")
        events.append(event)
    return events


def validate_success_run(events: list[dict[str, Any]], request_raw: bytes, output_dir: Path) -> dict[str, Any]:
    if not events or events[0].get("event") != "plan":
        raise OracleFailure("successful run must emit plan first")
    plan = events[0]
    plan_stats = validate_plan_event(plan, request_raw)
    segments = plan["segments"]
    segment_events = [event for event in events if event.get("event") == "segment"]
    finals = [event for event in events if event.get("event") == "final"]
    errors = [event for event in events if event.get("event") == "error"]
    if errors or len(finals) != 1:
        raise OracleFailure("successful run must have exactly one final and no error")
    if events[-1] is not finals[0] or events[1:-1] != segment_events:
        raise OracleFailure("JSONL order must be plan, ordered segment events, then final")
    if len(segment_events) != len(segments):
        raise OracleFailure("one segment event is required per planned segment")
    if [e.get("sequence") for e in segment_events] != list(range(len(segments))):
        raise OracleFailure("segment event order must match the complete plan")
    wav_reports = []
    for event in segment_events:
        expected_name = f"segment-{event['sequence']:03d}.wav"
        if event.get("filename") != expected_name:
            raise OracleFailure(f"unexpected segment filename {event.get('filename')!r}")
        wav_path = output_dir / expected_name
        if not wav_path.is_file():
            raise OracleFailure(f"missing WAV: {wav_path}")
        expected_rate = event.get("sample_rate")
        wav_info = inspect_wav(wav_path, expected_rate=expected_rate)
        if event.get("frames") != wav_info["frames"]:
            raise OracleFailure(f"segment {event['sequence']} frame metadata disagrees with WAV")
        duration = 1000.0 * wav_info["frames"] / wav_info["sample_rate"]
        if not math.isclose(float(event.get("duration_ms", math.nan)), duration, rel_tol=1e-4, abs_tol=1.0):
            raise OracleFailure(f"segment {event['sequence']} duration metadata disagrees with WAV")
        if not math.isfinite(float(event.get("generation_ms", math.nan))) or float(event["generation_ms"]) < 0:
            raise OracleFailure(f"segment {event['sequence']} has invalid generation_ms")
        wav_reports.append({"path": str(wav_path), **wav_info})
    expected_names = {Path(row["path"]).name for row in wav_reports}
    if {p.name for p in output_dir.iterdir()} != expected_names:
        raise OracleFailure("output directory contains extra or missing files")
    if finals[0].get("published_segments") != len(segments):
        raise OracleFailure("final published_segments disagrees with the complete plan")
    if finals[0].get("generate_calls") != len(segments):
        raise OracleFailure("final generate_calls disagrees with the complete plan")
    return {**plan_stats, "wav": wav_reports, "final": finals[0]}


def inspect_wav(path: Path, expected_rate: int | None = None) -> dict[str, Any]:
    """Validate mono WAV shape and decoded sample bounds without trusting event metadata."""
    try:
        with wave.open(str(path), "rb") as wav:
            channels = wav.getnchannels()
            rate = wav.getframerate()
            frames = wav.getnframes()
            width = wav.getsampwidth()
            compression = wav.getcomptype()
            payload = wav.readframes(frames)
    except (wave.Error, EOFError) as exc:
        raise OracleFailure(f"invalid/unreadable WAV {path}: {exc}") from exc
    if channels != 1:
        raise OracleFailure(f"WAV must be mono, got {channels} channels")
    if rate <= 0 or (expected_rate is not None and rate != expected_rate):
        raise OracleFailure(f"WAV sample rate {rate} does not match expected {expected_rate}")
    if frames <= 0:
        raise OracleFailure("WAV must contain at least one frame")
    if compression != "NONE":
        raise OracleFailure(f"unsupported compressed WAV type {compression}")
    if len(payload) != frames * width:
        raise OracleFailure("WAV payload length is inconsistent with frame count")
    if width == 1:
        samples = [(value - 128) / 128.0 for value in payload]
    elif width == 2:
        samples = [value / 32768.0 for (value,) in struct.iter_unpack("<h", payload)]
    elif width == 3:
        samples = []
        for offset in range(0, len(payload), 3):
            raw = int.from_bytes(payload[offset:offset + 3], "little", signed=False)
            if raw & 0x800000:
                raw -= 1 << 24
            samples.append(raw / float(1 << 23))
    elif width == 4:
        # Standard wave module reports IEEE float WAV as width=4 too; inspect format tag.
        format_tag = _wav_format_tag(path)
        if format_tag == 3:
            samples = [value for (value,) in struct.iter_unpack("<f", payload)]
        elif format_tag == 1:
            samples = [value / float(1 << 31) for (value,) in struct.iter_unpack("<i", payload)]
        else:
            raise OracleFailure(f"unsupported 32-bit WAV format tag {format_tag}")
    else:
        raise OracleFailure(f"unsupported WAV sample width: {width * 8} bits")
    if any(not math.isfinite(value) or value < -1.0 or value > 1.0 for value in samples):
        raise OracleFailure("WAV contains a non-finite or out-of-range sample")
    return {"sample_rate": rate, "channels": channels, "frames": frames, "sample_width_bytes": width}


def _wav_format_tag(path: Path) -> int:
    data = path.read_bytes()
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise OracleFailure("not a RIFF/WAVE file")
    offset = 12
    while offset + 8 <= len(data):
        chunk_id = data[offset:offset + 4]
        size = struct.unpack_from("<I", data, offset + 4)[0]
        start = offset + 8
        if chunk_id == b"fmt " and size >= 2:
            return struct.unpack_from("<H", data, start)[0]
        offset = start + size + (size & 1)
    raise OracleFailure("WAV fmt chunk is missing")


def validate_rejection(
    events: list[dict[str, Any]],
    output_dir: Path,
    expected_code: str,
    *,
    onnx_run_delta: int | None,
    generate_is_only_run_entry: bool = False,
) -> None:
    errors = [event for event in events if event.get("event") == "error"]
    if len(errors) != 1 or errors[0].get("code") != expected_code:
        raise OracleFailure(f"expected exactly one {expected_code} error event")
    generate_calls = errors[0].get("generate_calls")
    if not isinstance(generate_calls, int) or isinstance(generate_calls, bool):
        raise OracleFailure("error event must include the request-scoped generate_calls counter")
    if generate_calls != 0:
        raise OracleFailure(f"rejected request made {generate_calls} Generate call(s)")
    if any(event.get("event") in {"plan", "segment", "final"} for event in events):
        raise OracleFailure("rejected request emitted a plan, segment, or final event")
    if output_dir.exists():
        raise OracleFailure("rejected request created an output directory")
    if onnx_run_delta is not None and onnx_run_delta != 0:
        raise OracleFailure(f"rejected request caused {onnx_run_delta} ONNX Run call(s)")
    if onnx_run_delta is None and not generate_is_only_run_entry:
        raise OracleFailure("no-ONNX claim requires a Run counter or audited proof that Generate is the only Run entry")

