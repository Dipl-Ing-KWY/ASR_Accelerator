"""Run the actual Tk controls against the local serial mock under a display."""

import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "host"))
MOCK = os.environ.get("SERIAL_MOCK_BIN")

if os.environ.get("DISPLAY"):
    import tkinter as tk
    from serial_gui import ControlWindow, open_pty_console


@unittest.skipUnless(sys.platform.startswith("linux") and os.environ.get("DISPLAY") and MOCK,
                     "requires a display and SERIAL_MOCK_BIN on Linux")
class ControlGuiTests(unittest.TestCase):
    def test_close_during_capture_and_reopen_requires_new_confirmation(self):
        def wait_state(root, predicate):
            deadline = monotonic() + 4
            while monotonic() < deadline:
                root.update()
                if predicate():
                    return
                sleep(0.01)
            self.fail("window did not reach the expected state")

        root = tk.Tk()
        first = ControlWindow(root, mock_binary=Path(MOCK))
        connection = None
        try:
            first.connect_button.invoke()
            wait_state(root, lambda: first.model.phase == "UNCONFIRMED")
            first.confirm_button.invoke()
            wait_state(root, lambda: first.model.can_command("start"))
            first.start_button.invoke()
            wait_state(root, lambda: first.model.state == "RUNNING")
            connection = first.connection
            instance = first.model.instance
        finally:
            first.close()
            if connection:
                self.assertTrue(connection.stopped.wait(4))

        root = tk.Tk()
        second = ControlWindow(root, mock_binary=Path(MOCK))
        try:
            second.connect_button.invoke()
            wait_state(root, lambda: second.model.phase == "UNCONFIRMED")
            self.assertNotEqual(second.model.instance, instance)
            self.assertEqual(str(second.start_button["state"]), "disabled")
            self.assertIsNone(second.model.session)
        finally:
            connection = second.connection
            second.close()
            if connection:
                self.assertTrue(connection.stopped.wait(4))

    def test_window_controls_transcript_summary_and_save(self):
        release_summary = Event()
        summary_started = Event()
        summary_calls = []

        def summarize(text):
            summary_calls.append(text)
            if len(summary_calls) == 1:
                summary_started.set()
                if not release_summary.wait(timeout=5):
                    raise RuntimeError("fixture was not released")
                raise RuntimeError("injected summary failure")
            return "总结成功：" + text

        root = tk.Tk()
        window = ControlWindow(root, mock_binary=Path(MOCK), summarize=summarize)

        def event_until(predicate, message, timeout=5.0):
            end = monotonic() + timeout
            while monotonic() < end:
                root.update()
                if predicate():
                    return
                sleep(0.01)
            self.fail(message)

        def enabled(button):
            return str(button["state"]) != "disabled"

        try:
            self.assertFalse(enabled(window.start_button))
            window.connect_button.invoke()
            event_until(lambda: enabled(window.confirm_button), "mock hello did not reach Tk")
            self.assertFalse(enabled(window.start_button))
            self.assertEqual(window.model.state, "UNKNOWN")
            window.confirm_button.invoke()
            event_until(lambda: enabled(window.start_button), "matching status did not enable start")
            window.start_button.invoke()
            event_until(lambda: enabled(window.stop_button), "RUNNING did not enable stop")
            window.stop_button.invoke()
            event_until(lambda: "本轮结束后停止" in window.capture_text.get(),
                        "stop acceptance did not appear as pending")
            event_until(summary_started.is_set, "completed final did not start summary stub")
            self.assertEqual(window.final_view.get("1.0", "end-1c"), "串口原型有限会话。")
            self.assertEqual(window.summary_view.get("1.0", "end-1c"), "正在总结…")
            self.assertTrue(enabled(window.status_button))

            profile = window.open_profile()
            event_until(lambda: len(profile.tree.get_children()) >= 4,
                        "PC profile did not show command and result timings")
            names = {profile.tree.item(key, "values")[0] for key in profile.tree.get_children()}
            self.assertIn("开始 → 定稿", names)
            self.assertIn("停止请求 → 成功终态", names)
            ort = ROOT / "reports/P1-004/20261122-navigator-b1/profile/ort-intra1_2018-03-09_13-29-26.json"
            profile.import_file(ort)

            window.status_button.invoke()
            self.assertIsNotNone(window.model.pending)
            event_until(lambda: window.model.pending is None,
                        "status reply was blocked by slow summary", timeout=2)
            self.assertFalse(release_summary.is_set())
            self.assertEqual(window.model.state, "READY")
            event_until(lambda: profile.source.get() == str(ort), "ORT profile import did not finish")
            self.assertEqual(profile.group.get(), "ORT 算子")
            first = profile.tree.get_children()[0]
            self.assertEqual(profile.tree.item(first, "values")[0], "CPUExecutionProvider / Conv")
            profile.query.set("DynamicQuantizeMatMul")
            self.assertEqual(len(profile.tree.get_children()), 1)
            profile.show_live()
            event_until(lambda: profile.group.get() == "串口观测", "could not return to live PC metrics")
            profile.close()
            self.assertIsNone(window.profile_window)
            release_summary.set()
            event_until(lambda: enabled(window.retry_button), "summary failure did not enable retry")
            self.assertIn("injected summary failure", window.summary_view.get("1.0", "end-1c"))
            window.retry_button.invoke()
            event_until(lambda: window.summary_view.get("1.0", "end-1c").startswith("总结成功"),
                        "manual retry did not display summary")
            self.assertEqual(summary_calls, ["串口原型有限会话。", "串口原型有限会话。"])

            with TemporaryDirectory() as directory:
                path = Path(directory) / "final.txt"
                path.write_text("existing", encoding="utf-8")
                window.save(path)
                event_until(lambda: "保存失败" in window.error_text.get(), "save failure was not displayed")
                self.assertEqual(path.read_text(encoding="utf-8"), "existing")
                target = path.with_name("retry.txt")
                window.save(target)
                event_until(lambda: "已保存" in window.error_text.get(), "save retry did not succeed")
                self.assertEqual(target.read_bytes(), "串口原型有限会话。".encode("utf-8"))

            first = window.model.instance
            window.disconnect_button.invoke()
            event_until(lambda: enabled(window.connect_button), "mock did not disconnect")
            window.connect_button.invoke()
            event_until(lambda: enabled(window.confirm_button), "new instance did not send hello")
            self.assertNotEqual(first, window.model.instance)
            self.assertFalse(enabled(window.start_button))
            self.assertIsNone(window.model.session)
            window.confirm_button.invoke()
            event_until(lambda: enabled(window.start_button), "new instance could not be confirmed")
            self.assertEqual(window.model.state, "READY")
            self.assertEqual(len(summary_calls), 2)
        finally:
            release_summary.set()
            connection = window.connection
            window.close()
            if connection:
                self.assertTrue(connection.stopped.wait(4), "Tk close left the mock endpoint open")

    def test_control_transport_rejects_non_pty(self):
        with self.assertRaisesRegex(ValueError, "Linux PTY"):
            open_pty_console("/dev/null", 115200)


if __name__ == "__main__":
    unittest.main()
