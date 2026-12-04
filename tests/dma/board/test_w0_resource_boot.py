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
    def run_batch(self, change=None):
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
        if change:
            text = text.replace(*change)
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
        self.assertFalse(receipt["positive_attestation"])
        return result.returncode, {name: row["status"] for name, row in receipt["checks"].items()}

    def test_completed_same_stream(self):
        code, states = self.run_batch()
        self.assertEqual(code, 0, states)
        self.assertEqual(states.pop("dma"), "SKIP")
        self.assertEqual(set(states.values()), {"PASS"})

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
