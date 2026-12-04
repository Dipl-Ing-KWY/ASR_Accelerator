"""Exercise the actual Tcl gate with local debugger command doubles."""
from pathlib import Path
import tkinter
import unittest


SCRIPT = (Path(__file__).resolve().parents[3] / "scripts" / "verification"
          / "w0_ps_entry_transition.tcl")
CONFIRM = "--confirm-cold-fsbl-only-sd-absent"
RESET = ("mwr", "0xf8000244", "0x02")
CLOCK = ("mwr", "0xf8000244", "0x22")
LOCK = ("mwr", "0xf8000004", "0x767b")
UNLOCK = ("mwr", "0xf8000008", "0xdf0d")

DEBUGGER = r"""
array set words {
    0xf800000c 1 0xf8000244 0 0xf800025c 0 0xf8000170 0x300600
    0xf8000108 0x36008 0xf800010c 0x3f 0xf8000178 0 0xf8006054 1
    0xf8000910 0x18 0xf8005000 0x1c0 0xf8f02100 0 0x00014000 0x15de6
    0xe3c8 0xee070f15 0xe3cc 0xee070fd5 0xe3d0 0xf57ff04f
    0xe3d4 0xf57ff06f 0xe3d8 0xe3a04000 0xe3dc 0xee014f10
    0xe3e0 0xf57ff06f 0xe3e4 0xe320f002
}
set chain {210512180081 23727093}
set pc 0xe3c8
set cpsr 0x4000005f
set sctlr 0x08c51879
set ttbr0 0x1404b
set dacr 0xffffffff
set corrupt_step -1
set drop_reset 0
set mutations {}
set connection_count 0
set reads {}
set messages {}
proc connect {} {incr ::connection_count}
proc disconnect {} {}
proc jtag {what} {return $::chain}
proc targets {args} {}
proc state {} {return {Stopped: (Step)}}
proc exit {rc} {set ::status $rc}
proc puts {args} {lappend ::messages [lindex $args end]}
proc mrd {option ap address count} {
    if {$option ne "-arm-ap" || $ap != 0 || $count != 1} {error {not an AP0 word read}}
    lappend ::reads $address
    return [format {%08x: %08x} $address $::words($address)]
}
proc mwr {option ap address value} {
    if {$option ne "-arm-ap" || $ap != 0} {error {not an AP0 word write}}
    lappend ::mutations [list mwr $address $value]
    switch $address {
        0xf8000008 {set ::words(0xf800000c) 0}
        0xf8000004 {set ::words(0xf800000c) 1}
        0xf8000244 {
            if {!$::drop_reset} {set ::words($address) $value}
        }
        default {error {unexpected PS write}}
    }
}
proc rrd {option reg args} {
    if {$option ne "-no-bits"} {error {expected raw register response}}
    switch $reg {
        pc {return [format {pc: %08x} $::pc]}
        cpsr {return [format {cpsr: %08x} $::cpsr]}
        sp {return {sp: ffff5ff0}}
        cp15 {
            switch [lindex $args 0] {
                1 {return [format {sctlr: %08x  actlr: 00000047} $::sctlr]}
                2 {return [format {ttbr0: %08x ttbcr: 00000000} $::ttbr0]}
                3 {return [format {dacr: %08x} $::dacr]}
            }
        }
    }
    error {unrecognized debug register}
}
proc rwr {reg value} {
    lappend ::mutations [list rwr $reg $value]
    if {$reg ne "cpsr"} {error {unexpected core register write}}
    set ::cpsr $value
}
proc stpi {args} {
    lappend ::mutations [list stpi [format %04x $::pc]]
    if {$::pc == $::corrupt_step} {incr ::pc 8; return}
    if {$::pc == 0xe3dc} {set ::sctlr 0xc50078}
    incr ::pc 4
}
"""


class TransitionTest(unittest.TestCase):
    def run_gate(self, args, setup=""):
        tcl = tkinter.Tcl()
        tcl.eval(DEBUGGER)
        tcl.eval(setup)
        tcl.setvar("argv", " ".join(args))
        tcl.call("source", str(SCRIPT))
        mutations = [tuple(tcl.splitlist(row)) for row in tcl.splitlist(tcl.eval("set mutations"))]
        reads = tcl.splitlist(tcl.eval("set reads"))
        self.assertTrue(all(int(address, 16) < 0xfffffe00 for address in reads))
        return int(tcl.getvar("status")), mutations, " ".join(tcl.splitlist(tcl.getvar("messages")))

    def test_preflight_has_no_mutations(self):
        status, writes, msg = self.run_gate(["--preflight"])
        self.assertEqual((status, writes), (0, []))
        self.assertIn("PREFLIGHT_ONLY", msg)

    def test_requires_confirmation_and_fingerprint(self):
        for args, setup in [
            (["--cpu1-stop"], ""),
            (["--cpu1-stop", CONFIRM], 'set chain "210512180081 wrong"'),
            (["--cpu1-stop", CONFIRM], "set pc 0xe3cc"),
            (["--cpu1-stop", CONFIRM], "set words(0xf800025c) 5"),
            (["--cpu1-stop", CONFIRM], "set words(0xf8000244) 0x01"),
            (["--cpu1-stop", CONFIRM], "set words(0xf800000c) 0"),
        ]:
            with self.subTest(args=args, setup=setup):
                self.assertEqual(self.run_gate(args, setup)[:2], (1, []))

    def test_cpu1_sequence_and_failed_readback(self):
        args = ["--cpu1-stop", CONFIRM]
        self.assertEqual(self.run_gate(args)[:2], (0, [UNLOCK, RESET, CLOCK, LOCK]))
        self.assertEqual(self.run_gate(args, "set drop_reset 1")[:2],
                         (1, [UNLOCK, RESET, LOCK]))

    def test_tail_rejects_bad_containment_translation_and_opcode(self):
        args = ["--cpu0-tail", CONFIRM]
        self.assertEqual(self.run_gate(args)[:2], (1, []))
        for setup in [
            "set ttbr0 0x18000", "set dacr 0", "set words(0x00014000) 0",
            "set words(0xe3dc) 0", "set words(0xf8f02100) 1",
        ]:
            with self.subTest(setup=setup):
                self.assertEqual(self.run_gate(args, "set words(0xf8000244) 0x22; " + setup)[:2],
                                 (1, []))

    def test_tail_steps_stop_before_wfe_and_never_report_linux_abi(self):
        status, writes, msg = self.run_gate(["--cpu0-tail", CONFIRM], "set words(0xf8000244) 0x22")
        self.assertEqual(status, 0)
        self.assertEqual(writes, [("rwr", "cpsr", "0x400001df")]
                         + [("stpi", f"{pc:04x}") for pc in range(0xe3c8, 0xe3e4, 4)])
        self.assertIn("linux_abi_unqualified", msg)

    def test_unexpected_post_step_pc_stops_without_retry(self):
        status, writes, _ = self.run_gate(["--cpu0-tail", CONFIRM],
                                          "set words(0xf8000244) 0x22; set corrupt_step 0xe3cc")
        self.assertEqual((status, writes), (1, [("rwr", "cpsr", "0x400001df"),
                                               ("stpi", "e3c8"), ("stpi", "e3cc")]))


if __name__ == "__main__":
    unittest.main()
