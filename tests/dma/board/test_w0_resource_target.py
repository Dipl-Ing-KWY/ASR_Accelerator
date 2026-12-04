"""Exercise the durable worker and actual resource launch Tcl using HOST doubles."""

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time
import tkinter
import unittest
from unittest.mock import patch

from test_w0_smp_staged_launch import MOCK, ROOT

sys.path.insert(0, str(ROOT / "scripts/verification"))
import run_w0_resource_target as target


class ResourceTclTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=ROOT / "build")
        self.addCleanup(directory.cleanup)
        self.run = Path(directory.name)
        self.tcl = tkinter.Tcl()
        self.tcl.eval(MOCK)
        self.tcl.setvar("registers(cpsr)", 0x8000005F)
        self.tcl.eval(r"""
            set w0_resource_launch_fixture 1
            set calls {}
            set drop_context 0
            set abort_step 0
            set pcap_after_tail 0
            proc connect {args} {
                if {$args ne {-url tcp:localhost:3121}} {error {not the exact loopback URL}}
                lappend ::calls connect
            }
            proc disconnect {} {lappend ::calls disconnect}
            proc configparams {name} {
                if {$name ne "force-mem-accesses"} {error {wrong XSDB option}}
                return 0
            }
            proc fpga {arg} {
                if {$::target ne "PL" || $arg ne "-state"} {error {not a read-only EOS query}}
                return {FPGA is configured}
            }
            proc targets {args} {
                switch -exact -- [lindex $args 2] {
                    {name == "APU"} {set ::target APU}
                    {name =~ "*xc7z020*"} {set ::target PL}
                    {name =~ "*Cortex-A9*#0"} {set ::target CPU0}
                    default {error {unexpected target}}
                }
            }
            set mapped 0
            proc memmap {args} {
                if {$::target ne "APU"} {error {wrong map context}}
                switch -exact -- $args {
                    -list {
                        if {!$::mapped} {return {No memory regions currently set for the active target during this session}}
                        return "0x43c40000  0x64  0x0  1 \n    properties {Alignment 4}"
                    }
                    {-addr 0x43c40000 -size 0x64 -flags 1 -alignment 4} {set ::mapped 1}
                    {-addr 0x43c40000 -clear} {set ::mapped 0}
                    default {error {wrong map flags}}
                }
            }
            array set words {0xf8000240 0 0xf8000900 15 0xf8007000 0x4e00e07f 0xf800700c 0xf802000f
                0x00017e00 0xf8000c06 0x000150f0 0x43c00c02
                0x43c40000 0x4d4a5631 0x43c40004 0xf6060002 0x43c40008 0xf6064001 0x43c4000c 1
                0x43c40014 0 0x43c40018 0 0x43c40048 0 0x43c4004c 0 0x43c40060 0x00010000}
            rename mrd fixture_mrd
            proc mrd {args} {
                if {$::target eq "APU"} {
                    set addr [lindex $args end-1]
                    if {$args ne [list -address-space AP0 -size w $addr 1] || ($addr < 0xf0000000 && !$::mapped)} {
                        error {incorrect AP0 word transaction}
                    }
                    return [format {%08x: %08x} $addr $::words($addr)]
                }
                return [fixture_mrd {*}$args]
            }
            rename stpi fixture_stpi
            proc stpi {args} {
                fixture_stpi {*}$args
                if {$::drop_context} {error {Invalid context}}
                if {$::abort_step} {close [open [file join $::env(W0_SMP_RUN_DIR) abort] w]}
                if {$::pcap_after_tail && $::registers(pc) == 0xe3e4} {set ::words(0xf8007014) 0}
            }
        """)
        self.tcl.call("source", str(target.TCL))
        self.tcl.setvar("env(W0_SMP_RUN_DIR)", str(self.run))
        self.tcl.setvar("env(W0_SMP_DEADLINE_MS)", str(int((time.time() + 40) * 1000)))
        self.addCleanup(self.tcl.eval, "unset env(W0_SMP_RUN_DIR) env(W0_SMP_DEADLINE_MS)")
        payloads = []
        (self.run / "inputs").mkdir()
        for name, addr in target.ADDRESSES.items():
            data = name.encode("ascii") + b"\x00\xff"
            (self.run / "inputs" / name).write_bytes(data)
            payloads.extend((name, "0x" + addr, len(data), hashlib.sha256(data).hexdigest()))
        self.tcl.setvar("w0resource::payloads", tuple(payloads))
        self.tcl.createcommand("fixture_sha", lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest())
        self.tcl.eval("proc hash_file {path digest} {if {[fixture_sha $path] ne $digest} {error {bad hash}}}")

    def launch(self):
        try:
            self.tcl.call("w0resource::main", (target.CONSENT,))
        except tkinter.TclError as error:
            return self.tcl.getvar("calls"), str(error)
        return self.tcl.getvar("calls"), None

    def test_cpsr_drift_stops_before_writes(self):
        self.tcl.setvar("registers(cpsr)", 0x4000005F)
        calls, error = self.launch()
        self.assertIn("cpsr differs", error)
        self.assertEqual(calls, ("connect",))

    def test_exact_run42_transfer_geometry(self):
        for start, count, chunks, last in ((0x0A100000, 5070032, 155, ("0x0a5d0000", "w", 5940, 23760)),
                                           (0x0B000000, 14826, 2, ("0x0b0039e8", "b", 2, 2)),
                                           (0x0B010000, 6501, 2, ("0x0b011964", "b", 1, 1))):
            plan = self.tcl.call("transfer_chunks", start, count)
            self.assertEqual((len(plan) // 4, plan[-4:]), (chunks, last))

    def test_positive_single_connection_readback_and_resume(self):
        (self.run / "allow-entry").write_text(self.run.name)
        calls, error = self.launch()
        self.assertIsNone(error)
        self.assertEqual(calls.count("connect"), 1)
        self.assertEqual(calls.count("con"), 1)
        self.assertEqual(sum(call.startswith("step ") for call in calls), 7)
        self.assertEqual(calls[-7:], ("rwr cpsr 400001d3", "rwr r0 00000000", "rwr r1 ffffffff",
                                     "rwr r2 0b000000", "rwr pc 0a100000", "con", "disconnect"))
        for name in target.ADDRESSES:
            self.assertEqual((self.run / "readback" / name).read_bytes(), (self.run / "inputs" / name).read_bytes())

    def test_pcap_mask_unchanged(self):
        self.tcl.setvar("words(0xf8007014)", 0xC0000A30)
        calls, error = self.launch()
        self.assertEqual(calls, ("connect",))
        self.assertIn("PCAP", error)

    def test_pcap_drift_after_tail_blocks_ddr_writes(self):
        self.tcl.setvar("pcap_after_tail", 1)
        calls, error = self.launch()
        self.assertIn("PCAP", error)
        self.assertEqual(calls[-1], "step e3e0")
        self.assertFalse(any(call.startswith("mwr") for call in calls))

    def test_invalid_context_after_step_stops_without_retry(self):
        self.tcl.setvar("drop_context", 1)
        calls, error = self.launch()
        self.assertEqual(calls, ("connect", "rwr cpsr 400001df", "step e3c8"))
        self.assertEqual(error, "Invalid context")

    def test_abort_after_step_prevents_further_actions(self):
        self.tcl.setvar("abort_step", 1)
        calls, error = self.launch()
        self.assertEqual(calls, ("connect", "rwr cpsr 400001df", "step e3c8"))
        self.assertIn("expired or aborted", error)

    def test_corrupt_readback_never_enters(self):
        (self.run / "allow-entry").write_text(self.run.name)
        self.tcl.setvar("corrupt", 1)
        calls, error = self.launch()
        self.assertIn("bad hash", error)
        self.assertNotIn("con", calls)


class WorkerFixtureTest(unittest.TestCase):
    def run_worker(self, fault=None):
        directory = tempfile.TemporaryDirectory(dir=ROOT / "build")
        self.addCleanup(directory.cleanup)
        path = Path(directory.name)
        run = path / "sample"
        run.mkdir()
        lock = path / "active"
        lock.write_text(run.name)
        source = path / "bundle"
        source.mkdir()
        data = b"fixture"
        (source / "zImage").write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        payloads = {"zImage": ("0a100000", len(data), digest)}

        class FakeChild:
            def __init__(self, pid):
                self.pid = pid
                self.status = None

            def poll(self):
                return self.status

        receiver = FakeChild(1)

        def fake_child(command, output, **options):
            if output.name == "uart.log":
                raw = run / "uart.raw.log"
                raw.write_bytes(data)
                output.write_text(f"RECEIVE_ONLY_READY {raw}\nOBSERVED_SMP_UART_ONLY sha256={digest}\n")
                return receiver
            pairs = [f"W0_BATCH {name} PASS checked" for name in target.batch.COLD]
            output.write_text("\n".join((*pairs, target.TAIL_MARKER,
              f"PA_READBACK address=0a100000 bytes={len(data)} sha256={digest}", target.WAIT_MARKER)) + "\n")
            (run / "readback").mkdir()
            (run / "readback/zImage").write_bytes(b"corrupt" if fault == "hash" else data)
            return FakeChild(2)

        def wait(child, log, **options):
            if options.get("ready"):
                self.assertTrue(options["ready"]())
                if child.pid == 2 and fault == "receiver":
                    receiver.status = 2
                if child.pid == 2 and fault == "timeout":
                    raise TimeoutError("fixture no progress")
                return None
            if child.pid == 2:
                self.assertEqual((run / "allow-entry").read_text().strip(), run.name)
                with log.open("a") as stream:
                    stream.write(f"{target.RESUME_MARKER}\nRESOURCE_XSDB_END\n")
            return 0

        result = {"checks": {name: {"status": "PASS"} for name in target.observation.GROUPS}}
        with (patch.object(target.retry, "LOCK", lock), patch.object(target, "BUNDLE", source),
              patch.object(target, "verify_local", return_value=payloads), patch.object(target, "command"),
              patch.object(target.retry, "open_child", side_effect=fake_child) as calls,
              patch.object(target.retry, "deadline_wait", side_effect=wait),
              patch.object(target.batch, "resources", return_value=result) as parser):
            self.assertEqual(target.worker(run), 2 if fault else 0)
        self.assertEqual(calls.call_count, 2)
        status = json.loads((run / "result.json").read_bytes())
        if fault:
            parser.assert_not_called()
            self.assertTrue(lock.exists())
            self.assertTrue((run / "abort").exists())
            self.assertFalse((run / "allow-entry").exists())
            self.assertFalse(status["entry_granted"])
            self.assertEqual(status["status"], "BLOCKED")
        else:
            parser.assert_called_once()
            self.assertFalse(lock.exists())
            self.assertEqual(status["status"], "PASS")

    def test_ready_readback_release_and_one_capture(self):
        self.run_worker()

    def test_lost_receiver_corrupt_hash_and_timeout_withhold_entry_and_keep_fence(self):
        for fault in ("receiver", "hash", "timeout"):
            with self.subTest(fault=fault):
                self.run_worker(fault)

    def test_single_start_command_and_offline_inspect(self):
        directory = tempfile.TemporaryDirectory(dir=ROOT / "build")
        self.addCleanup(directory.cleanup)
        base = Path(directory.name)
        lock = base / "active"
        with (patch.multiple(target.retry, BASE=base, LOCK=lock), patch.object(target, "verify_local"),
              patch.object(target.retry, "open_child") as child):
            child.return_value.pid = 123
            with patch.object(sys, "argv", ["target", target.CONSENT]):
                self.assertEqual(target.main(), 0)
            child.assert_called_once()
            run_id = lock.read_text().strip()
            self.assertEqual(child.call_args.args[0][-2:], ["--worker", run_id])
            with patch.object(sys, "argv", ["target", "--inspect-run", run_id]):
                self.assertEqual(target.main(), 0)
            child.assert_called_once()


if __name__ == "__main__":
    unittest.main()
