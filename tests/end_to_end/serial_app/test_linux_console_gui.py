"""Exercise the actual Phase A Tk console against a synthetic Linux PTY."""

import importlib.util
import json
import os
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "host"))
HAS_CONSOLE = (sys.platform.startswith("linux") and os.environ.get("DISPLAY") and
               importlib.util.find_spec("serial") is not None)

if HAS_CONSOLE:
    import select
    import termios
    import tkinter as tk

    import serial_gui
    from serial_gui import CONSOLE_MODE, CONTROL_MODE, ControlWindow


def result(kind, chunk, samples, text):
    return json.dumps({
        "observed_ns": 6000 + chunk,
        "type": kind,
        "epoch": 13,
        "generation": 2,
        "chunk": chunk,
        "samples": samples,
        "last_sample_index": samples - 1,
        "monotonic_us": 5000 + chunk,
        "text": text,
    }, ensure_ascii=False).encode("utf-8") + b"\r\n"


@unittest.skipUnless(HAS_CONSOLE, "requires a Linux display and pySerial")
class LinuxConsoleGuiTests(unittest.TestCase):
    def wait(self, root, predicate, diagnostic, timeout=5):
        deadline = monotonic() + timeout
        while monotonic() < deadline:
            root.update()
            if predicate():
                return
            sleep(0.01)
        self.fail(diagnostic)

    def quiet(self, root, master, seconds=0.25):
        deadline = monotonic() + seconds
        while monotonic() < deadline:
            root.update()
            ready, _, _ = select.select([master], [], [], 0.01)
            if ready:
                self.fail(f"unexpected bytes written to the UART: {os.read(master, 4096)!r}")

    def expected_bytes(self, root, master, expected):
        actual = bytearray()

        def have_bytes():
            if select.select([master], [], [], 0)[0]:
                actual.extend(os.read(master, 4096))
            return len(actual) >= len(expected)

        self.wait(root, have_bytes, f"manual terminal output did not reach PTY: {expected!r}")
        self.assertEqual(bytes(actual), expected)

    @contextmanager
    def terminal(self, summarize=lambda text: text):
        master, slave = os.openpty()
        os.set_blocking(master, False)
        root = None
        app = None
        try:
            root = tk.Tk()
            app = ControlWindow(root, summarize=summarize)
            path = os.ttyname(slave)
            app.mode.set(CONSOLE_MODE)
            app.change_mode()
            app.port.set(path)
            app.connect()
            self.wait(root, lambda: not termios.tcgetattr(slave)[3] & termios.ICANON and
                      str(app.console.send_button["state"]) == "normal",
                      "console did not open the Linux PTY")
            yield root, app, master, slave, path
        finally:
            try:
                if app is not None:
                    connection = app.connection
                    app.close()
                    if connection is not None:
                        self.assertTrue(connection.stopped.wait(5), "console left the port open")
                elif root is not None:
                    root.destroy()
            finally:
                os.close(master)
                os.close(slave)

    def test_console_shows_partial_prompt_and_only_sends_manual_text(self):
        summary_calls = []
        summary_called = Event()

        def summarize(text):
            summary_calls.append(text)
            summary_called.set()
            return "测试总结：" + text

        with self.terminal(summarize) as (root, app, master, _slave, _path):
            self.assertFalse(app.start_button.winfo_ismapped(), "Phase B controls are visible in the console")
            self.quiet(root, master)
            os.write(master, b"navigator login: ")
            self.wait(root, lambda: "navigator login: " in app.console.log_view.get("1.0", "end-1c"),
                      "console did not display the prompt before LF")

            # The PTY is synthetic. The only transmitted command is typed by
            # the test operator in the manual console field.
            app.console.command.set("fixture manual command")
            app.console.send()
            self.expected_bytes(root, master, b"fixture manual command\r")
            self.quiet(root, master, 0.1)

            app.console.arm()
            final = "串口有限会话定稿。"
            os.write(master, b"\r\n" + result("partial", 1, 160, "串口预览") +
                     result("final", 2, 320, final))
            self.wait(root, lambda: app.console.run.final is not None, "M4 final was not displayed")
            self.assertEqual(app.console.run.final.text, final)
            self.quiet(root, master)
            self.assertEqual(summary_calls, [], "Phase A generated an automatic summary")
            app.console.request_summary()
            self.wait(root, summary_called.is_set, "explicit manual summary did not start")
            self.wait(root, lambda: app.console.summary.get() == "测试总结：" + final,
                      "manual summary's output did not reach the window")
            self.assertEqual(summary_calls, [final])
            self.quiet(root, master)

    def test_model_settings_placeholder_is_disabled_and_confined_to_console_mode(self):
        with self.terminal() as (root, app, master, _slave, _path):
            console = app.console
            selectors = (console.model_selector, console.quantization_selector)
            apply = console.apply_model_settings
            widgets = (*selectors, apply)
            for widget in widgets:
                self.assertTrue(widget.winfo_ismapped())
                self.assertEqual(str(widget["state"]), "disabled")
            for selector in selectors:
                self.assertFalse(selector["values"], "placeholder offered unverified board settings")
            apply.invoke()
            self.quiet(root, master)

            old = app.connection
            app.mode.set(CONTROL_MODE)
            app.change_mode()
            self.wait(root, lambda: old.stopped.is_set() and app.connection is None,
                      "control-mode switch did not release the console port")
            self.assertTrue(app.start_button.winfo_ismapped())
            for widget in widgets:
                self.assertFalse(widget.winfo_ismapped(), "model settings appeared in control mode")
            self.quiet(root, master)

    def test_mode_switch_drops_queued_console_write_before_opening_control(self):
        entered = Event()
        release = Event()
        open_console = serial_gui.open_console

        @contextmanager
        def open_with_one_delayed_write(path, baud):
            with open_console(path, baud) as port:
                class GatedEndpoint:
                    def read(self, size):
                        return port.read(size)

                    def write(self, data):
                        count = port.write(data)
                        if data == b"fixture one\r":
                            entered.set()
                            if not release.wait(4):
                                raise OSError("test did not release the first synthetic write")
                        return count

                yield GatedEndpoint()

        with patch.object(serial_gui, "open_console", open_with_one_delayed_write):
            with self.terminal() as (root, app, master, slave, path):
                try:
                    old = app.connection
                    app.console.command.set("fixture one")
                    app.console.send()
                    self.wait(root, entered.is_set, "first console write did not enter its deterministic barrier")
                    self.expected_bytes(root, master, b"fixture one\r")
                    app.console.command.set("fixture must not leave old connection")
                    app.console.send()
                    self.assertEqual(old.outgoing.qsize(), 1, "fixture did not queue a second write")

                    app.mode.set(CONTROL_MODE)
                    app.change_mode()
                    self.assertTrue(old.closed.is_set(), "mode switch left the prior sender enabled")
                    release.set()
                    self.wait(root, lambda: old.stopped.is_set() and app.connection is None,
                              "prior console did not relinquish its port")
                    self.quiet(root, master)

                    app.port.set(path)
                    app.connect()
                    self.wait(root, lambda: not termios.tcgetattr(slave)[3] & termios.ICANON,
                              "control mode did not open a new connection")
                    self.assertIsNot(old, app.connection)
                    self.assertEqual(str(app.start_button["state"]), "disabled")
                    self.quiet(root, master)
                finally:
                    release.set()


if __name__ == "__main__":
    unittest.main()
