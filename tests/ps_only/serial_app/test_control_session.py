"""Independent Stage B host control and transcript-completion scenarios."""

import json
import re
import unittest

from scripts.host.serial_app import Frame
from scripts.host.serial_control import ControlSession


PROFILE = "mock_finite_1s"
INSTANCE = "run-1"
SESSION_ID = "s1"
FINAL_TEXT = "串口原型有限会话。"


def frame(kind, instance=INSTANCE, **fields):
    message = {"v": 1, "type": kind, "instance": instance, **fields}
    return Frame(data=json.dumps(message, ensure_ascii=False).encode("utf-8"))


def status(kind="state", instance=INSTANCE, *, state="READY", session=None, **fields):
    return frame(kind, instance, state=state, session=session, **{
        "processed_samples": 0, "selected_window_samples": 16000, "sample_rate_hz": 16000,
        "stop_policy": "finish_finite_window", "stop_pending": False,
        "partial_suppressed": False, "outcome": None, **fields,
    })


def hello(instance=INSTANCE):
    return status("hello", instance, profiles=[PROFILE])


class ControlSessionTests(unittest.TestCase):
    def request(self, wire, operation, instance=INSTANCE, **args):
        self.assertIsInstance(wire, bytes)
        self.assertTrue(wire.endswith(b"\n"))
        self.assertEqual(wire.count(b"\n"), 1)
        self.assertLessEqual(len(wire), 1024)
        request = json.loads(wire)
        self.assertEqual({name: value for name, value in request.items() if name != "id"},
                         {"v": 1, "instance": instance, "op": operation, **args})
        self.assertIs(type(request["v"]), int)
        self.assertTrue(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", request["id"]))
        return request["id"]

    def confirmed(self, instance=INSTANCE):
        model = ControlSession()
        model.connect()
        self.assertIsNone(model.receive(hello(instance)))
        query = self.request(model.confirm(10.0), "status", instance)
        self.assertIsNone(model.receive(status("reply", instance, id=query, ok=True)))
        return model

    def begin(self, model):
        start = self.request(model.command("start", 10.1, profile=PROFILE), "start",
                             profile=PROFILE)
        response = status("reply", id=start, ok=True, state="STARTING", session=SESSION_ID)
        self.assertIsNone(model.receive(response))
        self.assertEqual((model.state, model.session), ("STARTING", SESSION_ID))
        self.assertIsNone(model.receive(status(state="RUNNING", session=SESSION_ID)))
        self.assertEqual((model.state, model.session), ("RUNNING", SESSION_ID))

    def test_t_ser_03_requires_manual_confirmation_correlated_status_and_allowlisted_profile(self):
        model = ControlSession()
        model.connect()
        with self.assertRaises(ValueError):
            model.confirm(10.0)
        model.receive(hello())
        self.assertEqual(model.instance, INSTANCE)
        self.assertEqual(tuple(model.profiles), (PROFILE,))
        with self.assertRaises(ValueError):
            model.command("start", 10.0, profile=PROFILE)
        query = self.request(model.confirm(10.1), "status")
        model.receive(status("reply", id="old-query", ok=True))
        with self.assertRaises(ValueError):
            model.command("start", 10.2, profile=PROFILE)
        model.receive(status("reply", id=query, ok=True))
        for rejected in ("unconfigured-profile", "../profile"):
            with self.subTest(profile=rejected), self.assertRaises(ValueError):
                model.command("start", 10.2, profile=rejected)
        start = self.request(model.command("start", 10.2, profile=PROFILE), "start",
                             profile=PROFILE)
        self.assertNotEqual(start, query)
        with self.assertRaises(ValueError):
            model.command("status", 10.3)
        with self.assertRaises(ValueError):
            model.command("start", 10.3, profile=PROFILE)

    def test_t_ser_03_stop_ack_reports_pending_and_uses_only_the_current_session(self):
        model = self.confirmed()
        with self.assertRaises(ValueError):
            model.command("stop", 10.1)
        self.begin(model)
        stop = self.request(model.command("stop", 10.2), "stop", session=SESSION_ID)
        self.assertFalse(model.stop_pending)
        self.assertIsNone(model.receive(status("reply", id=stop, ok=True, state="RUNNING",
                                               session=SESSION_ID, stop_pending=True)))
        self.assertTrue(model.stop_pending)
        self.assertEqual(model.state, "RUNNING")
        self.assertIsNone(model.final)
        self.assertIsNone(model.receive(status(state="DRAINING", session=SESSION_ID,
                                               stop_pending=True, processed_samples=16000)))
        self.assertEqual(model.state, "DRAINING")

    def test_t_ser_03_timeout_blocks_commands_and_does_not_autoretry(self):
        model = self.confirmed()
        start = self.request(model.command("start", 10.1, profile=PROFILE), "start",
                             profile=PROFILE)
        self.assertIsNone(model.poll(1000.0))
        self.assertTrue(model.error)
        self.assertIsNone(model.receive(status("reply", id=start, ok=True, state="STARTING",
                                               session=SESSION_ID)))
        with self.assertRaises(ValueError):
            model.command("start", 1000.1, profile=PROFILE)
        self.assertIsNone(model.poll(1001.0))
        self.assertIsNone(model.receive(hello(), now=1002.0))
        recovery = self.request(model.confirm(1002.1), "status")
        self.assertNotEqual(recovery, start)
        self.assertIsNone(model.receive(status("reply", id=recovery, ok=True, outcome="COMPLETED")))
        self.assertIsNone(model.final)
        self.assertEqual(model.outcome, "UNKNOWN")

    def test_heartbeat_refreshes_only_confirmed_running_session_progress(self):
        model = self.confirmed()
        self.begin(model)
        model.receive(status("hello", state="RUNNING", session=SESSION_ID,
                             profiles=[PROFILE], processed_samples=8000))
        self.assertEqual(model.processed_samples, 8000)
        for session, progress in ((SESSION_ID, 7999), ("other-session", 12000),
                                  (SESSION_ID, 16001)):
            model.receive(status("hello", state="RUNNING", session=session,
                                 profiles=[PROFILE], processed_samples=progress))
            self.assertEqual(model.processed_samples, 8000)
        model.receive(status("hello", profiles=[PROFILE], outcome="COMPLETED"))
        self.assertEqual((model.state, model.session, model.outcome), ("RUNNING", SESSION_ID, None))

    def test_t_ser_03_disconnect_and_instance_change_invalidate_old_control(self):
        model = self.confirmed()
        self.begin(model)
        model.receive(frame("partial", session=SESSION_ID, text="以前的会话"))
        model.disconnect("fixture UART disconnected")
        with self.assertRaises(ValueError):
            model.command("stop", 10.2)
        model.connect()
        model.receive(hello("run-2"))
        with self.assertRaises(ValueError):
            model.command("start", 10.3, profile=PROFILE)
        self.assertFalse(model.partial)
        self.assertFalse(model.final)
        query = self.request(model.confirm(10.4), "status", "run-2")
        self.assertIsNone(model.receive(status("reply", id=query, ok=True)))
        self.assertIsNone(model.receive(status("reply", "run-2", id=query, ok=True)))
        with self.assertRaises(ValueError):
            model.command("start", 10.5, profile=PROFILE)
        self.assertIsNone(model.receive(hello("run-2")))
        fresh = self.request(model.confirm(10.6), "status", "run-2")
        self.assertNotEqual(fresh, query)
        self.assertIsNone(model.receive(status("reply", "run-2", id=fresh, ok=True)))
        self.request(model.command("start", 10.7, profile=PROFILE), "start", "run-2",
                     profile=PROFILE)

        replacement = self.confirmed()
        replacement.receive(hello("run-3"))
        with self.assertRaises(ValueError):
            replacement.command("start", 10.2, profile=PROFILE)
        self.request(replacement.confirm(10.3), "status", "run-3")

    def test_t_ser_03_bad_frame_requires_reconnect_before_control(self):
        model = self.confirmed()
        duplicate_version = b'{"v":1,"v":1,"type":"hello","instance":"run-1"}'
        self.assertIsNone(model.receive(Frame(data=duplicate_version)))
        self.assertTrue(model.error)
        self.assertIsNone(model.receive(hello()))
        with self.assertRaises(ValueError):
            model.confirm(10.2)
        with self.assertRaises(ValueError):
            model.command("status", 10.2)
        model.connect()
        self.assertIsNone(model.receive(hello()))
        self.request(model.confirm(10.3), "status")

    def test_t_ser_05_completion_only_after_ordered_final_and_success_and_only_once(self):
        model = self.confirmed()
        self.begin(model)
        self.assertIsNone(model.receive(frame("partial", session=SESSION_ID, text="串口")))
        self.assertEqual(model.partial, "串口")
        model.receive(frame("partial", session="other", text="错误会话文本"))
        self.assertEqual(model.partial, "串口")
        self.assertIsNone(model.receive(frame("partial", session=SESSION_ID, text="串口原型")))
        self.assertEqual(model.partial, "串口原型")
        model.receive(status(state="DRAINING", session=SESSION_ID))
        final = frame("final", session=SESSION_ID, text=FINAL_TEXT)
        self.assertIsNone(model.receive(final))
        self.assertEqual(model.final, FINAL_TEXT)
        self.assertIsNone(model.receive(frame("partial", session=SESSION_ID, text="迟到的预览")))
        self.assertEqual(model.final, FINAL_TEXT)
        success = status(state="READY", session=SESSION_ID, outcome="COMPLETED", processed_samples=16000)
        task = model.receive(success)
        self.assertIsNotNone(task)
        self.assertEqual(task.identity, (INSTANCE, SESSION_ID))
        self.assertEqual(task.text, FINAL_TEXT)
        for duplicate in (success, final, success):
            self.assertIsNone(model.receive(duplicate))

    def test_t_ser_05_empty_fault_and_missing_final_do_not_generate_a_completion(self):
        for label, text, state, outcome in (
            ("empty", "", "READY", "COMPLETED"),
            ("cleanup-failed", FINAL_TEXT, "FAULT", "FAILED"),
            ("conflicting-claimed-success", FINAL_TEXT, "FAULT", "COMPLETED"),
            ("missing-before-complete", None, "READY", "COMPLETED"),
        ):
            with self.subTest(case=label):
                model = self.confirmed()
                self.begin(model)
                model.receive(status(state="DRAINING", session=SESSION_ID))
                if text is not None:
                    self.assertIsNone(model.receive(frame("final", session=SESSION_ID, text=text)))
                final_state = status(state=state, session=SESSION_ID, outcome=outcome,
                                     processed_samples=16000)
                self.assertIsNone(model.receive(final_state))
                if text is None:
                    self.assertIsNone(model.receive(frame("final", session=SESSION_ID, text=FINAL_TEXT)))
                    self.assertIsNone(model.receive(final_state))
                if state == "FAULT":
                    self.assertEqual(model.final, FINAL_TEXT)
                    with self.assertRaises(ValueError):
                        model.command("start", 10.3, profile=PROFILE)


if __name__ == "__main__":
    unittest.main()
