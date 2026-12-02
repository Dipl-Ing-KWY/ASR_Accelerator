#!/usr/bin/env python3
"""Check PC protocol evidence against the board's real M4 and DMA records."""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "dma/board"))
from check_p6_001_mic_live import check_ingest, check_kernel, check_stdout
from check_navigator_console import irq_count


def require(condition, note):
    if not condition:
        raise ValueError(note)


def transcript(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def wire(path, direction):
    events = []
    for item in transcript(path / "wire.jsonl"):
        if item["direction"] != direction:
            continue
        raw = bytes.fromhex(item["bytes_hex"])
        if raw.startswith(b"{"):
            events.append(json.loads(raw))
    return events


def validated_capture(capture, boot_id, require_live_text=True):
    require((capture / "boot-id").read_text().strip() == boot_id, "board boot identity changed")
    require((capture / "adapter.exit").read_text().strip() == "0", "M4 child exit was not clean")
    require("ASR_ORT_CONFIG intra_op_threads=2 fixed_backend=0" in
            (capture / "recognizer.log").read_text().splitlines(), "incorrect ORT execution mode")
    hardware = check_kernel(capture / "kernel.log", 224, 4096)
    chunks, samples, eof = check_ingest(capture / "ingest.log", hardware, 224, 4096)
    result = check_stdout(capture / "results.jsonl", hardware, chunks, samples, eof, require_live_text)
    physical = irq_count(capture / "irq-after.txt", 64) - irq_count(capture / "irq-before.txt", 64)
    require(physical == 224 and samples == 305835, "incomplete DMA or input window")
    last = transcript(capture / "results.jsonl")[-1]
    return {"source_final": last["text"], "window_samples": samples, "hp1_irq_delta": physical,
            "m4_partials": result[0], "live_nonempty": result[1], "text_changes": result[2],
            "pcm_sha256": (capture / "pcm.sha256").read_text().split()[0]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("board", type=Path)
    parser.add_argument("--boot-id", required=True)
    parser.add_argument("--disconnect-run", default="pc-disconnect")
    parser.add_argument("--unplug-log", default="unplug-board-live.log")
    args = parser.parse_args()
    board = args.board
    stderr = (board / "serial.stderr").read_text()
    sessions = re.findall(r'^finite source ended: session=(s\d+) child_status=0 final=1 outcome="COMPLETED"',
                          stderr, re.MULTILINE)
    paths = re.findall(r"Navigator finite microphone evidence: (\S+)",
                       (board / "helper.stderr").read_text())
    host = (args.raw / f"{args.disconnect_run}.log").read_text()
    reconnect = re.search(r'^P8_RECONNECT_NO_RESTART session=(s\d+)', host, re.MULTILINE)
    require(reconnect is not None, "host did not report a successful reconnect")
    last_session = reconnect.group(1)
    require(len(sessions) >= 3 and sessions[-1] == last_session and len(paths) == len(sessions) and
            sessions == [f"s{n}" for n in range(1, len(sessions) + 1)],
            "unexpected session or helper launch count")
    require(len(list((board / "runs").glob("session.*"))) == len(sessions), "unexpected recording on the board")
    evidence = {}
    for session, remote in zip(sessions, paths):
        relative = Path(remote).parts[-2:]
        evidence[session] = validated_capture(board / "runs" / Path(*relative), args.boot_id,
                                              require_live_text=session in sessions[:2])

    connected = args.raw / "pc-rounds"
    received = wire(connected, "rx")
    sent = wire(connected, "tx")
    require([item["op"] for item in sent] == ["status", "start", "stop", "start", "stop"],
            "wrong command count or sequence")
    for session in sessions[:2]:
        events = [item for item in received if item.get("session") == session]
        finals = [item for item in events if item["type"] == "final"]
        require(len(finals) == 1 and finals[0]["text"] == evidence[session]["source_final"],
                f"{session} PC final differs from M4")
        require(any(item["type"] == "partial" and item["text"] for item in events),
                f"{session} no nonempty presentation on the serial link")
        require((connected / f"{session}.txt").read_text(encoding="utf-8") == finals[0]["text"],
                f"{session} saved PC text mismatch")

    disconnect = args.raw / args.disconnect_run
    require([item["op"] for item in wire(disconnect, "tx")] == ["status", "start", "status"],
            "reconnection sent a repeated or unsolicited control")
    require("P8_USB_REMOVED_WHILE_CAPTURE_OPEN" in (args.raw / args.unplug_log).read_text(),
            "USB removal was not witnessed by the independent port during capture")
    require(f"P8_USB_REMOVED session={last_session}" in host,
            "host did not observe physical removal and safe reconnect")
    require("P8_COM3_LOGIN_RESTORED" in (args.raw / "final-com3-restored.log").read_text(),
            "serial console restoration unverified")
    print(json.dumps({"status": "PASS", "boot_id": args.boot_id, "sessions": evidence,
                      "disconnect_session": last_session,
                      "reconnect_extra_starts": 0}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
