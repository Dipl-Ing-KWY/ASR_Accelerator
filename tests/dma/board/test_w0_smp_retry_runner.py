"""Host-only checks of the detached supervisor, without XSDB or serial."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/verification"))
import run_w0_smp_retry as runner


class RetryRunnerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="smp retry ", dir=ROOT / "build")
        self.addCleanup(temp.cleanup)
        self.run = Path(temp.name)

    def test_strict_receipt_and_independent_saved_bytes(self):
        original = b"\x00\x10\xff"
        digest = hashlib.sha256(original).hexdigest()
        payload = self.run / "readback" / "sample"
        payload.parent.mkdir()
        payload.write_bytes(original)
        log = self.run / "xsdb.log"
        log.write_text(f"PA_READBACK address=0a100000 bytes=3 sha256={digest}\n"
                       "OBSERVED_THREE_PA_PAYLOADS_ONLY cpu0_still_halted\n")
        with patch.object(runner, "PAYLOADS", {"sample": ("0a100000", 3, digest)}):
            runner.verify_stage(self.run, "load", 0)
            with self.assertRaisesRegex(ValueError, "zero exit"):
                runner.verify_stage(self.run, "load", 2)
            payload.write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "saved PA readback"):
                runner.verify_stage(self.run, "load", 0)

    def test_timeout_marks_abort_and_retains_lock_without_terminating(self):
        lock = self.run / "active"
        lock.write_text(self.run.name)
        runner.record(self.run, "request.json", {"stage": "load"})

        class InFlight:
            pid = 1234

            def poll(self):
                return None

        with (patch.object(runner, "LOCK", lock),
              patch.object(runner, "verify_local_tools"),
              patch.object(runner, "open_child", return_value=InFlight()),
              patch.object(runner, "xsdb_command", return_value="not executed"),
              patch.object(runner, "deadline_wait", side_effect=TimeoutError("fixture"))):
            self.assertEqual(runner.live_worker(self.run), 2)
        self.assertTrue((self.run / "abort").is_file())
        self.assertTrue(lock.is_file())
        receipt = json.loads((self.run / "result.json").read_text())
        self.assertTrue(receipt["xsdb_client_exit_unconfirmed"])
        self.assertTrue(receipt["hardware_quiescence_unconfirmed"])

    def test_no_progress_timeout(self):
        log = self.run / "silent.log"
        log.touch()

        class Silent:
            def poll(self):
                return None

        with self.assertRaisesRegex(TimeoutError, "no-progress"):
            runner.deadline_wait(Silent(), log, total=3, idle=0.01)

    @unittest.skipUnless(os.name == "nt", "Windows detach and cmd quoting")
    def test_detached_pid_and_batch_arguments(self):
        batch = self.run / "fake xsdb.bat"
        script = self.run / "fake script.tcl"
        batch.write_text('@echo off\necho path=%~1 stage=%~2 custody=%~3\nexit /b 0\n')
        log = self.run / "fake.log"
        with patch.multiple(runner, XSDB=batch, TCL=script):
            child = runner.open_child(runner.xsdb_command("load"), log,
                                      creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
            self.assertGreater(child.pid, 0)
            self.assertEqual(runner.deadline_wait(child, log, total=10), 0)
        self.assertIn(f"path={script} stage=--load custody={runner.CUSTODY}", log.read_text())


if __name__ == "__main__":
    unittest.main()
