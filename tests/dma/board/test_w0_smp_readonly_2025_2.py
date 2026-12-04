"""Model Vivado's Cortex PA-only and separate APU MEM-AP memory contexts."""

from pathlib import Path
import tkinter
import unittest


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts/verification/w0_smp_readonly_2025_2.tcl"
MOCK = r"""
set target unknown
set reads {}
set messages {}
set pa_available 1
set ap_available 1
set scuread 1
array set words {
    0x00014000 0x15de6 0x00017e3c 0xf8f00c06 0xf800025c 0 0xf8000244 0
    0xf8000910 0x18 0xf8006054 1 0xf8005000 0x1c0 0xf8f02100 0 0xf800000c 1
    0xf8000170 0x300600 0xf8000108 0x36008 0xf800010c 0x3f 0xf8000178 0
    0xf8f00000 2 0xf8f00004 1 0xf8f00040 0x100000 0xf8f00044 0xffe00000
    0xe3c8 0xee070f15 0xe3cc 0xee070fd5 0xe3d0 0xf57ff04f 0xe3d4 0xf57ff06f
    0xe3d8 0xe3a04000 0xe3dc 0xee014f10 0xe3e0 0xf57ff06f 0xe3e4 0xe320f002
}
proc connect {} {}
proc disconnect {} {}
proc jtag {what} {return {210512180081 23727093}}
proc targets {action option filter} {
    if {$action ne "-set" || $option ne "-filter"} {error {unexpected target action}}
    switch $filter {
        {name == "APU"} {set ::target APU}
        {name =~ "*Cortex-A9*#0"} {set ::target CPU0}
        default {error {unknown target}}
    }
}
proc state {} {
    if {$::target ne "CPU0"} {error {APU is not a processor context}}
    return {Stopped: (Breakpoint)}
}
proc rrd {option reg args} {
    if {$::target ne "CPU0" || $option ne "-no-bits"} {error {wrong register context}}
    switch $reg {
        pc {return {pc: e3c8}}
        cpsr {return {cpsr: 4000005f}}
        sp {return {sp: ffff5ff0}}
        cp15 {
            switch [lindex $args 0] {
                1 {return {sctlr: 08c51879 actlr: 00000047}}
                2 {return {ttbr0: 0001404b ttbcr: 00000000}}
                3 {return {dacr: ffffffff}}
            }
        }
    }
    error {unknown register}
}
proc mrd {args} {
    set address [lindex $args end-1]
    if {[lindex $args end] != 1} {error {expected single word}}
    set options [lrange $args 0 end-2]
    if {$options eq {-arm-ap 0}} {set options {-address-space AP0}}
    if {$::target eq "CPU0" && $options eq {-address-space AP0}} {
        error {unknown or ambiguous address space "AP0": must be PA}
    }
    if {$::target eq "CPU0" && $options eq {-address-space PA} && !$::pa_available} {
        error {CPU PA read unavailable}
    }
    if {$::target eq "APU"} {
        if {$options ne {-address-space AP0} || !$::ap_available} {error {MEM-AP unavailable}}
        if {$address ni {0xf800025c 0xf8000170 0xf8000108 0xf800010c 0xf8000178}} {
            error {unexpected APU access}
        }
    }
    if {$address in {0xf8f00000 0xf8f00004 0xf8f00040 0xf8f00044 0xf8f02100}} {
        if {$options ne {} || !$::scuread || $::target ne "CPU0"} {error {private CPU path unavailable}}
    }
    lappend ::reads [list $::target {*}$options $address]
    return [format {%08x: %08x} $address $::words($address)]
}
proc puts {args} {lappend ::messages [lindex $args end]}
proc exit {rc} {set ::status $rc}
"""


class ReadonlyTest(unittest.TestCase):
    def run_guard(self, args, setup=""):
        tcl = tkinter.Tcl()
        tcl.eval(MOCK)
        tcl.eval(setup)
        tcl.setvar("argv", args)
        tcl.call("source", str(SCRIPT))
        return int(tcl.getvar("status")), tcl.eval("set messages"), tcl.eval("set reads")

    def test_exact_legacy_ap0_failure_on_cpu(self):
        tcl = tkinter.Tcl()
        tcl.eval(MOCK)
        tcl.eval("set target CPU0")
        for syntax in ("-arm-ap 0", "-address-space AP0"):
            with self.subTest(syntax=syntax), self.assertRaisesRegex(tkinter.TclError, "must be PA"):
                tcl.eval(f"mrd {syntax} 0xf800025c 1")

    def test_cpu_target_preflight_never_uses_ap0(self):
        status, messages, reads = self.run_guard("--preflight --sd-absent")
        self.assertEqual(status, 0, messages)
        self.assertIn("launch_unqualified", messages)
        self.assertIn("CPU0 -address-space PA 0x00017e3c", reads)
        self.assertIn("CPU0 0xf8f00040", reads)
        self.assertNotIn("AP0", reads)

    def test_private_context_unavailable_or_translation_changes_stop(self):
        for setup in ("set scuread 0", "set pa_available 0", "set words(0x00017e3c) 0",
                      "set words(0xf8f00040) 0", "set words(0xf8000244) 0x22"):
            with self.subTest(setup=setup):
                status, messages, reads = self.run_guard("--preflight --sd-absent", setup)
                self.assertEqual(status, 1)
                self.assertNotIn("OBSERVED_SMP_PREFLIGHT", messages)
                self.assertNotIn("AP0", reads)

    def test_linux_clock_only_uses_apu_mem_ap(self):
        status, messages, reads = self.run_guard("--linux-clock --sd-absent",
                                                 "set words(0xf8000108) 0x36000")
        self.assertEqual(status, 0, messages)
        self.assertIn("OBSERVED_FCLK0_PS_REGISTER_ONLY", messages)
        self.assertIn("APU -address-space AP0 0xf8000170", reads)
        self.assertNotIn("CPU0", reads)
        self.assertNotIn("0xf8f000", reads)

    def test_linux_readback_rejects_50_mhz_gate_bypass_and_missing_mem_ap(self):
        for setup in ("set words(0xf8000170) 0x600600", "set words(0xf8000178) 1",
                      "set words(0xf8000108) 0x36010", "set ap_available 0"):
            with self.subTest(setup=setup):
                self.assertEqual(self.run_guard("--linux-clock --sd-absent", setup)[0], 1)


if __name__ == "__main__":
    unittest.main()
