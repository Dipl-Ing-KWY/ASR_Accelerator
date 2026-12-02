#!/usr/bin/env python3
"""Receive an ASR console demonstration or control the serial prototype."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
from queue import Empty, Queue
import sys
from threading import Thread
from uuid import uuid4


MAX_FRAME_BYTES = 16 * 1024
READ_BYTES = 4096
MAX_COUNTER = (1 << 64) - 1


@dataclass(frozen=True)
class Frame:
    data: bytes | None = None
    error: str | None = None


class LineFramer:
    """Keep an incomplete line across reads and discard oversize lines at LF."""

    def __init__(self, limit: int = MAX_FRAME_BYTES):
        if limit < 1:
            raise ValueError("frame limit must include at least the LF")
        self._limit = limit
        self._line = bytearray()
        self._discard_reason: str | None = None

    def feed(self, chunk: bytes) -> list[Frame]:
        frames = []
        start = 0
        while start < len(chunk):
            lf = chunk.find(b"\n", start)
            end = len(chunk) if lf == -1 else lf
            if self._discard_reason is None:
                if len(self._line) + end - start + 1 > self._limit:
                    self._line.clear()
                    self._discard_reason = "oversize line discarded"
                else:
                    self._line.extend(chunk[start:end])
            if lf == -1:
                break
            if self._discard_reason:
                frames.append(Frame(error=self._discard_reason))
            else:
                frames.append(Frame(data=bytes(self._line).removesuffix(b"\r")))
            self._line.clear()
            self._discard_reason = None
            start = lf + 1
        return frames

    def finish(self) -> list[Frame]:
        if not self._line and not self._discard_reason:
            return []
        self._line.clear()
        self._discard_reason = None
        return [Frame(error="incomplete line at end of input")]

    def discard_pending(self) -> None:
        if self._line or self._discard_reason:
            self._line.clear()
            self._discard_reason = "line started before this run was armed"


@dataclass(frozen=True)
class M4Result:
    kind: str
    text: str
    epoch: int
    generation: int
    chunk: int
    samples: int
    monotonic_us: int


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _finite_number(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("non-finite JSON number")
    return number


def parse_m4_line(data: bytes) -> M4Result | None:
    """Parse the existing M4 JSONL format. Other terminal lines are diagnostics."""
    if not data.lstrip().startswith(b"{"):
        return None
    try:
        message = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_keys,
                             parse_float=_finite_number, parse_constant=_finite_number)
        if not isinstance(message, dict) or "v" in message:
            raise ValueError("expected M4 console JSONL")
        kind = message["type"]
        if kind not in ("partial", "final", "interrupted"):
            raise ValueError("unknown M4 result type")
        counters = tuple(message[key] for key in
                         ("epoch", "generation", "chunk", "samples", "monotonic_us"))
        if any(type(value) is not int or not 0 <= value <= MAX_COUNTER for value in counters):
            raise ValueError("invalid M4 counters")
        text = message["text"]
        if not isinstance(text, str):
            raise ValueError("invalid M4 result text")
        text.encode("utf-8")
        samples = counters[3]
        last = message["last_sample_index"]
        if samples and (type(last) is not int or last != samples - 1):
            raise ValueError("invalid M4 sample index")
        if not samples and last is not None:
            raise ValueError("unexpected sample index for empty input")
        return M4Result(kind, text, *counters)
    except (KeyError, ValueError, UnicodeError, RecursionError) as exc:
        raise ValueError("malformed or unsupported M4 result line") from exc


def display_text(text: str) -> str:
    """Display board output without executing terminal control sequences."""
    return "".join(ch if ch.isprintable() else f"\\u{ord(ch):04x}" for ch in text)


def summary_stub(text: str) -> str:
    """Return a short preview for testing the PC task path."""
    preview = text.strip()[:160]
    return f"Summary stub ({len(text)} characters): {preview}"


class DemoRun:
    def __init__(self):
        self.run_id = uuid4().hex[:12]
        self.partial: M4Result | None = None
        self.final: M4Result | None = None
        self.interrupted = False
        self.diagnostics = 0
        self.invalid_lines = 0
        self._identity: tuple[int, int] | None = None

    def receive(self, frame: Frame) -> list[str]:
        if frame.error:
            self.invalid_lines += 1
            return [f"Warning: {frame.error}."]
        data = frame.data
        if not data:
            return []
        try:
            result = parse_m4_line(data)
        except ValueError as exc:
            self.invalid_lines += 1
            return [f"Warning: {exc}."]
        if result is None:
            self.diagnostics += 1
            return [f"Console: {display_text(data.decode('utf-8', errors='replace'))}"]

        identity = (result.epoch, result.generation)
        if self._identity is None:
            self._identity = identity
        if identity != self._identity:
            self.invalid_lines += 1
            return ["Warning: result belongs to a different run. Arm a new run before recording."]
        if self.final:
            if result.kind == "partial" or result == self.final:
                return []
            self.invalid_lines += 1
            return ["Warning: conflicting result after final. Verify this run manually."]
        if self.interrupted:
            return []
        if result.kind == "interrupted":
            self.interrupted = True
            self.partial = None
            return ["Run interrupted. No final transcript available."]
        previous = self.partial
        if previous and (result.chunk < previous.chunk or result.samples < previous.samples or
                         result.monotonic_us < previous.monotonic_us):
            self.invalid_lines += 1
            return ["Warning: result counters moved backwards. Check the console capture."]
        if result.kind == "partial":
            self.partial = result
            return [f"Partial: {display_text(result.text)}"]
        self.final = result
        self.partial = None
        return [f"Final [{self.run_id}]: {display_text(result.text)}",
                "Verify the full text before choosing :save or :summary."]

    def save_final(self, path: Path) -> None:
        if not self.final:
            raise ValueError("no complete final to save")
        with path.open("x", encoding="utf-8", newline="") as output:
            output.write(self.final.text)

    def request_summary(self, executor: ThreadPoolExecutor, summarize=summary_stub):
        if not self.final or not self.final.text.strip():
            raise ValueError("a complete non-empty final is required")
        return executor.submit(summarize, self.final.text)


def open_console(port: str, baud: int):
    try:
        import serial
    except ImportError as exc:
        raise RuntimeError("live UART requires pySerial; install scripts/host/requirements-serial.txt") from exc

    connection = serial.Serial(baudrate=baud, timeout=0.1, write_timeout=1,
                               bytesize=serial.EIGHTBITS, parity=serial.PARITY_NONE,
                               stopbits=serial.STOPBITS_ONE, rtscts=False, xonxoff=False,
                               dsrdtr=False, exclusive=True if os.name == "posix" else None)
    connection.port = port
    # Deassert before open. Some adapters or OS drivers can still pulse these
    # lines during open, so the actual wiring must be checked at the board.
    connection.dtr = False
    connection.rts = False
    connection.open()
    return connection


def manual_command(text: str) -> bytes:
    if not text or any(not ch.isprintable() for ch in text):
        raise ValueError("provide one explicit printable terminal command")
    data = text.encode("utf-8") + b"\r"
    if len(data) > 1024:
        raise ValueError("manual terminal command exceeds 1 KiB")
    return data


def _print_notices(notices) -> None:
    for notice in notices:
        print(notice, flush=True)


class ConsoleDemo:
    def __init__(self, port=None):
        self.port = port
        self.framer = LineFramer()
        self.run: DemoRun | None = None
        self._summary = None
        self._summary_run = None
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="summary")
        self._writer = (ThreadPoolExecutor(max_workers=1, thread_name_prefix="terminal-tx")
                        if port is not None else None)
        self._manual_write = None

    def close(self) -> None:
        if self._writer is not None:
            self._writer.shutdown(wait=True)
        self._executor.shutdown(wait=True)
        self.show_completed_tasks()

    def arm(self) -> None:
        if self.run and not self.run.final and not self.run.interrupted:
            print("Previous run has no final. Arm begins a new run without replay.", flush=True)
        self.framer.discard_pending()
        self.run = DemoRun()
        print(f"Armed run {self.run.run_id}. Start the finite ASR program manually.", flush=True)

    def receive(self, data: bytes) -> None:
        for frame in self.framer.feed(data):
            if self.run:
                _print_notices(self.run.receive(frame))
            elif frame.error:
                print(f"Warning: {frame.error}.", flush=True)
            elif frame.data:
                print(display_text(frame.data.decode("utf-8", errors="replace")), flush=True)

    def end_input(self) -> bool:
        for frame in self.framer.finish():
            if self.run:
                _print_notices(self.run.receive(frame))
            elif frame.error:
                print(f"Warning: {frame.error}.", flush=True)
        self.show_completed_tasks()
        if self.run and not self.run.final:
            print("No complete final received. This run is unknown or incomplete.", flush=True)
            return False
        return True

    def show_completed_tasks(self) -> None:
        if self._manual_write is not None and self._manual_write.done():
            try:
                self._manual_write.result()
            except OSError as exc:
                print(f"Serial write failed: {display_text(str(exc))}", file=sys.stderr, flush=True)
            self._manual_write = None
        if self._summary is not None and self._summary.done():
            try:
                print(f"Summary [{self._summary_run}]: {display_text(self._summary.result())}", flush=True)
            except Exception as exc:
                print(f"Summary failed: {display_text(str(exc))}. Retry with :summary.", flush=True)
            self._summary = None

    def _send_manual(self, data: bytes) -> None:
        if self.port.write(data) != len(data):
            raise OSError("short serial write. Check the terminal before trying again")

    def command(self, line: str) -> bool:
        action, _, argument = line.rstrip("\r\n").partition(" ")
        try:
            if action == ":quit":
                return False
            if action == ":arm" and self.port:
                self.arm()
            elif action == ":send" and self.port:
                self.show_completed_tasks()
                if self._manual_write is not None:
                    raise ValueError("another manual terminal write is still pending")
                self._manual_write = self._writer.submit(self._send_manual, manual_command(argument))
            elif action == ":save" and self.run and argument:
                self.run.save_final(Path(argument))
                print(f"Saved final to {display_text(argument)}", flush=True)
            elif action == ":summary" and self.run:
                self.show_completed_tasks()
                if self._summary is not None:
                    raise ValueError("a summary is already running")
                self._summary = self.run.request_summary(self._executor)
                self._summary_run = self.run.run_id
            elif action:
                print("Local commands: :arm, :send <line>, :save <path>, :summary, :quit", flush=True)
        except (OSError, ValueError) as exc:
            print(f"Error: {display_text(str(exc))}", file=sys.stderr, flush=True)
        return True


def _read_commands(output: Queue) -> None:
    for line in sys.stdin:
        output.put(line)
    output.put(":quit")


def _monitor(demo: ConsoleDemo, *, uart=None) -> None:
    mailbox = Queue(maxsize=8)
    Thread(target=_read_commands, args=(mailbox,), daemon=True).start()
    while True:
        if uart is not None:
            data = uart.read(READ_BYTES)
            if data:
                demo.receive(data)
        demo.show_completed_tasks()
        try:
            command = mailbox.get(timeout=0.1) if uart is None else mailbox.get_nowait()
        except Empty:
            continue
        if not demo.command(command):
            return


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--port", help="serial port, for example COM3 or /dev/ttyUSB0")
    source.add_argument("--input", type=Path, help="replay one captured JSONL/console stream")
    source.add_argument("--control-ui", action="store_true", help="open the serial console and ASR control window")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--ui-mode", choices=("pty", "physical", "console", "tts"),
                        help="initial GUI mode; physical uses pySerial, e.g. COM3")
    parser.add_argument("--ui-port", default="",
                        help="initial GUI serial port/PTY (for example COM3 or /dev/pts/8)")
    parser.add_argument("--ui-auto-connect", action="store_true",
                        help="connect the TTS workbench to its configured serial port on startup")
    parser.add_argument("--save", type=Path, help="save the final from --input to a new UTF-8 file")
    parser.add_argument("--mock-binary", type=Path, help="launch this local mock from the control window")
    args = parser.parse_args(argv)
    if args.input is None and args.save:
        parser.error("--save requires --input; use :save with a live UART")
    if args.mock_binary is not None and not args.control_ui:
        parser.error("--mock-binary requires --control-ui")
    if args.ui_auto_connect and not (args.control_ui and args.ui_mode == "tts" and args.ui_port):
        parser.error("--ui-auto-connect requires --control-ui --ui-mode tts --ui-port")
    if args.baud <= 0:
        parser.error("--baud must be positive")

    demo = None
    try:
        if args.control_ui:
            try:
                from serial_gui import CONSOLE_MODE, CONTROL_MODE, PHYSICAL_MODE, TTS_MODE, launch
            except ModuleNotFoundError as exc:
                raise RuntimeError("the serial window requires Python Tkinter") from exc
            selected_mode = args.ui_mode or ("pty" if args.mock_binary else "console")
            mode = {"pty": CONTROL_MODE, "physical": PHYSICAL_MODE,
                    "console": CONSOLE_MODE, "tts": TTS_MODE}[selected_mode]
            launch(args.mock_binary, args.baud, initial_mode=mode, initial_port=args.ui_port,
                   auto_connect=args.ui_auto_connect)
        elif args.input is not None:
            demo = ConsoleDemo()
            demo.arm()
            with args.input.open("rb") as captured:
                while data := captured.read(READ_BYTES):
                    demo.receive(data)
            if not demo.end_input():
                return 1
            if args.save:
                demo.run.save_final(args.save)
            if sys.stdin.isatty():
                print("Local commands: :save <path>, :summary, :quit", flush=True)
                _monitor(demo)
        else:
            with open_console(args.port, args.baud) as uart:
                demo = ConsoleDemo(uart)
                print(f"Connected to {display_text(args.port)} at {args.baud} baud.", flush=True)
                print("Type :arm, then :send <line> for an explicit manual terminal command.",
                      flush=True)
                try:
                    _monitor(demo, uart=uart)
                finally:
                    complete = demo.end_input()
                    demo.close()
                if not complete:
                    return 1
        return 0
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Error: {display_text(str(exc))}", file=sys.stderr, flush=True)
        return 1
    finally:
        if demo is not None:
            demo.close()


if __name__ == "__main__":
    raise SystemExit(main())
