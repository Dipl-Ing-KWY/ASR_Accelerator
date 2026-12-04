"""Exercise the same-boot parser through the consolidated CLI with HOST fixtures."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[3]
CLI = ROOT / "scripts/verification/run_w0_board_batch.py"
BUNDLE = ROOT / "build/w0-resource-boot-final-01"
SMP = ROOT / "build/w0-smp-detached/20261204-223634-0a86563e0771/uart.witness.snapshot.log"


class ResourceBootTest(unittest.TestCase):
    @staticmethod
    def interleave(text):
        record = next(line for line in text.splitlines() if line.startswith("ASR_W0_RESOURCE_ONLY "))
        return (text.replace(record + "\n", "")
                .replace("CPU_ONLI", "CPU_ONLIw0_resource_observer: loading out-of-tree module taints kernel.\n")
                .replace("CPU_AFFINITY cpu=1", f"CPU_AFFIN{record}\nITY cpu=1"))

    def run_batch(self, change=None, *, interleaved=False):
        digest = json.loads((BUNDLE / "manifest.json").read_bytes())["artifacts"]["resource-observe.dtb"]["sha256"]
        early = ("OF: reserved mem: initialized node ffn3@ffc0000, compatible id shared-dma-pool\n"
                 "OF: reserved mem: 0x0ffc0000..0x0fffffff (256 KiB) nomap non-reusable ffn3@ffc0000\n"
                 "cma: Reserved 16 MiB at 0x0e000000 on node 0\n")
        prior = "\n".join(line for line in SMP.read_text(encoding="utf-8").splitlines()
                          if "cma: Reserved" not in line and "reserved mem:" not in line)
        text = early + prior + "\n" + (
            f"ASR_W0_RESOURCE_FDT_SHA256={digest}\n"
            "ASR_W0_RESOURCE_ONLY mmio=43c40000-43c4ffff virq=47 hwirq=63 type=4 disabled=1 action=0 "
            "pool=0ffc0000-0fffffff nomap_dt=1 ccf_hz=99999999 nominal_hz=99999999 ccf_enabled=1 "
            "ctrl=00300600 pll=00036000 lock=0000003f gate=00000000 mode=00000000\n"
            "ASR_W0_RESOURCE_IOMEM_BEGIN\n08000000-0ffbffff : System RAM\nASR_W0_RESOURCE_IOMEM_END\n"
            "ASR_W0_RESOURCE_USER_DONE owner_absent=1\n")
        if interleaved:
            text = self.interleave(text)
        if change:
            text = change(text) if callable(change) else text.replace(*change)
        directory = tempfile.TemporaryDirectory(dir=ROOT / "build")
        self.addCleanup(directory.cleanup)
        path = Path(directory.name)
        capture = path / "synthetic.log"
        capture.write_text(text, encoding="utf-8")
        out = path / "batch"
        result = subprocess.run([sys.executable, "-B", str(CLI), "resources", str(out), "--resource-bundle",
                                 str(BUNDLE), "--uart-log", str(capture)], capture_output=True, timeout=16)
        self.assertTrue((out / "receipt.json").exists(), result.stderr)
        receipt = json.loads((out / "receipt.json").read_bytes())
        self.assertEqual((out / "resource-uart.log").read_bytes(), capture.read_bytes())
        self.assertFalse(receipt["positive_attestation"])
        return result.returncode, {name: row["status"] for name, row in receipt["checks"].items()}

    def test_completed_same_stream(self):
        code, states = self.run_batch()
        self.assertEqual(code, 0, states)
        self.assertEqual(states.pop("dma"), "SKIP")
        self.assertEqual(set(states.values()), {"PASS"})

    def test_exact_printk_interleaving_and_signed_cma(self):
        code, states = self.run_batch(("on node 0", "on node -1"), interleaved=True)
        self.assertEqual(code, 0, states)
        self.assertEqual(states.pop("dma"), "SKIP")
        self.assertEqual(set(states.values()), {"PASS"})

    def test_refuses_ambiguous_interleavings_or_second_boot(self):
        for change in (("NE=0-1\n", "NE=0-1\nNE=0-1\n"),
                       ("module taints kernel.", "unrecognized printk record."),
                       ("mode=00000000", "mode=00000000 extra=1"),
                       ("ITY cpu=1 observed=1", "ITY cpu=1 observed=0"),
                       ("Booting Linux on physical CPU 0x0", "Booting Linux on physical CPU 0x0\n"
                        "Booting Linux on physical CPU 0x0"),
                       ("ASR_W0_RESOURCE_ONLY mmio=", "ASR_W0_RESOURCE_ONLY ASR_W0_RESOURCE_ONLY mmio=")):
            with self.subTest(change=change):
                code, states = self.run_batch(change, interleaved=True)
                self.assertEqual((code, states["resource-smp"], states["linux-irq"]), (1, "FAIL", "SKIP"))

    def test_refuses_standalone_record_before_fdt_and_wrong_owner(self):
        def move_record(text):
            before, after = text.split("ASR_W0_RESOURCE_FDT_SHA256=", 1)
            digest, record, rest = after.split("\n", 2)
            return before + record + "\nASR_W0_RESOURCE_FDT_SHA256=" + digest + "\n" + rest

        for change in (move_record, ("owner_absent=1", "owner_absent=0")):
            with self.subTest(change=change):
                code, states = self.run_batch(change)
                self.assertEqual((code, states["resource-smp"], states["resource-fdt"], states["linux-ccf"]),
                                 (1, "PASS", "FAIL", "SKIP"))

    def test_rejects_other_signed_cma_nodes(self):
        for node in ("-2", "+0", "-10", "-1 extra"):
            with self.subTest(node=node):
                code, states = self.run_batch(("on node 0", f"on node {node}"), interleaved=True)
                self.assertEqual((code, states["linux-pool"], states["linux-ccf"]), (1, "FAIL", "PASS"))

    def test_wrong_effective_fdt_blocks_all_resource_claims(self):
        code, states = self.run_batch(("ASR_W0_RESOURCE_FDT_SHA256=f", "ASR_W0_RESOURCE_FDT_SHA256=0"))
        self.assertEqual((code, states["resource-smp"], states["resource-fdt"], states["linux-irq"]),
                         (1, "PASS", "FAIL", "SKIP"))

    def test_mapping_and_backing_failures_preserve_clock_result(self):
        for change, group in ((('hwirq=63', 'hwirq=62'), "linux-irq"),
                              (('08000000-0ffbffff : System RAM', '08000000-0ffc0000 : System RAM'), "linux-pool"),
                              (('0x0e000000 on node 0', '0x0ff80000 on node 0'), "linux-pool")):
            with self.subTest(change=change):
                code, states = self.run_batch(change)
                self.assertEqual((code, states[group], states["linux-ccf"]), (1, "FAIL", "PASS"))


if __name__ == "__main__":
    unittest.main()
