"""Host doubles for the cold FSBL branch, Xicom and read-only W0 checks."""

from pathlib import Path
import tempfile
import tkinter
import unittest


ROOT = Path(__file__).resolve().parents[3]
CONSENT = "--confirm-exclusive-cold-jtag-sd-absent"
SCRIPT = ROOT / "scripts/verification/w0_cold_pl_witness.tcl"
MOCK = r"""
set w0_cold_fixture 1
set seen {}
set target none
set configured 0
set done 0
set change_pc 0
set bad_test 0
set breakpoint 0
set resume_calls 0
array set registers {pc 0xe34c cpsr 0x4000005f sp 0xffff5ff0 r3 0xf8007000 r0 0}
array set memory {
    0xf800025c 0 0xf8000244 0 0xf8000170 0x00300600 0xf8000108 0x36008
    0xf800010c 0x3f 0xf8000178 0 0xf8006054 1 0xf8000240 0x01f33f0f 0xf8000900 0 0xf8007000 0x4e00e07f
    0x00014000 0x15de6 0x00017e00 0xf8000c06 0x000150f0 0x43c00c02
    0xe34c 0xe593300c 0xe350 0xe3130004 0xe354 0x1a000015 0xe3b0 0xebffd208
    0xe3c8 0xee070f15 0x43c40000 0x4d4a5631 0x43c40004 0xf6060002 0x43c40008 0xf6064001
    0x43c4000c 1 0x43c40014 0 0x43c40018 0 0x43c40048 0 0x43c4004c 0 0x43c40060 0x10000
}
proc connect {} {}
proc disconnect {} {}
proc jtag {what} {return {210512180081 23727093}}
proc targets {set filter expression} {
    switch $expression {
        {name =~ "*xc7z020*"} {set ::target PL}
        {name =~ "*Cortex-A9*#0"} {set ::target CPU0}
        {name == "APU"} {set ::target APU}
        default {error {unknown target}}
    }
}
proc fpga {args} {
    if {$::target ne "PL"} {error {wrong FPGA target}}
    if {$args eq "-state"} {
        return [expr {$::configured ? "FPGA is configured" : "FPGA is not configured"}]
    }
    if {$args ne {-file bitstream}} {error {unexpected FPGA command}}
    lappend ::seen program
    set ::configured 1
    if {!$::no_new_done} {set ::done 4}
    if {$::change_pc} {set ::registers(pc) 0}
}
set no_new_done 0
set running 0
proc state {} {return [expr {$::running ? "Running" : "Stopped: (Breakpoint)"}]}
proc stop {} {lappend ::seen stop; set ::running 0}
proc dow {name} {
    if {$::target ne "CPU0" || $name ne "fsbl"} {error {unexpected download}}
    lappend ::seen download
}
proc bplist {} {
    return [expr {$::breakpoint ? "pending breakpoint" : "No breakpoints currently set from this session"}]
}
proc bpadd {args} {
    if {[lrange $args 2 end] ne {-type hw -temp}} {error {unexpected breakpoint}}
    set ::breakpoint [lindex $args 1]
}
proc con {args} {
    if {$args ne {-block -timeout 8} || $::target ne "CPU0" || !$::breakpoint} {
        error {unbounded or wrong-target resume}
    }
    lappend ::seen [format {continue %x} $::breakpoint]
    set ::registers(pc) $::breakpoint
    if {$::breakpoint == 0xe3b4} {
        set ::memory(0xf8000240) 0
        set ::memory(0xf8000900) 15
    }
    set ::breakpoint 0
}
proc stpi {args} {
    if {$args ne {-timeout 3000} || $::target ne "CPU0"} {error {wrong step primitive}}
    set pc $::registers(pc)
    lappend ::seen [format {step %x} $pc]
    switch [format %x $pc] {
        e34c {set ::registers(r3) $::done; set ::registers(pc) 0xe350}
        e350 {if {!$::bad_test} {set ::registers(cpsr) 0x5f}; set ::registers(pc) 0xe354}
        e354 {set ::registers(pc) 0xe3b0}
        default {error {unexpected extra instruction}}
    }
}
proc rrd {flag name args} {
    if {$flag ne "-no-bits" || $::target ne "CPU0"} {error {wrong register context}}
    if {$name eq "cp15"} {
        switch [lindex $args 0] {
            1 {return {sctlr: 08c51879}}
            2 {return {ttbr0: 0001404b ttbcr: 00000000}}
            3 {return {dacr: ffffffff}}
        }
    }
    return [format {%s: %08x} $name $::registers($name)]
}
set w0mapped 0
proc memmap {args} {
    if {$args eq {-addr 0x43c40000 -size 0x64 -flags 1 -alignment 4}} {set ::w0mapped 1; return}
    if {$args eq {-addr 0x43c40000 -clear} && $::w0mapped} {set ::w0mapped 0; return}
    error {unapproved map}
}
proc mrd {args} {
    if {$::target eq "APU"} {
        if {$args ne {-address-space AP0 0xf800025c 1}} {error {unexpected prehalt read}}
        return [format {f800025c: %08x} $::memory(0xf800025c)]
    }
    if {$::target ne "CPU0" || [lindex $args end] != 1} {error {not one CPU0 word}}
    set address [lindex $args end-1]
    set mode [lrange $args 0 end-2]
    if {$address >= 0x43c40000 && $address < 0x43c50000} {
        if {$mode ne {} || !$::w0mapped} {error {wrong AXI memory context}}
        lappend ::seen [format {read %x} $address]
    }
    set value [expr {$address == 0xf800700c ? $::done : $::memory($address)}]
    return [format {%08x: %08x} $address $value]
}
proc puts {args} {}
"""


