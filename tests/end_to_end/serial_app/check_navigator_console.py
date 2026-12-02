#!/usr/bin/env python3
"""Independently compare PC UART bytes, board stdout and same-PCM replay."""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "dma/board"))
from check_p6_001_mic_live import check_ingest, check_kernel, check_stdout


PERIODS = 224
PERIOD_SAMPLES = 4096
STREAM_FIELDS = ("type", "epoch", "generation", "chunk", "samples", "last_sample_index", "text")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def irq_count(path, hardware_irq):
    pattern = rf"^\s*\d+:\s+((?:\d+\s+)+)GIC-0\s+{hardware_irq}\s"
    match = re.search(pattern, path.read_text(), re.MULTILINE)
    check(match is not None, f"IRQ {hardware_irq} absent in {path}")
    return sum(int(value) for value in match.group(1).split())


def stream(data):
    return [json.loads(line.decode("utf-8")) for line in data.split(b"\n") if line.startswith(b"{")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("pc", type=Path)
    parser.add_argument("--boot-id", required=True)
    args = parser.parse_args()
    board = args.board
    check((board / "boot-id").read_text().strip() == args.boot_id, "board reset after preflight")
    check((board / "adapter.exit").read_text().strip() == "0", "live recognizer did not exit cleanly")
    check((board / "replay-input.log").read_text().strip().endswith("capture.pcm32le: OK"),
          "board did not verify replay PCM SHA-256")
    config = "ASR_ORT_CONFIG intra_op_threads=2 fixed_backend=0"
    for name in ("recognizer.log", "replay-recognizer.log"):
        check(config in (board / name).read_text(encoding="utf-8").splitlines(), f"wrong mode: {name}")

    capture = check_kernel(board / "kernel.log", PERIODS, PERIOD_SAMPLES)
    ingested, samples, eof = check_ingest(board / "ingest.log", capture, PERIODS, PERIOD_SAMPLES)
    partials, live_nonempty, changes = check_stdout(
        board / "results.jsonl", capture, ingested, samples, eof, True)
    live = stream((board / "results.jsonl").read_bytes())
    replay = stream((board / "replay.jsonl").read_bytes())
    pc = stream((args.pc / "console.bin").read_bytes())
    check(pc == live, "UART frames differ from board tee stdout")
    check([tuple(row[key] for key in STREAM_FIELDS) for row in live] ==
          [tuple(row[key] for key in STREAM_FIELDS) for row in replay],
          "same-PCM replay differs in a text event or sample boundary")
    final = live[-1]
    check(final["text"].strip(), "captured final is empty")
    check((args.pc / "received-final.txt").read_bytes() == final["text"].encode("utf-8"),
          "PC saved final differs from UART and board UTF-8 bytes")
    irqs = {irq: irq_count(board / "irq-after.txt", irq) - irq_count(board / "irq-before.txt", irq)
            for irq in (61, 62, 64)}
    check(irqs == {61: 0, 62: 0, 64: PERIODS}, f"unexpected HP0/HP1 IRQ deltas: {irqs}")
    print(json.dumps({"status": "PASS", "phase": "console_demo", "mode": "CPU_ONLY",
                      "pcm_sha256": (board / "pcm.sha256").read_text().split()[0],
                      "audio_samples_48khz": PERIODS * PERIOD_SAMPLES, "asr_samples_16khz": samples,
                      "irq_delta": irqs, "partial_count": partials, "live_nonempty": live_nonempty,
                      "live_partial_changes": changes, "final_count": 1, "final_text": final["text"]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
