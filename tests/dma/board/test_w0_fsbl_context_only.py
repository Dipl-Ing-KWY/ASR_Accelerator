"""Check the exact XSDB snapshot script against independent read-only mocks."""

from pathlib import Path
import tkinter
import unittest


SCRIPT = Path(__file__).resolve().parents[3] / "scripts/verification/w0_fsbl_context_only.tcl"


def run_snapshot(*, arg="--sd-absent", chain="210512180081 23727093",
                 core_state="Stopped: (Breakpoint)", pc=0xe3c8, mode=0,
                 opcode=0xee070f15, pll=0x36008, gate=0, ddr=1, sctlr=0x1005):
    tcl = tkinter.Tcl()
    commands = []
    messages = []
    selected = 0
    memory = {
        0xf800025c: mode, 0xe3c8: opcode, 0xf8000170: 0x300600,
        0xf8000108: pll, 0xf800010c: 0x3f, 0xf8000178: gate,
        0xf8006054: ddr, 0xf8000910: 0x1f, 0xf8000244: 0, 0xf8005000: 0,
    }
    tcl.setvar("argc", 1)
    tcl.setvar("argv", (arg,))
    tcl.call("rename", "puts", "original_puts")
    tcl.createcommand("puts", lambda *args: messages.append(args[-1]) or "")
    tcl.createcommand("exit", lambda rc: tcl.setvar("result", rc))

    def watch(name, fn):
        def capture(*args):
            commands.append((name, *args))
            return fn(*args)
        tcl.createcommand(name, capture)

    def select(*args):
        nonlocal selected
        selected = 1 if "#1" in args[-1] else 0
        return ""

    def rrd(*args):
        if args[0] == "-defs":
            return "cpsr pc sp cp15"
        name = args[-1]
        value = {"pc": pc, "sp": 0xffff7000, "cpsr": 0x600001d3, "sctlr": sctlr}[name]
        return "unavailable" if value is None else f"{name}: {value:08x}"

    for name in ("connect", "disconnect"):
        watch(name, lambda *args: "")
    watch("jtag", lambda *args: chain)
    watch("targets", select)
    watch("state", lambda: "Running" if selected else core_state)
    watch("rrd", rrd)
    watch("mrd", lambda address, count: f"{int(address, 0):X}: {memory[int(address, 0)]:08x}")
    for name in ("stop", "con", "rst", "dow", "fpga", "mwr", "rwr", "bpadd"):
        watch(name, lambda *args: "")
    tcl.call("source", str(SCRIPT))
    return int(tcl.getvar("result")), commands, messages


class ContextTests(unittest.TestCase):
    def test_exact_snapshot_is_read_only_even_if_mmu_is_enabled(self):
        rc, calls, lines = run_snapshot()
        self.assertEqual(rc, 0)
        self.assertEqual({row[0] for row in calls}, {"connect", "disconnect", "jtag", "targets", "state", "rrd", "mrd"})
        self.assertEqual([row for row in calls if row[0] == "mrd"][-1], ("mrd", "0xf800025c", "1"))
        self.assertIn("CPU0 sctlr=00001005 M=1 C=1 I=1", lines)
        self.assertIn("OBSERVED_FSBL_CONTEXT_ONLY placement_unqualified", lines)

    def test_confirmation_and_board_identity_gate_reads(self):
        for kwargs, expected in (({"arg": "--sd-inserted"}, []),
                                 ({"chain": "23727093"}, ["connect", "jtag", "disconnect"])):
            with self.subTest(**kwargs):
                rc, calls, _ = run_snapshot(**kwargs)
                self.assertEqual((rc, [r[0] for r in calls]), (1, expected))

    def test_running_wrong_pc_or_sd_boot_stops_before_other_ps_reads(self):
        for kwargs, count in (({"core_state": "Running"}, 0), ({"pc": 0xe3dc}, 0), ({"mode": 5}, 1)):
            with self.subTest(**kwargs):
                rc, calls, _ = run_snapshot(**kwargs)
                self.assertEqual(rc, 1)
                self.assertEqual(sum(r[0] == "mrd" for r in calls), count)

    def test_wrong_opcode_clock_ddr_and_missing_sctlr_block(self):
        for kwargs in ({"opcode": 0}, {"pll": 0x36010}, {"gate": 1}, {"ddr": 3}, {"sctlr": None}):
            with self.subTest(**kwargs):
                rc, calls, lines = run_snapshot(**kwargs)
                self.assertEqual(rc, 1)
                self.assertEqual(calls[-1], ("disconnect",))
                self.assertNotIn("OBSERVED_FSBL_CONTEXT_ONLY placement_unqualified", lines)


if __name__ == "__main__":
    unittest.main()