class ColdWitnessTest(unittest.TestCase):
    def setUp(self):
        self.tcl = tkinter.Tcl()
        self.tcl.eval(MOCK)
        self.tcl.call("source", str(SCRIPT))
        self.tcl.eval("""
            rename w0cold::pinned w0cold::real_pinned
            proc w0cold::pinned {file sha} {
                return [expr {[string match *.elf $file] ? "fsbl" : "bitstream"}]
            }
        """)

    def stage(self, mode, *args):
        self.tcl.setvar("arguments", (mode, CONSENT, *args))
        error = self.tcl.eval("set rc [catch {w0cold::main $arguments} reason]; set reason")
        return int(self.tcl.getvar("rc")), self.tcl.splitlist(self.tcl.eval("set seen")), error

    def receipt(self):
        directory = tempfile.TemporaryDirectory(dir=ROOT / "build")
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "program.log"
        digest = self.tcl.getvar("w0cold::bit")
        path.write_text(f"OBSERVED_COLD_PL_RELEASE bit_sha256={digest} pc=0000e3c8\n")
        return str(path)

    def test_prepare_stops_before_pcfg_load(self):
        self.assertEqual(self.stage("--prepare")[:2], (0, ("download", "continue e34c")))

    def test_post_program_reaches_branch_and_checks_release(self):
        self.assertEqual(self.stage("--program")[:2], (0, ("program", "step e34c", "step e350",
                                                           "step e354", "continue e3b4", "continue e3c8")))

    def test_eos_never_substitutes_for_processor_pcfg_done_or_state(self):
        for setup in ("set no_new_done 1", "set change_pc 1"):
            with self.subTest(setup=setup):
                self.setUp()
                self.tcl.eval(setup)
                self.assertEqual(self.stage("--program")[:2], (1, ("program",)))

    def test_sticky_done_before_program_does_not_replace_eos(self):
        self.tcl.eval("set configured 1; set done 4")
        self.assertEqual(self.stage("--program")[:2], (1, ()))

    def test_preexisting_sticky_done_is_allowed_with_eos_transition(self):
        self.tcl.eval("set done 4; set no_new_done 1")
        status, calls, _ = self.stage("--program")
        self.assertEqual((status, calls[0], calls[-1]), (0, "program", "continue e3c8"))

    def test_fsbl_bad_test_stops_before_post_config(self):
        self.tcl.eval("set bad_test 1")
        self.assertEqual(self.stage("--program")[:2], (1, ("program", "step e34c", "step e350")))

    def setup_witness(self):
        self.tcl.eval("set configured 1; set done 4; set registers(pc) 0xe3c8; "
                      "set memory(0xf8000240) 0; set memory(0xf8000900) 15")

    def test_witness_only_exact_register_reads(self):
        self.setup_witness()
        expected = tuple(f"read 43c400{offset}" for offset in ("00", "04", "08", "0c", "14", "18", "48", "4c", "60"))
        self.assertEqual(self.stage("--witness", self.receipt())[:2], (0, expected))

    def test_bad_release_or_mapping_never_reaches_axi(self):
        for variable in ("0xf8000240", "0xf8000900", "0xf8007000", "0x000150f0"):
            with self.subTest(variable=variable):
                self.setUp()
                self.setup_witness()
                self.tcl.setvar(f"memory({variable})", 1)
                self.assertEqual(self.stage("--witness", self.receipt())[:2], (1, ()))

    def test_first_wrong_identity_stops_axil_reads(self):
        self.setup_witness()
        self.tcl.eval("set memory(0x43c40000) 0")
        self.assertEqual(self.stage("--witness", self.receipt())[:2], (1, ("read 43c40000",)))

    def test_old_build_cannot_reach_idle_snapshot(self):
        self.setup_witness()
        self.tcl.eval("set memory(0x43c40004) 0xf6060001")
        self.assertEqual(self.stage("--witness", self.receipt())[:2],
                         (1, ("read 43c40000", "read 43c40004")))


if __name__ == "__main__":
    unittest.main()
