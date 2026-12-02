#!/usr/bin/env python3
"""Run the real Tk control surface against a physical Navigator serial port.

This is an operator-assisted board acceptance runner, not a PTY test. It only
uses buttons exposed by ``ControlWindow``. On Windows the physical GUI mode is
selected explicitly; the user must type the displayed instance ID before the
runner invokes the GUI's instance-confirmation button.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from threading import Lock
from time import monotonic, monotonic_ns, sleep
import traceback


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "host"))


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="physical UART port, for example COM3")
    parser.add_argument("--output", required=True, type=Path, help="new, empty evidence directory")
    parser.add_argument("--profile", default="navigator_mic_finite")
    parser.add_argument("--samples", type=int, default=305835)
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--speaker-wav", type=Path,
                        help="optional speech WAV played locally while the finite capture runs")
    parser.add_argument("--timeout", type=float, default=90.0,
                        help="seconds allowed for each board lifecycle wait")
    parser.add_argument("--allow-prior-capture", action="store_true",
                        help="allow an already-completed session when testing an idle running board")
    parser.add_argument("--history-db", type=Path, help="reuse an isolated history database across test runs")
    args = parser.parse_args()
    if args.baud != 115200:
        parser.error("serial control requires 115200 baud")
    if args.samples <= 0 or args.timeout <= 0:
        parser.error("--samples and --timeout must be positive")
    args.output = args.output.resolve()
    if args.output.exists():
        parser.error(f"evidence directory already exists: {args.output}")
    if args.speaker_wav is not None:
        args.speaker_wav = args.speaker_wav.resolve(strict=True)
    return args


class RecordingPort:
    """Transparent pySerial wrapper that retains the physical wire bytes."""

    def __init__(self, port, stream, lock):
        self.port = port
        self.stream = stream
        self.lock = lock

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.port.close()

    def _record(self, direction, data):
        if not data:
            return
        row = {"at_ns": monotonic_ns(), "direction": direction, "bytes_hex": data.hex()}
        with self.lock:
            self.stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            self.stream.flush()

    def read(self, size):
        data = self.port.read(size)
        self._record("rx", data)
        return data

    def write(self, data):
        count = self.port.write(data)
        self._record("tx", bytes(data[:count]))
        return count


def install_wire_capture(output):
    import serial_gui

    stream = (output / "wire.jsonl").open("x", encoding="utf-8", newline="\n")
    lock = Lock()
    real_open = serial_gui.open_physical_serial

    def open_recording(port, baud):
        return RecordingPort(real_open(port, baud), stream, lock)

    serial_gui.open_physical_serial = open_recording
    return stream


def read_wire(path):
    rows = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            row = json.loads(line)
            raw = bytes.fromhex(row["bytes_hex"])
            require(row["direction"] in ("rx", "tx") and isinstance(row["at_ns"], int),
                    f"invalid wire evidence row {number}")
            rows.append((row["direction"], row["at_ns"], raw))
        except (ValueError, KeyError, TypeError) as exc:
            raise RuntimeError(f"invalid wire evidence row {number}: {exc}") from exc
    return rows


def decoded_board_frames(rows):
    """Decode complete incoming JSONL messages without relying on GUI state."""
    pending = bytearray()
    frames = []
    for direction, at_ns, raw in rows:
        if direction != "rx":
            continue
        pending.extend(raw)
        while True:
            cut = pending.find(b"\n")
            if cut < 0:
                break
            frame = bytes(pending[:cut]).removesuffix(b"\r")
            del pending[:cut + 1]
            if not frame:
                continue
            try:
                message = json.loads(frame.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                # Physical control mode must not be mixed with a Linux shell.
                raise RuntimeError(f"non-protocol bytes received on the ASR control UART: {frame[:120]!r}")
            require(isinstance(message, dict), "board frame is not a JSON object")
            frames.append((at_ns, message))
    require(not pending, f"capture ended with an incomplete board frame ({len(pending)} bytes)")
    return frames


def main():
    args = parse_args()
    if os.name != "nt":
        raise RuntimeError("physical Navigator GUI acceptance is intended for Windows COM ports")

    import tkinter as tk
    import serial_gui
    from serial_gui import ControlWindow, PHYSICAL_MODE

    args.output.mkdir(parents=True)
    wire_stream = install_wire_capture(args.output)
    root = tk.Tk()
    window = ControlWindow(root, baud=args.baud, initial_mode=PHYSICAL_MODE, initial_port=args.port,
                           transcript_path=args.history_db or args.output / "transcripts.sqlite3")
    starting_history = window.history_tree.get_children()
    previous_final = window.final_view.get("1.0", "end-1c")
    events_path = args.output / "gui-state.jsonl"
    events = events_path.open("x", encoding="utf-8", newline="\n")
    transitions = []
    last = None
    started = monotonic()
    audio_playing = False

    def snapshot(label):
        model = window.model
        row = {
            "at_ns": monotonic_ns(), "label": label,
            "phase": model.phase, "instance": model.instance,
            "state": model.state, "session": model.session,
            "processed_samples": model.processed_samples,
            "selected_window_samples": model.selected_window_samples,
            "stop_pending": model.stop_pending, "outcome": model.outcome,
            "partial": model.partial, "final": model.final,
            "final_identity": list(model.final_identity) if model.final_identity else None,
            "partial_view": window.partial_view.get("1.0", "end-1c"),
            "final_view": window.final_view.get("1.0", "end-1c"),
            "history_count": len(window.history_tree.get_children()),
            "capture_text": window.capture_text.get(),
            "source_text": window.profile.get(), "duration_text": window.duration_text.get(),
            "error_text": window.error_text.get(),
        }
        events.write(json.dumps(row, ensure_ascii=False) + "\n")
        events.flush()
        transitions.append(row)
        return row

    def pump():
        nonlocal last
        root.update()
        model = window.model
        signature = (model.phase, model.instance, model.state, model.session,
                     model.processed_samples, model.stop_pending, model.outcome,
                     model.partial, model.final, len(window.history_tree.get_children()),
                     window.error_text.get())
        if signature != last:
            last = signature
            snapshot("transition")

    def wait_for(predicate, description, timeout=None):
        deadline = monotonic() + (args.timeout if timeout is None else timeout)
        while monotonic() < deadline:
            pump()
            if predicate():
                return
            sleep(0.02)
        raise TimeoutError(f"timed out waiting for {description}")

    def enabled(button):
        return str(button["state"]) != "disabled"

    def click(button, name):
        require(enabled(button), f"{name} button is disabled")
        snapshot(f"before-{name}")
        button.invoke()
        snapshot(f"after-{name}")

    def wait_ready_sync():
        wait_for(lambda: window.model.phase == "CONNECTED" and window.model.state == "READY" and
                          window.model.session is None,
                 "confirmed READY status")

    try:
        require(window.mode.get() == PHYSICAL_MODE, "physical ASR control mode was not selected")
        require(window.port.get().strip().upper() == args.port.upper(), "wrong configured COM port")
        click(window.connect_button, "connect")
        wait_for(lambda: window.model.phase == "UNCONFIRMED" and bool(window.model.instance),
                 "initial application hello")
        instance = window.model.instance
        print(f"Observed application instance: {instance}", flush=True)
        typed = input("Inspect the GUI and type this exact instance ID to confirm it: ").strip()
        require(typed == instance, "operator instance confirmation did not match the GUI")
        require(enabled(window.confirm_button), "instance confirmation control is not enabled")
        click(window.confirm_button, "confirm-instance-and-query")
        wait_ready_sync()
        require(args.profile in window.model.profiles, f"board did not advertise profile {args.profile!r}")
        require(args.allow_prior_capture or window.model.outcome != "UNKNOWN",
                "initial status indicates an earlier unobserved recording")
        initial_frames = decoded_board_frames(read_wire(args.output / "wire.jsonl"))
        require(not any(message.get("type") in ("partial", "final") or
                        message.get("session") is not None
                        for _, message in initial_frames),
                "board emitted recording events before the GUI Start control was used")
        require(window.model.selected_window_samples == args.samples,
                f"profile window differs: {window.model.selected_window_samples} != {args.samples}")
        require(window.profile.get() == "板载麦克风" and "固定" in window.duration_text.get(),
                f"unexpected source or limit: {window.profile.get()!r}, {window.duration_text.get()!r}")

        before_start_tx = len([1 for d, _, _ in read_wire(args.output / "wire.jsonl") if d == "tx"])
        click(window.start_button, "start")
        require("等待板端确认" in window.capture_text.get(), "Start did not show a pending state immediately")
        require(window.final_view.get("1.0", "end-1c") == previous_final,
                "Start removed the selected historical transcript")
        wait_for(lambda: window.model.state == "STARTING", "STARTING after start acknowledgement")
        require("正在准备模型和音频采集" in window.capture_text.get(), "STARTING has no preparation hint")
        wait_for(lambda: window.model.state == "RUNNING" and window.model.session is not None,
                 "RUNNING after start reply")
        session = window.model.session
        require(len([1 for d, _, _ in read_wire(args.output / "wire.jsonl") if d == "tx"]) > before_start_tx,
                "start control did not produce a physical UART request")

        if args.speaker_wav:
            import winsound
            winsound.PlaySound(str(args.speaker_wav), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)
            audio_playing = True
        wait_for(lambda: bool(window.model.partial.strip()), "nonempty live partial")
        live_partial = window.model.partial
        wait_for(lambda: window.model.processed_samples > 0 and
                          window.model.processed_samples < window.model.selected_window_samples,
                 "active finite capture before Stop")
        click(window.stop_button, "stop")
        wait_for(lambda: window.model.stop_pending and
                          "本轮结束后停止" in window.capture_text.get(),
                 "stop_pending displayed by the GUI")
        stop_pending_samples = window.model.processed_samples
        require(0 < stop_pending_samples < args.samples,
                f"Stop was not requested during the finite window: {stop_pending_samples}/{args.samples}")

        wait_for(lambda: bool(window.model.final and window.model.final.strip()), "complete nonempty final")
        final_text = window.model.final
        final_identity = window.model.final_identity
        require(final_identity == (instance, session), "final identity differs from confirmed session")
        wait_for(lambda: window.model.state == "READY" and window.model.outcome == "COMPLETED" and
                          window.model.session is None,
                 "READY/COMPLETED after final")
        if audio_playing:
            winsound.PlaySound(None, 0)
            audio_playing = False

        frames = decoded_board_frames(read_wire(args.output / "wire.jsonl"))
        session_finals = [m for _, m in frames if m.get("type") == "final" and
                          m.get("instance") == instance and m.get("session") == session]
        terminal = [m for _, m in frames if m.get("type") == "state" and
                    m.get("instance") == instance and m.get("session") == session and
                    m.get("state") == "READY" and m.get("outcome") == "COMPLETED"]
        require(len(session_finals) == 1, f"expected one physical final frame, got {len(session_finals)}")
        require(session_finals[0].get("text") == final_text, "GUI final differs from captured UART final")
        require(len(terminal) == 1, f"expected one successful terminal frame, got {len(terminal)}")
        require(terminal[0].get("processed_samples") == args.samples,
                "completed state did not report the full finite window")

        save_path = args.output / "final.txt"
        # Route the real Save button through the evidence path without opening a
        # native dialog that cannot be driven by the deterministic runner.
        serial_gui.filedialog.asksaveasfilename = lambda **_kwargs: str(save_path)
        click(window.save_button, "save-final")
        wait_for(lambda: window._saved is None and save_path.exists(), "saved transcript")
        require(save_path.read_bytes() == final_text.encode("utf-8"), "saved UTF-8 final differs")
        saved_history = window.history_tree.get_children()
        require(len(saved_history) == len(starting_history) + 1 and set(starting_history) <= set(saved_history),
                "completed transcript was not added to the existing history")

        first_identity = window.model.instance
        click(window.disconnect_button, "disconnect")
        wait_for(lambda: window.connection is None and window.model.phase == "DISCONNECTED",
                 "GUI disconnect")
        click(window.connect_button, "reconnect")
        wait_for(lambda: window.model.phase == "UNCONFIRMED" and bool(window.model.instance),
                 "reconnect hello")
        require(window.model.instance == first_identity, "application instance changed without board reboot")
        require(window.model.session is None,
                "reconnect hello indicates an active recording")
        require(not enabled(window.start_button), "reconnect enabled Start before operator confirmation")
        # Observe multiple hello intervals before confirming. No audio/session
        # events may appear as a side effect of reconnecting the GUI.
        reconnect_at = monotonic_ns()
        wait_for(lambda: monotonic_ns() - reconnect_at >= 5_000_000_000,
                 "five seconds of idle reconnect observation", timeout=7.0)
        reconnect_frames = decoded_board_frames(read_wire(args.output / "wire.jsonl"))
        post_reconnect = [m for at, m in reconnect_frames if at >= reconnect_at]
        require(not any(m.get("type") in ("partial", "final") or m.get("session") is not None
                        for m in post_reconnect), "reconnect caused or observed an automatic recording")
        tx_messages = []
        tx_buffer = bytearray()
        for direction, at_ns, data in read_wire(args.output / "wire.jsonl"):
            if direction != "tx":
                continue
            tx_buffer.extend(data)
            while b"\n" in tx_buffer:
                line, _, rest = tx_buffer.partition(b"\n")
                tx_buffer = bytearray(rest)
                if line:
                    tx_messages.append((at_ns, json.loads(line.decode("utf-8"))))
        require(not any(at >= reconnect_at and message.get("op") == "start"
                        for at, message in tx_messages),
                "GUI emitted an unrequested start during reconnect")
        click(window.confirm_button, "confirm-reconnected-instance")
        wait_ready_sync()
        click(window.status_button, "reconnected-status")
        wait_for(lambda: window.model.pending is None and window.model.state == "READY" and
                          window.model.session is None,
                 "post-reconnect READY status")
        require("上次查询" in window.status_text.get(), "queried status did not appear in the UI")

        summary = {
            "status": "PASS", "mode": "physical_gui", "port": args.port,
            "baud": args.baud, "profile": args.profile, "selected_window_samples": args.samples,
            "instance": instance, "session": session, "live_partial": live_partial,
            "stop_pending_samples": stop_pending_samples, "final_text": final_text,
            "final_identity": list(final_identity), "final_wire_count": len(session_finals),
            "completed_wire_count": len(terminal), "saved_path": str(save_path),
            "history_count": len(window.history_tree.get_children()),
            "reconnect_instance": window.model.instance, "reconnect_state": window.model.state,
            "reconnect_active_session": window.model.session,
            "elapsed_s": round(monotonic() - started, 3),
        }
        (args.output / "result.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                                   encoding="utf-8")
        print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
        return 0
    except Exception as exc:
        (args.output / "failure.txt").write_text(
            f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}", encoding="utf-8")
        snapshot("failure")
        raise
    finally:
        if audio_playing:
            try:
                import winsound
                winsound.PlaySound(None, 0)
            except Exception:
                pass
        try:
            connection = window.connection
            window.close()
            if connection is not None:
                connection.stopped.wait(4)
        finally:
            events.close()
            wire_stream.close()


if __name__ == "__main__":
    raise SystemExit(main())
