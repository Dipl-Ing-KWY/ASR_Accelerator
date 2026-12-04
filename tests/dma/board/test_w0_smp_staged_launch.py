"""Exercise the actual staged launch Tcl with isolated XSDB command doubles."""

import hashlib
from pathlib import Path
import tempfile
import tkinter
import unittest


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts/verification/w0_smp_staged_launch.tcl"
CUSTODY = "--confirm-cold-fsbl-only-no-sd-no-competing-masters"
SERIAL = "--confirm-receive-only-console-ready"
MOCK = r"""
set w0_smp_launch_fixture 1
set calls {}
set target none
set breakpoints {No breakpoints currently set from this session}
set bad_step -1
set bad_reg {}
set corrupt 0
set sctlr 0x08c51879
array set registers {pc 0xe3c8 cpsr 0x4000005f sp 0xffff5ff0}
array set words {
    0xf800025c 0 0xf8000244 0 0xf8000910 0x18 0xf8006054 1
    0xf8000170 0x300600 0xf8000108 0x36008 0xf800010c 0x3f 0xf8000178 0
    0xf8f00000 3 0xf8f00004 0x511 0xf8f00040 0x100000 0xf8f00044 0xffe00000
    0xf8f02100 0 0xf8005000 0x1c0 0xf8f00628 0 0xf8007014 0x40000010 0xf8003000 0
    0xf8003d00 0 0xf8003e00 0x001e3071
    0xf8003100 0 0xf8003108 0 0xf8003110 0 0xf8003118 0
    0xf8003120 0 0xf8003128 0 0xf8003130 0 0xf8003138 0
    0x00014000 0x15de6 0x00017e3c 0xf8f00c06
    0xe3c8 0xee070f15 0xe3cc 0xee070fd5 0xe3d0 0xf57ff04f 0xe3d4 0xf57ff06f
    0xe3d8 0xe3a04000 0xe3dc 0xee014f10 0xe3e0 0xf57ff06f 0xe3e4 0xe320f002
}
proc connect {} {}
proc disconnect {} {}
proc jtag {what} {return {210512180081 23727093}}
proc targets {args} {
    if {$args ne {-set -filter {name =~ "*Cortex-A9*#0"}}} {error {not the CPU0 target}}
    set ::target CPU0
}
proc bplist {} {return $::breakpoints}
proc state {} {return {Stopped: (Step)}}
proc rrd {option reg args} {
    if {$::target ne "CPU0" || $option ne "-no-bits"} {error {wrong register context}}
    if {$reg eq "cp15"} {
        switch [lindex $args 0] {
            1 {return [format {sctlr: %08x actlr: 00000047 scr: 00000000} $::sctlr]}
            2 {return {ttbr0: 0001404b ttbcr: 00000000}}
            3 {return {dacr: ffffffff}}
        }
    }
    return [format {%s: %08x} $reg $::registers($reg)]
}
proc rwr {reg value} {
    lappend ::calls [format {rwr %s %08x} $reg $value]
    if {$reg ne $::bad_reg} {set ::registers($reg) $value}
}
proc stpi {args} {
    if {$args ne {-timeout 3000}} {error {incorrect step deadline}}
    set pc $::registers(pc)
    lappend ::calls [format {step %04x} $pc]
    if {$pc == $::bad_step} {error {injected step timeout}}
    if {$pc == 0xe3dc} {set ::sctlr 0}
    incr ::registers(pc) 4
}
proc con {args} {
    if {$args ne {}} {error {unexpected resume option}}
    lappend ::calls con
}
proc mrd {args} {
    set address [lindex $args end-1]
    set size [lindex $args end]
    set options [lrange $args 0 end-2]
    if {$options eq {-address-space PA -size b -bin}} {
        set bytes $::ram([scan $address %llx])
        if {$::corrupt} {return [string replace $bytes 0 0 x]}
        return [string range $bytes 0 [expr {$size - 1}]]
    }
    if {$size != 1 || $options ni {{} {-address-space PA}}} {error {invalid memory primitive}}
    if {$address >= 0xfffffe00} {error {protected OCM access}}
    if {$address >= 0xf8f00000 && $options ne {}} {error {SCU/L2 must use core context}}
    return [format {%08x: %08x} $address $::words($address)]
}
proc mwr {args} {
    if {[lrange $args 0 5] ne {-address-space PA -size b -bin -file}} {error {not a PA byte write}}
    lassign [lrange $args 6 end] path address count
    lappend ::calls [format {mwr %08x %d} $address $count]
    set file [open $path rb]
    set ::ram([scan $address %llx]) [read $file]
    close $file
    if {[string length $::ram([scan $address %llx])] != $count} {error {incorrect write count}}
}
set live_puts [info commands puts]
rename puts local_puts
proc puts {args} {
    if {[lindex $args 0] eq "-nonewline"} {local_puts {*}$args}
}
"""


class StagedLaunchTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / "build")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.tcl = tkinter.Tcl()
        self.tcl.eval(MOCK)
        self.tcl.call("source", str(SCRIPT))
        self.tcl.setvar("root", str(self.root))
        bundle = self.root / "build/w0-smp-diag-review-03"
        bundle.mkdir(parents=True)
        receipt = self.root / "build/w0-ram-board-preflight"
        receipt.mkdir()
        (receipt / "smp-preflight-2025-2.20261204-213520187.log").write_bytes(b"fixture")
        self.tcl.eval("rename hash_file original_hash_file")
        self.tcl.createcommand("fixture_hash_check", self.hash_check)
        self.tcl.eval("proc hash_file {path digest} {if {![fixture_hash_check $path $digest]} {error {bad hash}}}")
        payloads = []
        for name, addr in (("zImage", 0x0A100000), ("direct-smp-diag.dtb", 0x0B000000),
                           ("initrd.cpio.gz", 0x0B010000)):
            data = name.encode("ascii") + b"\x00\xff"
            (bundle / name).write_bytes(data)
            self.tcl.setvar(f"ram({addr})", data)
            payloads.extend((name, hex(addr), str(len(data)), hashlib.sha256(data).hexdigest()))
        self.tcl.setvar("payloads", " ".join(payloads))

    @staticmethod
    def hash_check(path, digest):
        return int(str(path).endswith(".log") or hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest)

    def stage(self, args):
        self.tcl.setvar("command_args", args)
        self.tcl.eval("set status [catch {main $command_args} message]")
        return int(self.tcl.getvar("status")), list(self.tcl.splitlist(self.tcl.eval("set calls")))

    def tail_done(self):
        self.tcl.eval("set registers(pc) 0xe3e4; set registers(cpsr) 0x400001df; set sctlr 0")

    def test_qualify_is_read_only(self):
        self.assertEqual(self.stage("--qualify --sd-absent"), (0, []))

    def test_tail_exact_steps_and_stops_before_wfe(self):
        self.assertEqual(self.stage(f"--cpu0-tail {CUSTODY}"), (0, ["rwr cpsr 400001df"]
                         + [f"step {pc:04x}" for pc in range(0xe3c8, 0xe3e4, 4)]))

    def test_tail_refuses_live_watchdog_dma_or_residual_breakpoint(self):
        for address, word in (("0xf8005000", 1), ("0xf8f00628", 1), ("0xf8003108", 1),
                              ("0xf8007014", 0), ("0xf8000244", 0x22), ("0x00014000", 0),
                              ("0xf8003d00", 1), ("0xf8003e00", 0)):
            with self.subTest(address=address):
                initial = self.tcl.getvar(f"words({address})")
                self.tcl.setvar(f"words({address})", word)
                self.assertEqual(self.stage(f"--cpu0-tail {CUSTODY}"), (1, []))
                self.tcl.setvar(f"words({address})", initial)
        self.tcl.setvar("breakpoints", "unexpected foreign breakpoint 0xe3c8")
        self.assertEqual(self.stage(f"--cpu0-tail {CUSTODY}"), (1, []))

    def test_failed_step_does_not_retry_or_load(self):
        self.tcl.eval("set bad_step 0xe3cc")
        self.assertEqual(self.stage(f"--cpu0-tail {CUSTODY}"),
                         (1, ["rwr cpsr 400001df", "step e3c8", "step e3cc"]))

    def test_exact_three_pa_byte_writes_no_resume(self):
        self.tail_done()
        self.assertEqual(self.stage(f"--load {CUSTODY}"),
                         (0, ["mwr 0a100000 8", "mwr 0b000000 21", "mwr 0b010000 16"]))

    def test_launch_rechecks_bytes_then_sets_entry_and_resumes_once(self):
        self.tail_done()
        self.assertEqual(self.stage(f"--launch {CUSTODY} {SERIAL}"),
                         (0, ["rwr cpsr 400001d3", "rwr r0 00000000", "rwr r1 ffffffff",
                              "rwr r2 0b000000", "rwr pc 0a100000", "con"]))

    def test_corruption_and_missing_confirmation_refuse_before_register_writes(self):
        self.tail_done()
        self.assertEqual(self.stage(f"--launch {CUSTODY}"), (1, []))
        self.tcl.eval("set corrupt 1")
        self.assertEqual(self.stage(f"--launch {CUSTODY} {SERIAL}"), (1, []))

    def test_register_write_readback_failure_prevents_resume(self):
        self.tail_done()
        self.tcl.eval("set bad_reg r2; set registers(r2) 0")
        status, calls = self.stage(f"--launch {CUSTODY} {SERIAL}")
        self.assertEqual((status, calls[-1]), (1, "rwr r2 0b000000"))
        self.assertNotIn("con", calls)


if __name__ == "__main__":
    unittest.main()
