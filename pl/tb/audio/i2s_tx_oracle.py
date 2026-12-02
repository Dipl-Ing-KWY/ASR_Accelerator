"""Independent reference for the frozen i2s_tx_serializer leaf contract.

This module deliberately knows nothing about RTL implementation internals. It
starts from logical signed samples / frame_last and reconstructs words from
captured BCLK rising-edge pin values.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Sequence


CONTRACT_ID = "i2s_tx_serializer_v1"
SLOT_BITS = 32
VALID_BITS = 16
SLOTS_PER_FRAME = 2
I2S_DELAY_SAMPLES = 1
LEFT_LRCK = 0
RIGHT_LRCK = 1


class OracleFailure(AssertionError):
    pass


def _bit(value: Any) -> bool:
    if isinstance(value, str):
        try:
            return int(value, 0) != 0
        except ValueError as exc:
            raise OracleFailure(f"expected 0/1 trace field, got {value!r}") from exc
    return bool(value)


@dataclass(frozen=True)
class LogicalFrame:
    seq: int
    left: int
    right: int
    last: bool = False

    @property
    def frame_data(self) -> int:
        """Frozen leaf packing: low 16 bits left, high 16 bits right."""
        return ((self.right & 0xFFFF) << 16) | (self.left & 0xFFFF)


@dataclass(frozen=True)
class PinSample:
    index: int
    lrck: int
    sd: int


def signed16(value: int) -> int:
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def unpack_frame_data(frame_data: int, seq: int = 0, last: bool = False) -> LogicalFrame:
    if frame_data < 0 or frame_data > 0xFFFFFFFF:
        raise OracleFailure(f"frame_data outside uint32 range: {frame_data}")
    return LogicalFrame(
        seq=seq,
        left=signed16(frame_data & 0xFFFF),
        right=signed16((frame_data >> 16) & 0xFFFF),
        last=last,
    )


def sample_word_bits(sample: int) -> list[int]:
    if sample < -32768 or sample > 32767:
        raise OracleFailure(f"sample outside signed 16-bit range: {sample}")
    two_complement = sample & 0xFFFF
    return [0] * I2S_DELAY_SAMPLES + [
        (two_complement >> bit) & 1 for bit in range(15, -1, -1)
    ] + [0] * (SLOT_BITS - I2S_DELAY_SAMPLES - VALID_BITS)


def encode_frame_rising_samples(frame: LogicalFrame, start_index: int = 0) -> list[PinSample]:
    result: list[PinSample] = []
    for lrck, sample in ((LEFT_LRCK, frame.left), (RIGHT_LRCK, frame.right)):
        for bit in sample_word_bits(sample):
            result.append(PinSample(len(result) + start_index, lrck, bit))
    return result


def encode_frames(frames: Sequence[LogicalFrame], start_index: int = 0) -> list[PinSample]:
    samples: list[PinSample] = []
    for frame in frames:
        if frame.seq != len(samples) // (SLOTS_PER_FRAME * SLOT_BITS):
            raise OracleFailure("logical frame sequence must be contiguous from zero")
        samples.extend(encode_frame_rising_samples(frame, start_index + len(samples)))
    return samples


def _decode_slot(samples: Sequence[PinSample], expected_lrck: int, frame_index: int) -> int:
    if len(samples) != SLOT_BITS:
        raise OracleFailure(f"frame {frame_index}: slot must contain exactly {SLOT_BITS} rising samples")
    if any(sample.lrck != expected_lrck for sample in samples):
        raise OracleFailure(f"frame {frame_index}: LRCK slot polarity/order is wrong")
    if any(sample.sd not in (0, 1) for sample in samples):
        raise OracleFailure(f"frame {frame_index}: SD is not binary")
    if samples[0].sd != 0:
        raise OracleFailure(f"frame {frame_index}: I2S one-bit delay cell is not zero")
    data = samples[I2S_DELAY_SAMPLES:I2S_DELAY_SAMPLES + VALID_BITS]
    value = 0
    for bit in data:
        value = (value << 1) | bit.sd
    padding = samples[I2S_DELAY_SAMPLES + VALID_BITS:]
    if any(sample.sd != 0 for sample in padding):
        raise OracleFailure(f"frame {frame_index}: nonzero slot pad leaked onto SD")
    return signed16(value)


def decode_rising_samples(samples: Sequence[PinSample]) -> list[LogicalFrame]:
    frame_width = SLOTS_PER_FRAME * SLOT_BITS
    if not samples or len(samples) % frame_width:
        raise OracleFailure(f"captured serial samples must be a non-empty multiple of {frame_width}")
    result: list[LogicalFrame] = []
    for frame_index, base in enumerate(range(0, len(samples), frame_width)):
        block = samples[base:base + frame_width]
        left = _decode_slot(block[:SLOT_BITS], LEFT_LRCK, frame_index)
        right = _decode_slot(block[SLOT_BITS:], RIGHT_LRCK, frame_index)
        result.append(LogicalFrame(frame_index, left, right))
    return result


def validate_serial_frames(observed: Sequence[PinSample], expected: Sequence[LogicalFrame]) -> None:
    decoded = decode_rising_samples(observed)
    expected_pairs = [(frame.left, frame.right) for frame in expected]
    decoded_pairs = [(frame.left, frame.right) for frame in decoded]
    if decoded_pairs != expected_pairs:
        for index, (want, got) in enumerate(zip(expected_pairs, decoded_pairs)):
            if want != got:
                raise OracleFailure(f"frame {index}: expected {want}, decoded {got}")
        raise OracleFailure(f"frame count mismatch: expected {len(expected_pairs)}, decoded {len(decoded_pairs)}")


def rising_samples_from_trace(rows: Iterable[dict[str, Any]], *, active_only: bool = True) -> list[PinSample]:
    samples: list[PinSample] = []
    for row in rows:
        if row.get("edge_type") != "rising":
            continue
        if active_only and not _bit(row.get("capture_active", 0)):
            continue
        samples.append(PinSample(len(samples), int(row["lrck"]), int(row["sd"])))
    return samples


def validate_drain_trace(
    rows: Sequence[dict[str, Any]],
    expected: Sequence[LogicalFrame],
    *,
    terminal: str,
) -> dict[str, Any]:
    """Check serial payload plus independent sent/done/stopped/fault edge timing.

    The terminal transition is frozen at the next left-boundary tick after the
    final full right slot. Thus N frames contribute 64*N payload samples and
    control completion is observed at rising sample index 64*N.
    """
    if not expected:
        raise OracleFailure("leaf drain fixture must contain at least one frame")
    width = SLOTS_PER_FRAME * SLOT_BITS
    payload_count = len(expected) * width
    active_rows = [row for row in rows if row.get("edge_type") == "rising" and _bit(row.get("capture_active", 0))]
    if len(active_rows) != payload_count + 1:
        raise OracleFailure(
            f"expected {payload_count} serial samples plus one drain-boundary sample; got {len(active_rows)}"
        )
    serial = rising_samples_from_trace(active_rows[:payload_count], active_only=False)
    validate_serial_frames(serial, expected)

    terminal_edges = [i for i, row in enumerate(active_rows) if _bit(row.get(terminal, 0))]
    if terminal == "done":
        if terminal_edges != [payload_count]:
            raise OracleFailure(f"done must assert exactly at next-left boundary {payload_count}; got {terminal_edges}")
    elif terminal in ("stopped", "fault"):
        if terminal_edges != [payload_count]:
            raise OracleFailure(f"{terminal} must assert at next-left boundary {payload_count}; got {terminal_edges}")
        other = "done" if terminal == "stopped" else "stopped"
        if any(_bit(row.get(other, 0)) for row in active_rows):
            raise OracleFailure(f"{other} must not assert in {terminal} scenario")
    else:
        raise OracleFailure(f"unknown terminal class: {terminal}")

    final = active_rows[-1]
    if int(final["lrck"]) != LEFT_LRCK or int(final["sd"]) != 0:
        raise OracleFailure("post-drain boundary must return to left slot with zero delay/idle data")
    if int(final["sent"]) != len(expected):
        raise OracleFailure(f"sent must equal complete frames {len(expected)}, got {final['sent']}")
    for frame_number in range(1, len(expected) + 1):
        edge = frame_number * width
        if int(active_rows[edge]["sent"]) != frame_number:
            raise OracleFailure(f"sent must increment at next left boundary edge {edge}")
    return {
        "payload_rising_samples": payload_count,
        "terminal_rising_index": payload_count,
        "complete_frames": len(expected),
        "terminal": terminal,
    }


def validate_axi_stability(transactions: Sequence[dict[str, Any]]) -> int:
    """Require VALID/payload/last to remain stable after each stalled cycle."""
    stalls = 0
    for previous, current in zip(transactions, transactions[1:]):
        if int(previous["valid"]) and not int(previous["ready"]):
            stalls += 1
            for key in ("valid", "frame_data", "frame_last"):
                if current[key] != previous[key]:
                    raise OracleFailure(f"AXIS source changed {key} while prior beat was stalled")
    return stalls


def validate_accepted_frames(transactions: Sequence[dict[str, Any]], expected: Sequence[LogicalFrame]) -> None:
    accepted = [row for row in transactions if int(row["valid"]) and int(row["ready"])]
    actual = [
        (int(value, 16) if isinstance((value := row["frame_data"]), str) else int(value),
         bool(int(row["frame_last"])))
        for row in accepted
    ]
    wanted = [(frame.frame_data, frame.last) for frame in expected]
    if actual != wanted:
        raise OracleFailure(f"accepted frame sequence differs; expected {wanted}, got {actual}")


def validate_event_count(edges: Sequence[int], *, expected: int, label: str) -> None:
    if len(edges) != expected:
        raise OracleFailure(f"{label} event count must be {expected}, got {len(edges)}")
    if any(a >= b for a, b in zip(edges, edges[1:])):
        raise OracleFailure(f"{label} events are not strictly ordered")

