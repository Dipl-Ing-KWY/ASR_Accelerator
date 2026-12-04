"""Run the actual board-batch entry point with saved files and Tcl doubles."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts/verification/run_w0_board_batch.py"


class BoardBatchTest(unittest.TestCase):
    def run_batch(self, mode, *extra):
        scratch = tempfile.TemporaryDirectory(dir=ROOT / "build")
        self.addCleanup(scratch.cleanup)
        out = Path(scratch.name) / "batch"
        proc = subprocess.run([sys.executable, "-B", str(SCRIPT), mode, str(out), *extra], cwd=ROOT,
                              capture_output=True, text=True, timeout=16)
        self.assertTrue((out / "receipt.json").exists(), proc.stdout + proc.stderr)
        receipt = json.loads((out / "receipt.json").read_text())
        log = (out / "raw.log").read_text() if (out / "raw.log").exists() else ""
        return proc.returncode, {name: row["status"] for name, row in receipt["checks"].items()}, log, receipt

    def test_exact_one_session_and_all_nine_words(self):
        code, states, log, _ = self.run_batch("fixture")
        self.assertEqual(code, 0, log)
        self.assertEqual(set(states.values()), {"PASS"})
        self.assertEqual(log.count("FIXTURE_CONNECT"), 1)
        self.assertEqual(re.findall(r"W0_AP0_CHECK_WORD address=43c400(..)", log),
                         "00 04 08 0c 14 18 48 4c 60".split())

    def test_idle_mismatch_still_checks_independent_irq_source(self):
        code, states, log, _ = self.run_batch("fixture", "--scenario", "idle-mismatch")
        self.assertEqual((code, states["idle"], states["irq-source"], states["runner"]), (1, "FAIL", "PASS", "PASS"))
        self.assertEqual(log.count("FIXTURE_CONNECT"), 1)

    def test_clock_or_release_blocks_axi_but_peer_ps_group_runs(self):
        for scenario, failed, peer in (("clock-mismatch", "clock", "release"),
                                       ("release-mismatch", "release", "clock")):
            with self.subTest(scenario=scenario):
                code, states, log, _ = self.run_batch("fixture", "--scenario", scenario)
                self.assertEqual((code, states[failed], states[peer]), (1, "FAIL", "PASS"))
                self.assertEqual([states[key] for key in ("identity", "idle", "irq-source")], ["SKIP"] * 3)
                self.assertNotIn("W0_AP0_CHECK_BEGIN", log)

    def test_named_irq_recheck_skips_idle_and_keeps_guards(self):
        code, states, log, _ = self.run_batch("fixture", "--group", "irq-source")
        self.assertEqual((code, states["idle"], states["identity"], states["irq-source"]), (0, "SKIP", "PASS", "PASS"))
        self.assertEqual(re.findall(r"W0_AP0_CHECK_WORD address=43c400(..)", log), "00 04 08 0c 60".split())

    def test_transport_error_fences_later_checks(self):
        code, states, log, _ = self.run_batch("fixture", "--scenario", "transport-error")
        self.assertEqual((code, states["identity"], states["irq-source"], states["runner"]), (1, "FAIL", "SKIP", "FAIL"))
        self.assertEqual(log.count("W0_AP0_CHECK_BEGIN"), 1)
        self.assertNotIn("FIXTURE_DISCONNECT", log)

    def test_timeout_preserves_pid_without_retry(self):
        code, states, log, receipt = self.run_batch("fixture", "--scenario", "timeout", "--fixture-timeout", "1.5")
        # The fixture exits on its own. Let it release the Windows log handle before cleanup.
        self.addCleanup(time.sleep, 2)
        self.assertEqual((code, states["runner"], receipt["timeout"], receipt["child_exit"]), (1, "FAIL", True, None))
        self.assertGreater(receipt["pid"], 0)
        self.assertEqual(log.count("FIXTURE_CONNECT"), 1)
        self.assertEqual(log.count("W0_AP0_CHECK_BEGIN"), 1)
        self.assertNotIn("FIXTURE_DISCONNECT", log)

    def test_saved_evidence_preserves_scope(self):
        code, states, _, receipt = self.run_batch("evidence")
        self.assertEqual(code, 0, receipt)
        self.assertEqual([states[key] for key in ("smp", "ps-clock", "cold-pl", "resource-dt")], ["PASS"] * 4)
        self.assertEqual([states[key] for key in ("linux-ccf", "linux-irq", "linux-pool", "dma")], ["SKIP"] * 4)
        self.assertFalse(receipt["positive_attestation"])

    @unittest.skipUnless(os.name == "nt", "Windows launcher only")
    def test_windows_quoting_with_inert_batch(self):
        sys.path.insert(0, str(SCRIPT.parent))
        from run_w0_board_batch import CONSENT, windows_command

        with tempfile.TemporaryDirectory(dir=ROOT / "build", prefix="board paths ") as scratch:
            launcher = Path(scratch) / "fixture launcher.bat"
            script = Path(scratch) / "script path.tcl"
            launcher.write_text("@echo off\n@echo %~1\n@echo %~2\n@echo %~3\n")
            proc = subprocess.run(windows_command(launcher, script, ["boot"]), check=True,
                                  capture_output=True, text=True, timeout=5)
            self.assertEqual(proc.stdout.splitlines(), [str(script), CONSENT, "boot"])


if __name__ == "__main__":
    unittest.main()
