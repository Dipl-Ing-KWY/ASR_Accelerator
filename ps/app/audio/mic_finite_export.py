#!/usr/bin/env python3
"""Validate a finite PCM archive and export lossless PCM24 WAV evidence."""
import hashlib
import json
import os
import re
import struct
import sys
import zlib
from pathlib import Path

TOP_KEYS = set("schema profile deployable source_kind run_id mode epoch period_samples period_count sample_count valid_bits nominal_sample_rate_hz raw_sha256 raw_crc32 synthetic board".split())
BOARD_KEYS = set("archive_schema transport_pass cleanup_pass clock_pass known_signal hashes source_closed drained source_snapshot_valid clock_snapshot_valid error_mask source_count fifo_push_count drop_count axis_count axis_packets source_crc32 axis_crc32 callbacks all_dma_complete actual_bytes residue_bytes guards_ok stop_proofs safe dma_buffers descriptor_refs lease_refs context_refs executor_refs channel_refs clock_data".split())
CLOCK_KEYS = set("ref_hz window_cycles mclk_edges bclk_edges lrck_edges first_sample_ref last_sample_ref ref_sample_count first_lrck_count last_lrck_count mmcm_locked clock_fault".split())
PROVIDER = "62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b"
MAX64 = (1 << 64) - 1


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pairs_no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key: " + key)
        result[key] = value
    return result


def invalid_constant(value):
    raise ValueError("nonfinite JSON number: " + value)


def keys(obj, expected, label):
    require(type(obj) is dict and set(obj) == expected, label + " keys mismatch")


def integer(value, expected, label):
    require(type(value) is int and value == expected, label + " mismatch")


def u64(value, label, nonzero=False):
    require(type(value) is str and re.fullmatch(r"[0-9]+", value) is not None, label + " must be decimal string")
    # Avoid Python's configurable maximum-digit conversion and bound before int.
    canonical = value.lstrip("0") or "0"
    require(len(canonical) <= 20, label + " overflow")
    number = int(canonical)
    require(number <= MAX64 and (not nonzero or number != 0), label + " out of range")
    return number


def hex_value(value, length, label):
    require(type(value) is str and re.fullmatch(r"[0-9a-f]{%d}" % length, value) is not None, label + " invalid")


def true_value(value, label):
    require(value is True, label + " must be true")


def board_check(board, count, periods, raw_crc):
    keys(board, BOARD_KEYS, "board")
    require(board["archive_schema"] == "mic-finite-board-archive-v1", "board archive schema")
    for field in ("transport_pass", "cleanup_pass", "clock_pass", "source_closed", "drained", "source_snapshot_valid", "clock_snapshot_valid", "all_dma_complete", "guards_ok", "safe"):
        true_value(board[field], "board." + field)
    require(type(board["known_signal"]) is str and board["known_signal"] in ("NOT_RUN", "PASS", "FAIL"), "known_signal invalid")
    for field, expected in (("error_mask", 0), ("axis_packets", periods), ("callbacks", periods), ("stop_proofs", 31), ("dma_buffers", 0), ("descriptor_refs", 0), ("lease_refs", 0), ("context_refs", 0), ("executor_refs", 0), ("channel_refs", 0)):
        integer(board[field], expected, "board." + field)
    for field, expected in (("source_count", count), ("fifo_push_count", count), ("drop_count", 0), ("axis_count", count), ("actual_bytes", 4 * count), ("residue_bytes", 0)):
        require(u64(board[field], "board." + field) == expected, "board." + field + " mismatch")
    require(board["source_crc32"] == raw_crc and board["axis_crc32"] == raw_crc, "board CRC mismatch")
    hashes = board["hashes"]
    keys(hashes, {"profile", "bit", "bin", "dt", "module", "provider", "trace"}, "board.hashes")
    for field, value in hashes.items():
        hex_value(value, 64, "board.hashes." + field)
    require(hashes["provider"] == PROVIDER, "unexpected DMA provider")
    clock = board["clock_data"]
    keys(clock, CLOCK_KEYS, "board.clock_data")
    integer(clock["ref_hz"], 100000000, "ref_hz")
    integer(clock["window_cycles"], 100000000, "window_cycles")
    integer(clock["clock_fault"], 0, "clock_fault")
    true_value(clock["mmcm_locked"], "mmcm_locked")
    for field in ("mclk_edges", "bclk_edges", "lrck_edges"):
        require(type(clock[field]) is int and 0 < clock[field] <= 0xffffffff, field + " invalid")
    m, b, lr = (clock[x] for x in ("mclk_edges", "bclk_edges", "lrck_edges"))
    require(abs(m - 4*b) <= 5 and abs(b - 64*lr) <= 65, "clock ratio mismatch")
    first, last, seen, first_lr, last_lr = (u64(clock[x], x) for x in ("first_sample_ref", "last_sample_ref", "ref_sample_count", "first_lrck_count", "last_lrck_count"))
    require(seen == count and last > first and last_lr >= first_lr and last_lr - first_lr == count - 1, "clock sample evidence mismatch")
    fs = (count - 1) * 100000000 / (last - first)
    window_rate = lr * 100000000 / clock["window_cycles"]
    require(47760 <= fs <= 48240 and 47760 <= window_rate <= 48240, "clock rate outside limits")
    configured = (50000000 * 61) / (3 * 82.75 * 256)
    return {"sample_rate_hz": fs, "lrck_window_rate_hz": window_rate,
            "ppm_nominal": (fs / 48000 - 1) * 1e6,
            "ppm_configured": (fs / configured - 1) * 1e6,
            "reference_hz": 100000000}


