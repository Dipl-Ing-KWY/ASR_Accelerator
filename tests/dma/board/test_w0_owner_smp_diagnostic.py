"""Offline-only checks of the exact owner diagnostic profile."""

import hashlib
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import test_w0_resource_target as fixtures
import test_w0_one_job_evidence as one_job

import run_w0_one_job_target as target


class DiagnosticTcl(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.ResourceTclTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.tcl, self.run = fixture.tcl, fixture.run
        self.tcl.setvar("w0_owner_diagnostic_fixture", 1)
        self.tcl.call("source", str(target.DIAG_TCL))
        self.tcl.eval(r"""
            rename hash_file prior
            proc hash_file {path digest} {if {[fixture_sha $path] ne $digest} {error {bad hash}}}
            rename targets original_targets
            set peer {suspended 0 state_reason Running is_current 0}
            set duplicate 0
            proc targets {args} {
                if {$args eq {-target-properties}} {
                    lappend ::calls inventory
                    set cpu0 {name {ARM Cortex-A9 MPCore #0} parent_ctx apu is_current 1 suspended 1}
                    set cpu1 [dict merge {name {ARM Cortex-A9 MPCore #1} parent_ctx apu} $::peer]
                    if {$::duplicate} {return [list $cpu0 $cpu1 $cpu1]}
                    return [list $cpu0 $cpu1]
                }
                if {[string first #1 $args] >= 0} {error {CPU1 select forbidden}}
                original_targets {*}$args
            }
            set vector {0xea000049 0xea000025 0xea00002b}
            set slow 0
            rename mrd previous_mrd
            proc mrd {args} {
                if {[lindex $args end-1] in {0 0x0 0x00000000 0x4 0x8 0x00000004 0x00000008}} {
                    if {$args ne {-value 0x00000000 3} || $::target ne "CPU0"} {
                        error {unexpected low OCM transaction}
                    }
                    lappend ::calls vector
                    if {$::slow} {set ::env(W0_SMP_DEADLINE_MS) 1}
                    return $::vector
                }
                previous_mrd {*}$args
            }
        """)
        (self.run / "inputs/resource-observe.dtb").rename(self.run / "inputs/reference-one-job.dtb")
        plan = self.run / "owner-pa.txt"
        rows = []
        for name, addr in target.review.PAYLOADS.items():
            data = (self.run / "inputs" / name).read_bytes()
            rows.append(f"{name} {addr:08x} {len(data)} {hashlib.sha256(data).hexdigest()}\n")
        plan.write_bytes("".join(rows).encode("ascii"))
        self.tcl.setvar("env(W0_OWNER_PA_SHA256)", target.retry.sha(plan))
        self.addCleanup(self.tcl.eval, "unset env(W0_OWNER_PA_SHA256)")
        (self.run / "allow-entry").write_text(self.run.name)

    def launch(self, consent=target.DIAG_CONSENT):
        self.tcl.setvar("test_consent", consent)
        self.tcl.eval("set status [catch {owner_diagnostic_main [list $test_consent]} message]")
        return self.tcl.getvar("status"), self.tcl.getvar("message"), self.tcl.getvar("calls")

    def test_one_cpu0_vector_read_then_one_guarded_resume(self):
        rc, error, calls = self.launch()
        self.assertEqual(rc, 0, error)
        self.assertEqual(calls[:4], ("connect", "inventory", "vector", "rwr cpsr 400001df"))
        self.assertEqual(calls.count("vector"), 1)
        self.assertEqual(calls.count("con"), 1)

    def test_invalid_vector_blocks_before_tail_and_has_no_alternate_read(self):
        self.tcl.setvar("vector", "0xea000049 0xea000026 0xea00002b")
        rc, error, calls = self.launch()
        self.assertEqual(rc, 1)
        self.assertIn("vector mismatch", error)
        self.assertEqual(calls, ("connect", "inventory", "vector"))

    def test_duplicate_cpu1_blocks_before_vector(self):
        self.tcl.setvar("duplicate", 1)
        rc, error, calls = self.launch()
        self.assertEqual(rc, 1)
        self.assertIn("ambiguous", error)
        self.assertEqual(calls, ("connect", "inventory"))

    def test_suspended_cpu1_blocks_before_vector(self):
        self.tcl.setvar("peer", "suspended 1 state_reason Stopped is_current 0")
        rc, error, calls = self.launch()
        self.assertEqual(rc, 1)
        self.assertIn("ambiguous", error)
        self.assertEqual(calls, ("connect", "inventory"))

    def test_broken_low_identity_map_stops_before_inventory_or_vector(self):
        self.tcl.setvar("words(0x00014000)", 0)
        rc, error, calls = self.launch()
        self.assertEqual(rc, 1)
        self.assertEqual(error, "cold read transaction unresolved")
        self.assertEqual(calls, ("connect",))

    def test_expired_vector_read_stops_without_retry(self):
        self.tcl.setvar("slow", 1)
        rc, error, calls = self.launch()
        self.assertEqual(rc, 1)
        self.assertIn("expired", error)
        self.assertEqual(calls, ("connect", "inventory", "vector"))

    def test_standard_job_consent_cannot_launch_diagnostic(self):
        rc, _, calls = self.launch(target.CONSENT)
        self.assertEqual(rc, 1)
        self.assertEqual(calls, "")


class DiagnosticHost(unittest.TestCase):
    def test_pinned_inputs_without_opening_transport(self):
        diagnostic = target.Diagnostic(target.diagnostic_request())
        self.assertEqual(diagnostic.payloads["zImage"][1:], [
            5071232, "7d18e78f82592875637a278b3ece0f47555e8a23434dab0b0e6c6e7ae5510043"])
        with self.assertRaisesRegex(ValueError, "exact prior"):
            target.Diagnostic({**target.diagnostic_request(), "job_permit": True})

    def test_permit_refusal_with_no_fixture_fence(self):
        with tempfile.TemporaryDirectory(dir=target.retry.ROOT / "build") as directory:
            run = Path(directory)
            (run / "request.json").write_text(json.dumps(target.diagnostic_request()))
            with self.assertRaisesRegex(ValueError, "job permits are forbidden"):
                target.confirm(run, "0" * 64)
            self.assertEqual({p.name for p in run.iterdir()}, {"request.json"})

    def test_saved_console_semantics_and_receive_only_worker(self):
        oracle = one_job.OneJobEvidenceTest()
        oracle.setUp()
        expected = (oracle.fdt, oracle.phys, oracle.dma)
        raw = (oracle.text.split(target.checker.RETIRED)[0] + "ASR_W0_ONE_STOPPED no_retry\n").encode()
        self.assertEqual(target.verify_diagnostic_console(raw, expected), 47)
        for old, new in ((b"observed=1", b"observed=0"), (b"CPU_ONLINE=0-1", b"CPU_ONLINE=0"),
                         (b"CPU1: thread", b"CPU1: failed to come online\nCPU1: thread"),
                         (b"ASR_W0_ONE_STOPPED", b"ASR_W0_JOB_RETIRED gen=1\nASR_W0_ONE_STOPPED")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                target.verify_diagnostic_console(raw.replace(old, new), expected)

        with tempfile.TemporaryDirectory(dir=target.retry.ROOT / "build") as directory:
            run = Path(directory)
            payload = run / "synthetic-image"
            payload.write_bytes(b"fixture")
            worker = object.__new__(target.Diagnostic)
            worker.request = target.diagnostic_request()
            worker.expected = expected
            worker.sources = {"zImage": payload}
            worker.payloads = {"zImage": ["0a100000", 7, target.retry.sha(payload)]}

            def open_child(command, output, **kwargs):
                self.assertNotIn("-OneJobRun", command)
                self.assertEqual(output.name, "uart.log")
                self.assertIn("330", command)
                raise TimeoutError("fixture receiver setup failed")

            fake_lock = Mock()
            fake_lock.read_text.return_value = run.name
            with (patch.object(target.retry, "LOCK", fake_lock),
                  patch.object(target.resource, "verify_local", return_value=worker.payloads),
                  patch.object(target.retry, "open_child", side_effect=open_child) as start):
                self.assertEqual(target.resource.worker(run, worker), 2)
            start.assert_called_once()
            status = json.loads((run / "result.json").read_bytes())
            self.assertEqual((status["status"], status["job_permit"], status["entry_granted"]),
                             ("BLOCKED", False, False))
            self.assertFalse((run / "owner-ready.json").exists())


    def test_pass_is_a_diagnostic_receipt_only(self):
        oracle = one_job.OneJobEvidenceTest()
        oracle.setUp()
        raw = (oracle.text.split(target.checker.RETIRED)[0] + "ASR_W0_ONE_STOPPED no_retry\n").encode()
        with tempfile.TemporaryDirectory(dir=target.retry.ROOT / "build") as directory:
            run = Path(directory)
            worker = object.__new__(target.Diagnostic)
            worker.expected = (oracle.fdt, oracle.phys, oracle.dma)
            worker.payloads = {}
            (run / "uart.raw.log").write_bytes(raw)
            (run / "uart.log").write_text(f"OBSERVED_SMP_UART_ONLY sha256={hashlib.sha256(raw).hexdigest()}\n")
            markers = ("W0_CLOCK_NOMINAL_HZ 99999999", "W0_BATCH irq-source PASS checked", target.DIAG_CPU1,
                       target.DIAG_VECTOR, target.resource.TAIL_MARKER)
            xsdb = run / "xsdb.log"
            xsdb.write_text("\n".join((*markers, target.DIAG_VECTOR)))
            with self.assertRaisesRegex(ValueError, "duplicate"):
                worker.verify_pre_entry(run)
            xsdb.write_text("\n".join(markers))
            with patch.object(target.retry, "deadline_wait", return_value=0):
                result = {"job_permit": False}
                self.assertEqual(worker.finish(run, None, result, time.monotonic() + 1), 0)
            receipt = json.loads((run / "result.json").read_bytes())
            self.assertEqual((receipt["status"], receipt["cpu_online"], receipt["job_submitted"]),
                             ("DIAGNOSTIC_PASS", "0-1", False))
            self.assertNotIn("golden_int32", receipt)
            self.assertFalse(any((run / name).exists() for name in target.NO_PERMIT_FILES))


if __name__ == "__main__":
    unittest.main()
