#!/usr/bin/env python3
"""Controlled M4-like finite child for the serial runtime PTY verifier."""

import argparse
import json
import os
import sys
import time
from pathlib import Path


def record(path, event, **fields):
    with Path(path).open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"event": event, **fields}, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gate-dir", required=True)
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--mode", choices=("success", "exit-failure", "missing-final",
                                           "bad-watermark"), default="success")
    parser.add_argument("--label-prefix", required=True)
    args = parser.parse_args()

    gate_dir = Path(args.gate_dir)
    gate_dir.mkdir(parents=True, exist_ok=True)
    pid = os.getpid()
    existing = Path(args.evidence)
    start_count = 0
    if existing.exists():
        start_count = sum(1 for line in existing.read_text(encoding="utf-8").splitlines()
                          if json.loads(line).get("event") == "start")
    label = f"{args.label_prefix}{start_count + 1}"
    record(args.evidence, "start", label=label, pid=pid)
    print(f"fake-child-diagnostic label={label} pid={pid}", file=sys.stderr, flush=True)
    print(f"root@fake-target:~# session={label}", file=sys.stderr, flush=True)
    print(json.dumps({"type": "partial", "text": "受控预览", "epoch": 1,
                      "generation": 1, "chunk": 1, "samples": 8000,
                      "last_sample_index": 7999, "monotonic_us": 500000},
                     ensure_ascii=False), flush=True)

    finite_gate = gate_dir / f"finite-{label}"
    while not finite_gate.exists():
        time.sleep(0.01)
    if args.mode != "missing-final":
        samples = 15999 if args.mode == "bad-watermark" else 16000
        print(json.dumps({"type": "final", "text": "独立有限会话。", "epoch": 1,
                          "generation": 1, "chunk": 2, "samples": samples,
                          "last_sample_index": samples - 1, "monotonic_us": 1000000},
                         ensure_ascii=False), flush=True)

    gate = gate_dir / f"release-{label}"
    while not gate.exists():
        time.sleep(0.01)

    record(args.evidence, "cleanup", label=label, pid=pid)
    print(f"fake-cleanup-complete label={label} pid={pid}", file=sys.stderr, flush=True)
    exit_gate = gate_dir / f"exit-{label}"
    while not exit_gate.exists():
        time.sleep(0.01)
    record(args.evidence, "exit", label=label, pid=pid,
           status=7 if args.mode == "exit-failure" else 0)
    return 7 if args.mode == "exit-failure" else 0


if __name__ == "__main__":
    raise SystemExit(main())
