"""Exercise the sole permitted AP0 W0 transaction with Tcl host doubles."""

import tkinter
import unittest

from test_w0_cold_pl_witness import CONSENT, MOCK, ROOT, SCRIPT


class Ap0IdTest(unittest.TestCase):
    def setUp(self):
        self.tcl = tkinter.Tcl()
        self.tcl.eval(MOCK)
        self.tcl.call("source", str(SCRIPT))
        self.tcl.eval("set w0_ap0_fixture 1")
        self.tcl.call("source", str(ROOT / "scripts/verification/w0_ap0_id.tcl"))
        self.tcl.eval(r"""
            set configured 1
            set done 4
            set registers(pc) 0xe3c8
            set memory(0xf8000240) 0
            set memory(0xf8000900) 15
            set force 0
            set ap_map 0
            set report_alignment 4
            set reject 0
            set expired 0
            set fail_pin 0
            proc w0cold::pinned {file hash} {
                if {$::fail_pin} {error {hash mismatch}}
            }
            proc configparams {args} {
                if {$args ne {force-mem-accesses}} {error {attempt to change config}}
                return $::force
            }
            proc connect {args} {
                if {$args ne {-url tcp:localhost:3121}} {error {wrong connection}}
                lappend ::seen connect
            }
            proc memmap {args} {
                if {$::target ne "APU"} {error {wrong map context}}
                switch -exact -- $args {
                    -list {
                        if {!$::ap_map} {return {No memory regions currently set for the active target during this session}}
                        return "Address             Size      Offset    Flags   FileName\n=======             ====      ======    =====   ========\n0x43c40000          0x4       0x0       1                           \n    properties [list [dict create Alignment $::report_alignment]]"
                    }
                    {-addr 0x43c40000 -size 4 -flags 1 -alignment 4} {
                        set ::ap_map 1
                        lappend ::seen map
                    }
                    {-addr 0x43c40000 -clear} {
                        set ::ap_map 0
                        lappend ::seen clear
                    }
                    default {error {unsafe map extent or flags}}
                }
            }
            rename mrd previous_mrd
            proc mrd {args} {
                if {$args eq {-address-space AP0 -size w 0xf800025c 1} && $::target eq "APU"} {
                    return [previous_mrd -address-space AP0 0xf800025c 1]
                }
                if {[lindex $args end-1] == 0x43c40000} {
                    if {$args ne {-address-space AP0 -size w 0x43c40000 1} ||
                        $::target ne "APU" || !$::ap_map} {error {unsafe W0 read}}
                    lappend ::seen ap0_read_one_word
                    if {$::expired} {set ::w0cold::deadline 0}
                    if {$::reject} {error {server policy refused AP0}}
                    return [format {43C40000: %08X} $::memory(0x43c40000)]
                }
                return [previous_mrd {*}$args]
            }
        """)

    def run_stage(self):
        try:
            self.tcl.call("w0ap0::main", CONSENT)
        except tkinter.TclError as error:
            return self.tcl.getvar("seen"), str(error)
        return self.tcl.getvar("seen"), None

    def test_exact_single_ap0_read_and_clear(self):
        self.assertEqual(self.run_stage(), (("connect", "map", "ap0_read_one_word", "clear"), None))

    def test_refusal_and_wrong_id_stop_without_retry(self):
        for setup, message in (("set reject 1", "server policy refused AP0"),
                               ("set memory(0x43c40000) 0", "expected 4d4a5631")):
            with self.subTest(setup=setup):
                self.setUp()
                self.tcl.eval(setup)
                calls, error = self.run_stage()
                self.assertEqual(calls, ("connect", "map", "ap0_read_one_word", "clear"))
                self.assertIn(message, error)

    def test_late_response_has_no_followup_target_command(self):
        self.tcl.eval("set expired 1")
        calls, error = self.run_stage()
        self.assertEqual(calls, ("connect", "map", "ap0_read_one_word"))
        self.assertIn("deadline", error)

    def test_bad_preconditions_make_no_attempt(self):
        for setup in ("set fail_pin 1", "set force 1", "set ap_map 1", "set report_alignment 1",
                      "set memory(0xf800025c) 5", "set registers(pc) 0xe3c4",
                      "set memory(0xf8000170) 0x00600600", "set memory(0xf8000900) 0"):
            with self.subTest(setup=setup):
                self.setUp()
                self.tcl.eval(setup)
                calls, error = self.run_stage()
                self.assertIsNotNone(error)
                self.assertNotIn("ap0_read_one_word", calls)
                if setup == "set fail_pin 1":
                    self.assertNotIn("connect", calls)


if __name__ == "__main__":
    unittest.main()
