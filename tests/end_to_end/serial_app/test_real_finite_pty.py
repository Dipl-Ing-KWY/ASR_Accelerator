"""Independent Stage B real-finite subprocess checks over a Linux PTY.

These tests prove host process and protocol behavior only. A PTY has no USB
bridge, kernel console, carrier-detect, reset-line, UART-clock, or DMA hardware.
"""

import json
import os
import select
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


BIN = os.environ.get("SERIAL_REAL_BIN")
PROFILE = "navigator_mic_finite"
FINAL_TEXT = "独立有限会话。"
TEST_DIR = Path(__file__).resolve().parent
CHILD = TEST_DIR / "fake_finite_child.py"

if sys.platform.startswith("linux"):
    import pty


def encode(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def read_json_line(stream):
    return json.loads(stream.decode("utf-8"))


class PtyPeer:
    """Small independent JSONL observer; it does not import production framing."""

    def __init__(self, master, process):
        self.master = master
        self.process = process
        self.buffer = bytearray()
        self.events = []
        self.hello = self.wait(lambda row: row.get("type") == "hello")
        self.instance = self.hello["instance"]

    def read(self, deadline):
        while b"\n" not in self.buffer:
            remaining = max(0, deadline - time.monotonic())
            if not select.select([self.master], [], [], remaining)[0]:
                return None
            try:
                data = os.read(self.master, 4096)
            except OSError as exc:
                if exc.errno in (5, 9):
                    return None
                raise
            if not data:
                return None
            self.buffer.extend(data)
            if len(self.buffer) > 16 * 1024 and b"\n" not in self.buffer:
                raise AssertionError("unterminated serial frame exceeded 16 KiB")
        end = self.buffer.index(b"\n") + 1
        raw = bytes(self.buffer[:end])
        del self.buffer[:end]
        if end > 16 * 1024:
            raise AssertionError("serial frame exceeded 16 KiB")
        row = read_json_line(raw)
        if not isinstance(row, dict):
            raise AssertionError(f"non-object serial frame: {row!r}")
        if self.events and row.get("instance") != self.instance:
            raise AssertionError("instance changed within one app process")
        self.events.append(row)
        return row

    def wait(self, predicate, after=0, timeout=5):
        for row in self.events[after:]:
            if predicate(row):
                return row
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            row = self.read(deadline)
            if row is None:
                break
            if predicate(row):
                return row
        raise AssertionError(
            f"timed out waiting for serial frame; events={self.events[after:]!r}; "
            f"app_status={self.process.poll()}")

    def observe(self, duration):
        deadline = time.monotonic() + duration
        while time.monotonic() < deadline:
            if self.read(deadline) is None:
                break

    def write(self, value):
        raw = encode(value) + b"\n"
        view = memoryview(raw)
        deadline = time.monotonic() + 3
        while view:
            _, writable, _ = select.select([], [self.master], [], max(0, deadline-time.monotonic()))
            if not writable:
                raise AssertionError("timed out writing PTY command")
            count = os.write(self.master, view)
            view = view[count:]

    def command(self, operation, request_id, **kwargs):
        return {"v": 1, "instance": self.instance, "id": request_id,
                "op": operation, **kwargs}

    def send(self, operation, request_id, **kwargs):
        self.write(self.command(operation, request_id, **kwargs))
        return self.wait(lambda row: row.get("type") == "reply" and row.get("id") == request_id)

    def state(self, state, session=None):
        return self.wait(lambda row: row.get("type") == "state" and row.get("state") == state
                         and (session is None or row.get("session") == session))


class RuntimeHarness:
    def __init__(self, temp, mode="success"):
        self.root = Path(temp)
        self.gates = self.root / "gates"
        self.gates.mkdir(exist_ok=True)
        self.evidence = self.root / "child-evidence.jsonl"
        self.diagnostics = self.root / "runtime-diagnostics.log"
        self.app_stdout = self.root / "app-stdout.log"
        self.app_stderr = self.root / "app-stderr.log"
        self.mode = mode
        self.counter = 0

    def config(self):
        self.counter += 1
        path = self.root / f"runtime-{self.counter}.json"
        config = {
            "schema": "serial-real-runtime-v1",
            "profile": PROFILE,
            "helper_path": os.path.realpath(sys.executable),
            "helper_args": ["-u", str(CHILD), "--gate-dir", str(self.gates),
                            "--evidence", str(self.evidence), "--mode", self.mode,
                            "--label-prefix", "session-"],
            "diagnostics_path": str(self.diagnostics),
            "selected_window_samples": 16000,
            "sample_rate_hz": 16000,
            "stop_policy": "finish_finite_window",
        }
        path.write_text(json.dumps(config), encoding="utf-8")
        return path

    def open_app(self):
        master, slave = pty.openpty()
        os.set_blocking(master, False)
        serial_path = os.ttyname(slave)
        config_path = self.config()
        stdout = self.app_stdout.open("ab")
        stderr = self.app_stderr.open("ab")
        process = subprocess.Popen([str(Path(BIN).resolve()), "--mic-finite",
                                    str(config_path), serial_path],
                                   stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                   close_fds=True)
        stdout.close()
        stderr.close()
        peer = PtyPeer(master, process)
        return master, slave, process, peer

    def evidence_rows(self):
        if not self.evidence.exists():
            return []
        return [json.loads(line) for line in self.evidence.read_text(encoding="utf-8").splitlines()]

    def release(self, label):
        (self.gates / f"release-{label}").touch()

    def release_finite(self, label):
        (self.gates / f"finite-{label}").touch()

    def release_exit(self, label):
        (self.gates / f"exit-{label}").touch()

    def child_row(self, event, label):
        rows = [row for row in self.evidence_rows()
                if row["event"] == event and row["label"] == label]
        return rows[-1] if rows else None

    def close_link(self, master):
        try:
            os.close(master)
        except OSError:
            pass


@unittest.skipUnless(sys.platform.startswith("linux") and BIN,
                     "requires Linux PTY and SERIAL_REAL_BIN built with --mic-finite")
class RealFinitePtyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="serial-real-pty-")
        self.harness = RuntimeHarness(self.temp.name)
        self.addCleanup(self.temp.cleanup)

    def test_two_sessions_stop_disconnect_and_child_cleanup_gate(self):
        h = self.harness
        master, slave, app, peer = h.open_app()
        self.addCleanup(lambda: h.close_link(master))
        self.addCleanup(lambda: os.close(slave))
        self.addCleanup(lambda: self.stop_app(app))

        self.assertEqual(peer.hello.get("profiles"), [PROFILE])
        self.assertEqual(peer.hello.get("stop_policy"), "finish_finite_window")
        sessions = []
        for index in (1, 2):
            label = f"session-{index}"
            started = peer.send("start", f"start-{index}", profile=PROFILE)
            self.assertIs(started.get("ok"), True)
            session = started["session"]
            sessions.append(session)
            self.assertEqual(peer.state("RUNNING", session)["session"], session)
            child = self.wait_child(h, "start", label)

            stopped = peer.send("stop", f"stop-{index}", session=session)
            self.assertIs(stopped.get("ok"), True)
            pending = peer.send("status", f"pending-{index}")
            self.assertEqual((pending["state"], pending["session"], pending["stop_pending"]),
                             ("RUNNING", session, True))
            if index == 1:
                busy = peer.send("start", "parallel", profile=PROFILE)
                self.assertIs(busy.get("ok"), False)
                self.assertEqual(busy.get("error"), "BUSY")
            self.assertTrue(self.pid_alive(child["pid"]), "stop terminated finite child")
            self.assertIsNone(h.child_row("cleanup", label))
            self.assertFalse(any(row.get("outcome") == "COMPLETED" and
                                 row.get("session") == session for row in peer.events))

            self.assertFalse(any(row.get("type") == "final" and row.get("session") == session
                                 for row in peer.events))
            h.release_finite(label)
            final = peer.wait(lambda row: row.get("type") == "final" and row.get("session") == session)
            self.assertEqual(final.get("text"), FINAL_TEXT)
            # The gated child is still alive: final delivery alone cannot prove cleanup.
            self.assertTrue(self.pid_alive(child["pid"]))
            self.assertFalse(any(row.get("outcome") == "COMPLETED" and
                                 row.get("session") == session for row in peer.events))

            h.release(label)
            cleanup = self.wait_child(h, "cleanup", label)
            self.assertEqual(cleanup["pid"], child["pid"])
            self.assertTrue(self.pid_alive(child["pid"]), "child exited before explicit exit gate")
            self.assertFalse(any(row.get("outcome") == "COMPLETED" and
                                 row.get("session") == session for row in peer.events),
                             "cleanup evidence alone must not establish process exit")
            h.release_exit(label)
            completed = peer.wait(lambda row: row.get("type") == "state" and
                                   row.get("session") == session and
                                   row.get("outcome") == "COMPLETED")
            self.assertLess(peer.events.index(final), peer.events.index(completed))
            self.assertEqual(completed.get("state"), "READY")
            self.assertFalse(self.pid_alive(child["pid"]),
                             "COMPLETED arrived before the child was reaped")
            exit_row = h.child_row("exit", label)
            self.assertIsNotNone(exit_row)
            self.assertEqual(exit_row["status"], 0)

        self.assertNotEqual(sessions[0], sessions[1])
        self.assertEqual([row["label"] for row in h.evidence_rows() if row["event"] == "start"],
                         ["session-1", "session-2"])

        # Loss of the PTY is not a stop command. Let the current finite child finish;
        # a new app instance on a new PTY must not replay or start a session itself.
        third = peer.send("start", "disconnect-start", profile=PROFILE)
        self.assertIs(third.get("ok"), True)
        third_session = third["session"]
        child = self.wait_child(h, "start", "session-3")
        h.close_link(master)
        self.assertTrue(self.pid_alive(child["pid"]))
        h.release_finite("session-3")
        h.release("session-3")
        self.wait_child(h, "cleanup", "session-3")
        self.assertTrue(self.pid_alive(child["pid"]))
        self.assertIsNone(app.poll(), "app exited before child process exit")
        h.release_exit("session-3")
        app.wait(timeout=5)
        self.assertNotEqual(app.returncode, 0, "lost PTY was incorrectly reported as a clean transport exit")
        self.assertNotEqual(third_session, sessions[-1])

        master2, slave2, app2, peer2 = h.open_app()
        self.addCleanup(lambda: h.close_link(master2))
        self.addCleanup(lambda: os.close(slave2))
        self.addCleanup(lambda: self.stop_app(app2))
        self.assertEqual(peer2.hello.get("state"), "READY")
        self.assertIsNone(peer2.hello.get("session"))
        before = len([row for row in h.evidence_rows() if row["event"] == "start"])
        peer2.observe(0.3)
        self.assertEqual(len([row for row in h.evidence_rows() if row["event"] == "start"]), before)
        self.assertFalse(any(row.get("type") in {"partial", "final"} for row in peer2.events))
        self.assertEqual(peer2.send("status", "reconnect-status")["state"], "READY")

        self.assertEqual(h.app_stdout.read_bytes(), b"")
        diagnostics = h.diagnostics.read_text(encoding="utf-8")
        self.assertIn("fake-child-diagnostic", diagnostics)
        self.assertIn("fake-cleanup-complete", diagnostics)
        self.assertIn("root@fake-target:~#", diagnostics)
        self.assertNotIn("fake-child-diagnostic", h.app_stdout.read_text(encoding="utf-8"))
        self.assertNotIn("fake-child-diagnostic", h.app_stderr.read_text(encoding="utf-8"))
        self.assertNotIn("root@fake-target:~#", h.app_stdout.read_text(encoding="utf-8"))
        self.assertNotIn("root@fake-target:~#", h.app_stderr.read_text(encoding="utf-8"))
        for row in peer.events + peer2.events:
            self.assertNotIn("fake-child-diagnostic", json.dumps(row, ensure_ascii=False))
            self.assertNotIn("login:", json.dumps(row, ensure_ascii=False))
            self.assertNotIn("root@", json.dumps(row, ensure_ascii=False))

    def test_nonzero_child_exit_with_final_never_reports_completed(self):
        h = RuntimeHarness(self.temp.name, mode="exit-failure")
        self.harness = h
        master, slave, app, peer = h.open_app()
        self.addCleanup(lambda: h.close_link(master))
        self.addCleanup(lambda: os.close(slave))
        self.addCleanup(lambda: self.stop_app(app))
        started = peer.send("start", "start-fail", profile=PROFILE)
        session = started["session"]
        child = self.wait_child(h, "start", "session-1")
        h.release_finite("session-1")
        final = peer.wait(lambda row: row.get("type") == "final" and row.get("session") == session)
        h.release("session-1")
        self.wait_child(h, "cleanup", "session-1")
        self.assertTrue(self.pid_alive(child["pid"]))
        self.assertFalse(any(row.get("session") == session and row.get("outcome") == "COMPLETED"
                             for row in peer.events))
        h.release_exit("session-1")
        terminal = peer.wait(lambda row: row.get("type") == "state" and
                             row.get("session") == session and row.get("outcome") == "FAILED")
        self.assertEqual(terminal.get("state"), "FAULT")
        self.assertLess(peer.events.index(final), peer.events.index(terminal))
        self.assertFalse(any(row.get("session") == session and row.get("outcome") == "COMPLETED"
                             for row in peer.events))
        self.assertFalse(self.pid_alive(child["pid"]), "FAULT arrived before child was reaped")
        exit_row = h.child_row("exit", "session-1")
        self.assertEqual(exit_row["pid"], child["pid"])
        self.assertEqual(exit_row["status"], 7)

    def test_final_sample_watermark_must_match_selected_finite_window(self):
        h = RuntimeHarness(self.temp.name, mode="bad-watermark")
        self.harness = h
        master, slave, app, peer = h.open_app()
        self.addCleanup(lambda: h.close_link(master))
        self.addCleanup(lambda: os.close(slave))
        self.addCleanup(lambda: self.stop_app(app))
        started = peer.send("start", "start-watermark", profile=PROFILE)
        session = started["session"]
        child = self.wait_child(h, "start", "session-1")
        h.release_finite("session-1")
        h.release("session-1")
        self.wait_child(h, "cleanup", "session-1")
        self.assertTrue(self.pid_alive(child["pid"]))
        self.assertFalse(any(row.get("session") == session and row.get("outcome") == "COMPLETED"
                             for row in peer.events))
        h.release_exit("session-1")
        terminal = peer.wait(lambda row: row.get("type") == "state" and
                             row.get("session") == session and row.get("outcome") == "FAILED")
        self.assertEqual(terminal.get("state"), "FAULT")
        self.assertFalse(any(row.get("type") == "final" and row.get("session") == session
                             for row in peer.events),
                         "final with samples below the selected window was published")
        self.assertFalse(any(row.get("session") == session and row.get("outcome") == "COMPLETED"
                             for row in peer.events))
        self.assertFalse(self.pid_alive(child["pid"]), "FAULT arrived before child was reaped")
        self.assertEqual(h.child_row("exit", "session-1")["status"], 0)

    @staticmethod
    def wait_child(h, event, label, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            rows = [row for row in h.evidence_rows()
                    if row["event"] == event and row["label"] == label]
            if rows:
                return rows[-1]
            time.sleep(0.01)
        raise AssertionError(f"child evidence missing: {event}/{label}: {h.evidence_rows()!r}")

    @staticmethod
    def pid_alive(pid):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True

    def stop_app(self, app):
        for index in range(1, 9):
            self.harness.release(f"session-{index}")
            self.harness.release_finite(f"session-{index}")
            self.harness.release_exit(f"session-{index}")
        if app.poll() is None:
            app.send_signal(signal.SIGTERM)
            try:
                app.wait(timeout=3)
            except subprocess.TimeoutExpired:
                app.kill()
                app.wait(timeout=3)


if __name__ == "__main__":
    unittest.main()
