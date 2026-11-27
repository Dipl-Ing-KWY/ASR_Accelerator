#!/usr/bin/env python3
"""PC-side driver for the same-boot physical UART trial, with no command replay."""

import argparse
import json
import sys
import time
from pathlib import Path

import serial
from serial.tools import list_ports

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts/host"))
from serial_app import open_console


PROFILE = "navigator_mic_finite"
SAMPLES = 305835


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


class Link:
    def __init__(self, port, evidence):
        self.uart = open_console(port, 115200)
        self.evidence = evidence
        self.buffer = bytearray()
        self.instance = None
        self.first_line = True

    def close(self):
        self.uart.close()

    def event(self, until):
        while time.monotonic() < until:
            cut = self.buffer.find(b"\n")
            if cut < 0:
                self.buffer.extend(self.uart.read(4096))
                check(len(self.buffer) <= 20 * 1024, "serial frame exceeded bound")
                continue
            raw = bytes(self.buffer[:cut + 1])
            del self.buffer[:cut + 1]
            self.evidence(raw)
            check(len(raw) <= 16 * 1024, "physical UART frame exceeded protocol bound")
            first_line, self.first_line = self.first_line, False
            try:
                event = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                if first_line and not raw.startswith(b"{"):
                    # The receiver may have opened during the preceding outbound frame.
                    continue
                raise
            check(event.get("v") == 1 and (self.instance is None or event.get("instance") == self.instance),
                  "protocol or instance changed while connected")
            return event
        raise TimeoutError("timed out waiting for UART output")

    def wait(self, predicate, seconds=60, visit=None):
        deadline = time.monotonic() + seconds
        while True:
            event = self.event(deadline)
            if visit is not None:
                visit(event)
            if predicate(event):
                return event

    def hello(self):
        hello = self.wait(lambda row: row.get("type") == "hello", 8)
        check(hello.get("profiles") == [PROFILE] and hello.get("stop_policy") == "finish_finite_window" and
              hello.get("selected_window_samples") == SAMPLES, "unexpected board profile")
        self.instance = hello["instance"]
        return hello

    def command(self, identifier, op, **payload):
        check(self.instance, "command before independent instance handshake")
        raw = json.dumps({"v": 1, "instance": self.instance, "id": identifier, "op": op,
                          **payload}, separators=(",", ":")).encode() + b"\n"
        self.evidence(raw, "tx")
        check(self.uart.write(raw) == len(raw), "short UART control write")
        return self.wait(lambda row: row.get("type") == "reply" and row.get("id") == identifier, 8)


def run_round(link, label, stimulus, disconnect):
    import winsound
    winsound.PlaySound(stimulus, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)
    try:
        reply = link.command(f"start-{label}", "start", profile=PROFILE)
        check(reply.get("ok") and reply.get("state") == "STARTING", "start was not accepted")
        session = reply["session"]
        if disconnect:
            print(f"P8_DISCONNECT_ARMED session={session}", flush=True)
            return session, None
        link.wait(lambda row: row.get("type") == "partial" and row.get("session") == session and row.get("text"))
        reply = link.command(f"stop-{label}", "stop", session=session)
        check(reply.get("ok") and reply.get("stop_pending") and
              0 < reply.get("processed_samples", 0) < SAMPLES, "stop did not preserve the finite source")
        finals = []
        def visit(event):
            check(event.get("type") != "error", f"board reported error for {session}")
            if event.get("type") == "final" and event.get("session") == session:
                finals.append(event["text"])

        terminal = link.wait(lambda row: row.get("type") == "state" and row.get("session") == session and
                             row.get("state") in ("READY", "FAULT"), 60, visit)
        check(terminal.get("outcome") == "COMPLETED" and terminal.get("processed_samples") == SAMPLES,
              "missing clean terminal outcome or complete sample count")
        check(len(finals) == 1 and finals[0].strip(), "expected one complete nonempty final")
        print(f"P8_UART_FINITE_PASS session={session}", flush=True)
        return session, finals[0]
    finally:
        winsound.PlaySound(None, 0)


def wait_port(port, present, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if (port in {row.device for row in list_ports.comports()}) == present:
            return
        time.sleep(0.15)
    raise TimeoutError(f"{port} did not {'reappear' if present else 'disappear'}")


def wait_removal(link, port):
    deadline = time.monotonic() + 75
    while time.monotonic() < deadline:
        if port not in {row.device for row in list_ports.comports()}:
            return
        try:
            link.uart.read(4096)
        except (OSError, serial.SerialException):
            wait_port(port, False, 5)
            return
    raise TimeoutError(f"{port} remained present during the removal trial")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--speaker-wav", type=Path, required=True)
    parser.add_argument("--disconnect-round", action="store_true")
    args = parser.parse_args()
    args.output.mkdir()
    stimulus = str(args.speaker_wav.resolve(strict=True))
    with (args.output / "wire.jsonl").open("x", encoding="utf-8") as log:
        def evidence(data, direction="rx"):
            log.write(json.dumps({"direction": direction, "at_ns": time.monotonic_ns(),
                                  "bytes_hex": data.hex()}) + "\n")
            log.flush()

        link = Link(args.port, evidence)
        try:
            hello = link.hello()
            check(hello.get("state") == "READY" and hello.get("session") is None, "not initially idle")
            initial = link.command("initial", "status")
            check(initial.get("ok") and initial.get("state") == "READY", "initial status was not ready")
            if not args.disconnect_round:
                for label in ("first", "second"):
                    session, final = run_round(link, label, stimulus, False)
                    (args.output / f"{session}.txt").write_text(final, encoding="utf-8")
                return 0
            session, _ = run_round(link, "disconnect", stimulus, True)
            instance = link.instance
            wait_removal(link, args.port)
            print(f"P8_USB_REMOVED session={session}", flush=True)
        finally:
            link.close()

        wait_port(args.port, True, 90)
        link = Link(args.port, evidence)
        try:
            hello = link.hello()
            check(link.instance == instance, "reconnect reached a restarted or different instance")
            reply = link.command("after-reconnect", "status")
            check(reply.get("ok") and reply.get("session") in (session, None), "reconnect created another session")
            if reply.get("state") != "READY":
                link.wait(lambda row: row.get("type") == "hello" and row.get("state") == "READY", 60)
            for _ in range(3):
                hello = link.wait(lambda row: row.get("type") == "hello", 5)
                check(hello.get("state") == "READY" and hello.get("session") is None,
                      "unexpected recording after reconnect")
            print(f"P8_RECONNECT_NO_RESTART session={session}", flush=True)
        finally:
            link.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
