"""Exercise the arithmetical placement gate and CPU1 sample-only guard."""

from pathlib import Path
import sys
import tkinter
import unittest


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/verification"))
from w0_direct_ram_bounds import bounds  # noqa: E402


class BoundsTests(unittest.TestCase):
    def test_synthetic_disjoint_geometry(self):
        result = bounds(0x09000000, 0x02000000, 0x3900, 0x03000000)
        self.assertEqual(result["status"], "ARITHMETIC_ONLY_PLACEMENT_UNQUALIFIED")
        self.assertEqual(result["computed_output"], 0x08008000)
        self.assertEqual(result["intervals"]["kernel_output_and_bss"], (0x08008000, 0x08C64710))
        self.assertEqual(result["intervals"]["zimage_stack_workspace_guard"], (0x09000000, 0x094EACE8))

    def test_reject_alias_relocation_overlap_alignment_and_wrap(self):
        fixtures = (
            ((0x02000000, 0x03000000, 40, 0x04000000), "DDR-only"),
            ((0x08100000, 0x03000000, 40, 0x04000000), "no-self-copy"),
            ((0x09000000, 0x03000000, 40, 0x094EA000), "overlap"),
            ((0x09000000, 0x03000003, 40, 0x04000000), "unaligned"),
            ((0xFFFFF000, 0x03000000, 40, 0x04000000), "wrapping"),
        )
        for args, reason in fixtures:
            with self.subTest(args=args), self.assertRaisesRegex(ValueError, reason):
                bounds(*args)

    def test_occupied_intersection_is_rejected_but_touching_is_allowed(self):
        args = (0x09000000, 0x02000000, 0x3900, 0x03000000)
        bounds(*args, occupied=[(0x094EACE8, 0x094EB000)])
        with self.assertRaisesRegex(ValueError, "occupied_0"):
            bounds(*args, occupied=[(0x094EACE7, 0x094EB000)])


def mock_sample(*, actlr=0x47, mode=0, readable=True, initially_running=True, changes_state=False):
    tcl = tkinter.Tcl()
    selected, sampled = 0, False
    calls = []
    tcl.setvar("argc", 1)
    tcl.setvar("argv", ("--sd-absent",))
    tcl.call("rename", "puts", "original_puts")
    tcl.createcommand("puts", lambda *args: "")
    tcl.createcommand("exit", lambda code: tcl.setvar("result", code))

    def bind(name, fn):
        def capture(*args):
            calls.append((name, selected))
            return fn(*args)
        tcl.createcommand(name, capture)

    def targets(*args):
        nonlocal selected
        selected = int("#1" in args[-1])
        return ""

    def rrd(*args):
        nonlocal sampled
        name = args[-1]
        if selected and name == "pc":
            sampled = True
            if not readable:
                return "cannot read running target"
        if name == "1":
            return f"actlr: {actlr:08x}  cpacr: 00f00000\nsctlr: 08c51879   sder: 00000000"
        value = {"pc": 0xe3c8 if selected == 0 else 0xfffffe00,
                 "cpsr": 0x4000005f, "sp": 0xffff5ff0}[name]
        return f"{name}: {value:08x}"

    memory = {0xf800025c: mode, 0xe3c8: 0xee070f15, 0xf8000170: 0x300600,
              0xf8000108: 0x36008, 0xf800010c: 0x3f, 0xf8000178: 0,
              0xf8006054: 1, 0xf8000910: 0x18, 0xf8000244: 0, 0xf8005000: 0x1c0}
    bind("targets", targets)
    bind("state", lambda: "Running" if selected and initially_running and not (sampled and changes_state)
         else "Stopped: (Breakpoint)")
    bind("jtag", lambda *args: "210512180081 23727093")
    bind("rrd", rrd)
    bind("mrd", lambda address, count: f"{int(address, 0):X}: {memory[int(address, 0)]:08x}")
    for name in ("connect", "disconnect", "stop", "con", "rwr", "mwr", "dow", "fpga", "rst"):
        bind(name, lambda *args: "")
    tcl.call("source", str(ROOT / "scripts/verification/w0_fsbl_cpu1_sample_only.tcl"))
    return int(tcl.getvar("result")), calls


class SampleTests(unittest.TestCase):
    def test_one_cpu1_read_and_no_stop_writes_or_resume(self):
        rc, calls = mock_sample()
        self.assertEqual(rc, 0)
        self.assertEqual(calls.count(("rrd", 1)), 1)
        self.assertFalse({name for name, _ in calls} & {"stop", "con", "rwr", "mwr", "dow", "rst", "fpga"})
        self.assertEqual(calls[-1], ("disconnect", 0))

    def test_changed_context_skips_cpu1_read(self):
        for kwargs in ({"actlr": 0}, {"mode": 5}, {"initially_running": False}):
            with self.subTest(**kwargs):
                rc, calls = mock_sample(**kwargs)
                self.assertEqual(rc, 1)
                self.assertNotIn(("rrd", 1), calls)

    def test_failed_read_or_state_change_does_not_halt_resume_or_retry(self):
        for kwargs in ({"readable": False}, {"changes_state": True}):
            with self.subTest(**kwargs):
                rc, calls = mock_sample(**kwargs)
                self.assertEqual(rc, 1)
                self.assertEqual(calls.count(("rrd", 1)), 1)
                self.assertFalse({name for name, _ in calls} & {"stop", "con"})


if __name__ == "__main__":
    unittest.main()