def validate(evidence, raw):
    keys(evidence, TOP_KEYS, "evidence")
    require(evidence["schema"] == "mic-finite-evidence-v1" and evidence["profile"] == "m1-m5-mic-finite-test-v1", "schema/profile mismatch")
    require(evidence["deployable"] is False, "deployable must be false")
    kind = evidence["source_kind"]
    require(type(kind) is str and kind in ("synthetic", "board_mic"), "source kind invalid")
    require(type(evidence["run_id"]) is str and re.fullmatch(r"[A-Za-z0-9_]{8,32}", evidence["run_id"]) is not None, "run_id invalid")
    mode = evidence["mode"]
    require(type(mode) is str and mode in ("short", "long"), "mode invalid")
    epoch = u64(evidence["epoch"], "epoch", True)
    periods = 2 if mode == "short" else 64
    count = periods * 4096
    for field, expected in (("period_samples", 4096), ("period_count", periods), ("sample_count", count), ("valid_bits", 24), ("nominal_sample_rate_hz", 48000)):
        integer(evidence[field], expected, field)
    require(len(raw) == count * 4, "PCM length mismatch")
    for i in range(0, len(raw), 4):
        require(raw[i+3] == (255 if raw[i+2] & 128 else 0), "PCM sign extension invalid")
    sha = hashlib.sha256(raw).hexdigest()
    crc = "%08x" % (zlib.crc32(raw) & 0xffffffff)
    hex_value(evidence["raw_sha256"], 64, "raw_sha256")
    hex_value(evidence["raw_crc32"], 8, "raw_crc32")
    require(evidence["raw_sha256"] == sha and evidence["raw_crc32"] == crc, "raw hash/CRC mismatch")
    if kind == "synthetic":
        require(evidence["board"] is None, "synthetic board must be null")
        synthetic = evidence["synthetic"]
        keys(synthetic, {"generator_sha256", "case_id"}, "synthetic")
        hex_value(synthetic["generator_sha256"], 64, "generator_sha256")
        require(type(synthetic["case_id"]) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", synthetic["case_id"]) is not None, "case_id invalid")
        derived = None
    else:
        require(evidence["synthetic"] is None, "board synthetic must be null")
        derived = board_check(evidence["board"], count, periods, crc)
    evidence["epoch"] = str(epoch)
    return count, epoch, sha, crc, derived


def main(args):
    require(len(args) == 4, "usage: mic_finite_export.py <input.pcm32le> <evidence.json> <output-dir>")
    with open(args[2], "r", encoding="utf-8") as f:
        evidence = json.load(f, object_pairs_hook=pairs_no_duplicates, parse_constant=invalid_constant)
    with open(args[1], "rb") as f:
        raw = f.read(4 * 4096 * 64 + 1)
    count, epoch, sha, crc, derived = validate(evidence, raw)
    packed = bytearray(3 * count)
    for i in range(count):
        packed[3*i:3*i+3] = raw[4*i:4*i+3]
        require(raw[4*i+3] == (255 if packed[3*i+2] & 128 else 0), "WAV roundtrip failed")
    wav = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(packed), b"WAVE", b"fmt ", 16, 1, 1, 48000, 144000, 3, 24, b"data", len(packed)) + packed
    manifest = {"schema": "mic-finite-export-v1", "deployable": False, "evidence": evidence,
        "raw": {"file": "capture.pcm32le", "bytes": len(raw), "sha256": sha, "crc32": crc},
        "wav": {"file": "capture.wav", "bytes": len(wav), "sha256": hashlib.sha256(wav).hexdigest(), "encoding": "PCM24LE", "channels": 1, "sample_rate_hz": 48000, "bits_per_sample": 24, "block_align": 3, "data_bytes": len(packed)},
        "clock_derived": derived,
        "validation": {"pcm_sign_extension": True, "wav_roundtrip": True, "hardware_evidence": "NOT_RUN" if derived is None else "ARCHIVED_MANIFEST"}}
    document = (json.dumps(manifest, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")
    out = Path(args[3])
    out.mkdir()  # Atomic, exclusive ownership; never use an existing directory.
    created = []

    def cleanup_uncommitted():
        for path in reversed(created):
            try:
                path.unlink()
            except OSError:
                pass
        try:
            out.rmdir()
        except OSError:
            pass

    try:
        for name, data in (("capture.pcm32le", raw), ("capture.wav", wav)):
            path = out / name
            with open(path, "xb") as f:
                created.append(path)
                require(f.write(data) == len(data), "short output write")
        # Read the closed files back before publishing the completion marker.
        require((out / "capture.pcm32le").read_bytes() == raw, "raw readback mismatch")
        require((out / "capture.wav").read_bytes() == wav, "WAV readback mismatch")
        path = out / ".capture.json.tmp"
        with open(path, "xb") as f:
            created.append(path)
            require(f.write(document) == len(document), "short manifest write")
    except BaseException:
        cleanup_uncommitted()
        raise
    # Keep the irreversible publication outside the broad preparation handler.
    try:
        os.link(out / ".capture.json.tmp", out / "capture.json")
    except OSError:
        cleanup_uncommitted()
        raise
    # The final link is the commit point. Housekeeping failure after it must
    # never turn a published archive into a failed or partially removed one.
    try:
        os.unlink(out / ".capture.json.tmp")
    except OSError as exc:
        try:
            print("mic_finite_export: warning: temporary file cleanup failed: %s" % exc, file=sys.stderr)
        except OSError:
            pass
    print("PASS: MIC_FINITE_EXPORT source=%s epoch=%d input_samples=%d raw_bytes=%d wav_bytes=%d" % (evidence["source_kind"], epoch, count, len(raw), len(wav)))


if __name__ == "__main__":
    try:
        main(sys.argv)
    except (OSError, ValueError, TypeError, OverflowError, RecursionError) as exc:
        print("mic_finite_export: %s" % exc, file=sys.stderr)
        sys.exit(1)
