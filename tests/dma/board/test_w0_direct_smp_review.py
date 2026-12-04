"""Static SMP RAM staging and read-only SCU guard host fixtures."""

from pathlib import Path
import shutil
import sys
import tempfile
import tkinter
import unittest


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/verification"))
from stage_w0_direct_smp_review import stage, secondary_entry, verify_layout


SOURCE = ROOT / "build/ffn3-builtin-ram-linux-02"
FSBL = ROOT / "build/w0-ram-board-preflight/identity/clock-only-fsbl.elf"
PREFLIGHT = ROOT / "scripts/verification/w0_smp_reset_preflight.tcl"


class LayoutTest(unittest.TestCase):
    @unittest.skipUnless(SOURCE.is_dir() and FSBL.is_file() and shutil.which("dtc"), "requires exact local artifacts and dtc")
    def test_exact_payload_and_smp_exclusions(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as directory:
            output = Path(directory) / "smp"
            manifest = stage(SOURCE, FSBL, output, "dtc")
            self.assertEqual(manifest["status"], "SMP_REVIEW_ONLY_DO_NOT_LOAD")
            self.assertEqual(manifest["layout"]["linux_smp_low_ocm_write"], (0, 12))
            self.assertEqual(manifest["layout"]["cpu1_target_physical"], 0x08101280)
            self.assertEqual(manifest["payload_sha256"]["direct-smp.dtb"],
                             "e30f65bd7be9aa44139cdcb882465e390bab9b2653e8bfcc60d50ce7f8d75d88")
            actual = (output / "direct-smp.dtb").read_bytes()
            base = (SOURCE / "fit-review/fdt.payload").read_bytes()
            for span in ((0, 4), (0x0F000000, 0x0F000004), (0x0B000000, 0x0B000004)):
                with self.subTest(span=span), self.assertRaisesRegex(ValueError, "overlap|occupied"):
                    verify_layout(base, actual, 0x08101280, [span])
            with self.assertRaisesRegex(ValueError, "unexpected effective"):
                verify_layout(base, actual.replace(b"earlycon", b"nosmp   "), 0x08101280)
            up = ROOT / "build/w0-direct-up-review/direct-up.dtb"
            if up.is_file():
                with self.assertRaisesRegex(ValueError, "unexpected effective"):
                    verify_layout(base, up.read_bytes(), 0x08101280)
            config = (SOURCE / "evidence/config.resolved").read_bytes()
            symbols = (SOURCE / "evidence/System.map").read_bytes()
            with self.assertRaisesRegex(ValueError, "SMP/cmdline"):
                secondary_entry(config.replace(b"CONFIG_SMP=y", b"# CONFIG_SMP is not set"), symbols)


DEBUGGER = r"""
set connected 0
set accesses {}
set chain {210512180081 23727093}
set pc e3c8
array set words {0xf800025c 0 0xf8000244 0 0xf8000910 0x18 0x00017e3c 0xf8f00c06
                 0xf8f00000 2 0xf8f00004 1 0xf8f00040 0x00100000 0xf8f00044 0xffe00000}
proc connect {} {incr ::connected}
proc disconnect {} {}
proc jtag {what} {return $::chain}
proc targets {args} {}
proc state {} {return {Stopped: (Breakpoint)}}
proc rrd {option reg} {return "pc: $::pc"}
proc mrd {address count} {
    if {$count != 1} {error {not a word read}}
    lappend ::accesses $address
    return [format {%08x: %08x} $address $::words($address)]
}
proc puts {args} {}
proc exit {rc} {set ::status $rc}
"""


class PreflightTest(unittest.TestCase):
    def run_guard(self, setup="", argv="--sd-absent"):
        tcl = tkinter.Tcl()
        tcl.eval(DEBUGGER)
        tcl.eval(setup)
        tcl.setvar("argv", argv)
        tcl.call("source", str(PREFLIGHT))
        return int(tcl.getvar("status")), tcl.splitlist(tcl.eval("set accesses"))

    def test_documented_scu_and_ocm_route(self):
        self.assertEqual(self.run_guard(), (0, ("0xf800025c", "0xf8000244", "0xf8000910", "0x00017e3c",
                                               "0xf8f00000", "0xf8f00004", "0xf8f00040", "0xf8f00044")))

    def test_refuses_missing_confirmation_or_changed_cpu(self):
        self.assertEqual(self.run_guard(argv=""), (1, ()))
        self.assertEqual(self.run_guard("set pc e3cc"), (1, ()))
        self.assertEqual(self.run_guard("set chain 210512180081"), (1, ()))

    def test_refuses_debugger_hold_single_cpu_or_ddr_redirect(self):
        for setup in ("set words(0xf8000244) 0x22", "set words(0xf8000910) 0x19", "set words(0x00017e3c) 0",
                      "set words(0xf8f00000) 0", "set words(0xf8f00004) 0",
                      "set words(0xf8f00040) 0", "set words(0xf8f00044) 0"):
            with self.subTest(setup=setup):
                self.assertEqual(self.run_guard(setup)[0], 1)


if __name__ == "__main__":
    unittest.main()
