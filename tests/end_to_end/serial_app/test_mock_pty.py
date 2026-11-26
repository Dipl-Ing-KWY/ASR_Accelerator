"""T-SER-02/03/04 against the Stage B mock process on a POSIX PTY."""

import json
import os
import re
import subprocess
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

if os.name == "posix":
    import pty
    import select


BIN = os.environ.get("SERIAL_MOCK_BIN")
PROFILE = "mock_finite_1s"
FRAME_BYTES = 16 * 1024
CONTROL_BYTES = 1024
GOLDEN_FINAL = "串口原型有限会话。"


def encode(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def unique_object(pairs):
    out = {}
    for name, value in pairs:
        if name in out:
            raise AssertionError(f"duplicate field in outbound frame: {name}")
        out[name] = value
    return out


def bad_constant(value):
    raise AssertionError(f"nonfinite JSON constant in outbound frame: {value}")


class Peer:
    """Independent LF parser and observer, sharing no production framing code."""

    def __init__(self, master, process, diagnostics):
        self.master = master
        self.process = process
        self.diagnostics = diagnostics
        self.buffer = bytearray()
        self.events = []
        self.hello = self.wait(lambda item: item.get("type") == "hello")
        self.instance = self.hello["instance"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", self.instance):
            raise AssertionError("invalid process instance")

    def read(self, until):
        while b"\n" not in self.buffer:
            left = max(0, until - time.monotonic())
            if not select.select([self.master], [], [], left)[0]:
                return None
            chunk = os.read(self.master, 4096)
            if not chunk:
                raise AssertionError("serial peer closed unexpectedly")
            self.buffer.extend(chunk)
            if b"\n" not in self.buffer and len(self.buffer) >= FRAME_BYTES:
                raise AssertionError("outbound frame exceeded 16 KiB before delimiter")
        end = self.buffer.index(b"\n") + 1
        raw = bytes(self.buffer[:end])
        del self.buffer[:end]
        if end > FRAME_BYTES:
            raise AssertionError("outbound frame exceeded 16 KiB")
        event = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                           parse_constant=bad_constant)
        if not isinstance(event, dict) or type(event.get("v")) is not int or event["v"] != 1:
            raise AssertionError(f"unexpected outbound frame: {event!r}")
        if self.events and event.get("instance") != self.events[0].get("instance"):
            raise AssertionError("board changed instance while its process remained open")
        if event.get("type") == "partial" and end > CONTROL_BYTES:
            raise AssertionError("oversized partial escaped the one-KiB preview bound")
        self.events.append(event)
        return event

    def wait(self, predicate, after=0, timeout=5):
        for event in self.events[after:]:
            if predicate(event):
                return event
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            event = self.read(until)
            if event is None:
                break
            if predicate(event):
                return event
        raise AssertionError(f"timed out awaiting serial frame; observed {self.events[after:]!r}"
                             f"; process status {self.process.poll()}")

    def observe(self, seconds):
        before = len(self.events)
        until = time.monotonic() + seconds
        while time.monotonic() < until and self.read(until) is not None:
            pass
        return self.events[before:]

    def command(self, operation, request_id, **fields):
        return {"v": 1, "instance": self.instance, "id": request_id, "op": operation, **fields}

    def write(self, raw):
        until = time.monotonic() + 5
        view = memoryview(raw)
        while view:
            if not select.select([], [self.master], [], max(0, until - time.monotonic()))[1]:
                raise AssertionError("timed out writing serial fixture")
            count = os.write(self.master, view)
            view = view[count:]

    def send(self, operation, request_id, **fields):
        self.write(encode(self.command(operation, request_id, **fields)) + b"\n")
        return self.reply(request_id)

    def reply(self, request_id):
        return self.wait(lambda item: item.get("type") == "reply" and item.get("id") == request_id)

    def state(self, name, after=0):
        return self.wait(lambda item: item.get("type") == "state" and item.get("state") == name,
                         after=after)

    def disconnect(self):
        os.close(self.master)
        self.master = None
        result = self.process.wait(timeout=5)
        self.diagnostics.seek(0)
        return result, self.diagnostics.read()


@contextmanager
def mock_peer(scenario=None):
    master, slave = pty.openpty()
    os.set_blocking(master, False)
    peer = None
    try:
        args = [str(Path(BIN).resolve()), "--mock-pty", os.ttyname(slave)]
        if scenario is not None:
            args += ["--scenario", scenario]
        with tempfile.TemporaryFile() as diagnostics:
            process = subprocess.Popen(args, stdout=diagnostics, stderr=diagnostics)
            try:
                peer = Peer(master, process, diagnostics)
                yield peer
            except AssertionError as exc:
                diagnostics.seek(0)
                raise AssertionError(
                    f"{exc}; subprocess diagnostics {diagnostics.read()[-4096:]!r}") from exc
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
    finally:
        if peer is None or peer.master is not None:
            os.close(master)
        os.close(slave)


@unittest.skipUnless(os.name == "posix" and BIN, "set SERIAL_MOCK_BIN on a POSIX host")
class MockPtyTests(unittest.TestCase):
    def test_second_session_state_does_not_report_previous_completion(self):
        with mock_peer() as peer:
            first = self.start(peer)
            peer.wait(lambda event: event["type"] == "state" and
                      event["session"] == first and event["outcome"] == "COMPLETED")
            accepted = peer.send("start", "second-start", profile=PROFILE)
            self.assertIs(accepted["ok"], True)
            second = accepted["session"]
            self.assertNotEqual(first, second)
            for phase in ("RUNNING", "DRAINING"):
                state = peer.wait(lambda event: event["type"] == "state" and
                                  event["session"] == second and event["state"] == phase)
                self.assertIsNone(state["outcome"])
            peer.wait(lambda event: event["type"] == "state" and
                      event["session"] == second and event["outcome"] == "COMPLETED")

    def expect_ready(self, peer):
        self.assertEqual(peer.hello["state"], "READY")
        self.assertIsNone(peer.hello["session"])
        self.assertEqual(peer.hello["profiles"], [PROFILE])
        self.assertEqual(peer.hello["stop_policy"], "finish_finite_window")

    def assert_rejected(self, event, code):
        self.assertIs(event["ok"], False)
        self.assertEqual(event["error"], code)

    def start(self, peer):
        started = peer.send("start", "start", profile=PROFILE)
        self.assertIs(started["ok"], True)
        self.assertEqual(started["state"], "STARTING")
        self.assertRegex(started["session"], r"^[A-Za-z0-9_-]{1,64}$")
        self.assertEqual((started["selected_window_samples"], started["sample_rate_hz"]),
                         (16000, 16000))
        self.assertEqual(started["stop_policy"], "finish_finite_window")
        return started["session"]

    def test_t_ser_02_framing_validation_and_command_size(self):
        with mock_peer() as peer:
            self.expect_ready(peer)
            valid = encode(peer.command("status", "split"))
            peer.write(valid[:8])
            self.assertFalse(any(event.get("id") == "split" for event in peer.observe(0.2)))
            peer.write(valid[8:] + b"\r")
            self.assertFalse(any(event.get("id") == "split" for event in peer.observe(0.2)))
            peer.write(b"\n")
            self.assertIs(peer.reply("split")["ok"], True)

            valid = encode(peer.command("status", "exact-cap"))
            peer.write(valid.ljust(CONTROL_BYTES - 1) + b"\n")
            self.assertIs(peer.reply("exact-cap")["ok"], True)
            bad_start = encode(peer.command("start", "oversized", profile=PROFILE))
            for name, raw in (
                ("over-cap", bad_start.ljust(CONTROL_BYTES) + b"\n"),
                ("over-frame", bad_start.ljust(FRAME_BYTES) + b"\n"),
                ("duplicate", bad_start[:-1] + b',"pr\\u006ffile":"mock_finite_1s"}\n'),
                ("malformed", bad_start[:-1] + b"\n"),
                ("invalid-utf8", bad_start[:-1] + b',"noise":"\xff"}\n'),
            ):
                with self.subTest(input=name):
                    offset = len(peer.events)
                    peer.write(raw + encode(peer.command("status", f"after-{name}")) + b"\n")
                    status = peer.reply(f"after-{name}")
                    self.assertEqual((status["ok"], status["state"]), (True, "READY"))
                    self.assertTrue(any(event.get("error") == "INVALID_REQUEST"
                                        for event in peer.events[offset:]))
                    self.assertFalse(any(event.get("type") == "final" or event.get("state") == "STARTING"
                                         for event in peer.events[offset:]))

            self.assert_rejected(peer.send("start", "unknown", profile=PROFILE, path="external"),
                                 "INVALID_REQUEST")
            self.assert_rejected(peer.send("start", "wrong-profile", profile="not-configured"),
                                 "UNSUPPORTED_PROFILE")
            self.assert_rejected(peer.send("start", "old-version", profile=PROFILE, v=0),
                                 "UNSUPPORTED_VERSION")
            self.assert_rejected(peer.send("start", "old-instance", profile=PROFILE, instance="old-run"),
                                 "INSTANCE_MISMATCH")
            status = peer.send("status", "still-idle")
            self.assertEqual((status["state"], status["session"], status["stop_pending"]),
                             ("READY", None, False))

    def test_t_ser_03_running_stop_keeps_the_finite_window_and_final_order(self):
        with mock_peer("normal") as peer:
            self.expect_ready(peer)
            session = self.start(peer)
            self.assertEqual(peer.state("RUNNING")["session"], session)
            self.assert_rejected(peer.send("start", "parallel", profile=PROFILE), "BUSY")
            self.assert_rejected(peer.send("stop", "wrong-session", session="another-session"),
                                 "SESSION_MISMATCH")
            self.assertIs(peer.send("stop", "stop", session=session)["ok"], True)
            self.assertIs(peer.send("stop", "repeated-stop", session=session)["ok"], True)
            pending = peer.send("status", "pending")
            self.assertEqual((pending["state"], pending["session"], pending["stop_pending"]),
                             ("RUNNING", session, True))
            self.assertEqual((pending["selected_window_samples"], pending["sample_rate_hz"]),
                             (16000, 16000))
            self.assertIs(type(pending["processed_samples"]), int)
            self.assertTrue(0 <= pending["processed_samples"] <= 16000)
            peer.state("DRAINING")
            completed = peer.wait(lambda item: item.get("type") == "state" and
                                  item.get("outcome") == "COMPLETED")
            self.assertEqual((completed["state"], completed["session"]), ("READY", session))
            finals = [row for row in peer.events if row["type"] == "final"]
            self.assertEqual(len(finals), 1)
            final = finals[0]
            self.assertEqual(final["session"], session)
            self.assertEqual(final["text"], GOLDEN_FINAL)
            self.assertLess(peer.events.index(final), peer.events.index(completed))
            status = peer.send("status", "finished")
            self.assertEqual((status["state"], status["outcome"], status["stop_pending"]),
                             ("READY", "COMPLETED", False))
            self.assertNotIn("text", status)
            self.assertFalse(any(row["type"] in {"final", "partial"}
                                 for row in peer.events[peer.events.index(final) + 1:]))
            self.assert_rejected(peer.send("stop", "finished-stop", session=session),
                                 "SESSION_MISMATCH")

    def test_t_ser_03_new_process_does_not_replay_or_reuse_an_instance(self):
        with mock_peer() as first:
            self.expect_ready(first)
            old_instance = first.instance
            self.start(first)
            first.state("RUNNING")
        with mock_peer() as second:
            self.expect_ready(second)
            self.assertNotEqual(second.instance, old_instance)
            another_hello = second.wait(lambda item: item.get("type") == "hello", after=1, timeout=4)
            self.assertEqual((another_hello["state"], another_hello["session"]), ("READY", None))
            self.assert_rejected(second.send("start", "stale-reconnect", profile=PROFILE,
                                             instance=old_instance), "INSTANCE_MISMATCH")
            self.assertEqual(second.send("status", "observe-reconnect")["state"], "READY")
            self.assertFalse(any(item["type"] in {"final", "partial"} for item in second.events))

    def test_t_ser_04_disconnect_leaves_the_mock_source_finishing_locally(self):
        with mock_peer() as peer:
            session = self.start(peer)
            peer.state("RUNNING")
            self.assertEqual(peer.send("status", "before-disconnect")["state"], "RUNNING")
            result, diagnostics = peer.disconnect()
            self.assertNotEqual(result, 0, "serial link loss went unreported")
            endings = [line for line in diagnostics.splitlines() if line.startswith(b"mock source ended:")]
            self.assertEqual(len(endings), 1, diagnostics)
            self.assertIn(f'session={session} outcome="COMPLETED"'.encode(), endings[0])
            self.assertIn(b"serial link lost; no active mock source remains", diagnostics)

    def test_mock_binary_rejects_a_non_pty_path(self):
        run = subprocess.run([str(Path(BIN).resolve()), "--mock-pty", os.devnull],
                             capture_output=True, timeout=5, check=False)
        self.assertNotEqual(run.returncode, 0)
        self.assertEqual(run.stdout, b"")
        self.assertIn(b"PTY", run.stderr)

    def test_t_ser_04_errors_never_emit_completed(self):
        for scenario, expected_error, expected_state in (
            ("source-fault", "SOURCE_ERROR", "FAULT"),
            ("cleanup-fault", "SOURCE_ERROR", "FAULT"),
            ("oversize", "OUTPUT_TOO_LARGE", "READY"),
        ):
            with self.subTest(scenario=scenario), mock_peer(scenario) as peer:
                session = self.start(peer)
                failure = peer.state(expected_state)
                self.assertEqual(failure["session"], session)
                self.assertEqual(failure["outcome"], "FAILED")
                status = peer.send("status", "after-fault")
                self.assertEqual((status["state"], status["outcome"]), (expected_state, "FAILED"))
                if expected_state == "FAULT":
                    self.assertFalse(peer.send("start", "blocked-after-fault", profile=PROFILE)["ok"])
                self.assertTrue(any(row.get("error") == expected_error for row in peer.events))
                self.assertFalse(any(row.get("outcome") == "COMPLETED" for row in peer.events))
                if scenario == "oversize":
                    self.assertIs(peer.state("DRAINING")["partial_suppressed"], True)
                    self.assertIs(status["partial_suppressed"], True)
                finals = [row for row in peer.events if row["type"] == "final"]
                if scenario != "cleanup-fault":
                    self.assertEqual(finals, [], "failed capture or oversized result emitted final")
                else:
                    self.assertEqual([row["text"] for row in finals], [GOLDEN_FINAL])
                    self.assertLess(peer.events.index(finals[0]), peer.events.index(failure))


if __name__ == "__main__":
    unittest.main()
