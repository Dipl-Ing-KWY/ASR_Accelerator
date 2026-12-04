"""Exercise the clock-only Tcl entry point with no XSDB or hardware."""

from pathlib import Path
import tkinter
import unittest


SCRIPT = Path(__file__).resolve().parents[3] / "scripts/verification/w0_fsbl_clock_only.tcl"
FSBL = "a507af4e2ee974594cac4dfa940ce522c18c2180867d4eadfe02cfc3dced1e1f"


def run_mock(*, modes=(0, 0), ctrl=0x00300600, pll=0x00036008,
             lock=0x3f, gate=0, pc="pc: 0000e3c8", fingerprint=FSBL):
    tcl = tkinter.Tcl()
    calls = []
    reads = {"0xf800025c": iter(modes), "0xf8000170": iter([ctrl]),
             "0xf8000108": iter([pll]), "0xf800010c": iter([lock]),
             "0xf8000178": iter([gate])}
    tcl.eval("set argc 1; set argv {clock-only-fsbl.elf}")
    for builtin in ["after", "exec", "puts"]:
        tcl.call("rename", builtin, f"original_{builtin}")
    tcl.createcommand("after", lambda *args: "")
    tcl.createcommand("exec", lambda *args: fingerprint)
    tcl.createcommand("exit", lambda rc: tcl.setvar("result", rc))
    tcl.createcommand("puts", lambda *args: "")
    tcl.createcommand("jtag", lambda *args: "210512180081 23727093")
    tcl.createcommand("rrd", lambda *args: pc)
    tcl.createcommand("mrd", lambda address, count: f"{address}: {next(reads[address]):08x}")
    for name in ["connect", "targets", "stop", "dow", "bpadd", "con", "disconnect"]:
        def capture(*args, command=name):
            calls.append((command, *args))
            return ""
        tcl.createcommand(name, capture)
    tcl.call("source", str(SCRIPT))
    return int(tcl.getvar("result")), calls


class FsblClockOnlyTests(unittest.TestCase):
    def test_exact_qual_clock_only_sequence(self):
        rc, calls = run_mock()
        self.assertEqual(rc, 0)
        self.assertEqual([call[0] for call in calls],
                         ["connect", "targets", "stop", "dow", "bpadd", "con", "disconnect"])
        self.assertEqual(calls[4], ("bpadd", "-addr", "0xe3c8", "-type", "hw", "-temp"))
        self.assertEqual(calls[5], ("con", "-block", "-timeout", "8"))

    def test_sd_latch_rejected_before_halt_or_download(self):
        rc, calls = run_mock(modes=(5,))
        self.assertEqual(rc, 1)
        self.assertEqual([call[0] for call in calls], ["connect", "targets", "disconnect"])

    def test_wrong_elf_rejected_before_connect(self):
        self.assertEqual(run_mock(fingerprint="0" * 64), (1, []))

    def test_bad_handoff_or_clock_stops_and_never_resumes_again(self):
        for kwargs in [{"pc": "pc: 0000e4c8"}, {"ctrl": 0x00600600}, {"pll": 0x36010},
                       {"lock": 0}, {"gate": 1}, {"modes": (0, 0x10)}]:
            with self.subTest(**kwargs):
                rc, calls = run_mock(**kwargs)
                self.assertEqual(rc, 1)
                self.assertEqual([call[0] for call in calls[-2:]], ["stop", "disconnect"])
                self.assertEqual(sum(call[0] == "con" for call in calls), 1)


if __name__ == "__main__":
    unittest.main()
