"""Synthetic input tests for the fail-closed SMP receipt format.

The positive fixture is intentionally not a board result. It exercises parsing
with a test-only config copy that enables DEBUG_FS.
"""

from copy import deepcopy
import hashlib
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
import sys
sys.path.insert(0, str(ROOT / "scripts/verification"))
from check_w0_smp_receipt import ReceiptError, check_receipt  # noqa: E402


BASELINE = ROOT / "build/ffn3-builtin-ram-linux-02"


def digest(data):
    return hashlib.sha256(data).hexdigest()


class SmpReceiptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / "build")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.receipt = {
            "schema": "ASR_W0_SMP_BOOT_RECEIPT_V1",
            "positive_attestation": False,
            "identity": {
                "board_id": "210512180081",
                "part_id": "23727093",
                "boot_mode": "jtag",
                "sd_removed": True,
            },
            "artifacts": {
                "zimage": self.artifact(BASELINE / "evidence/zImage"),
                "initrd": self.artifact(BASELINE / "fit-review/ramdisk.payload"),
                "fdt": self.artifact(ROOT / "build/w0-direct-smp-review/direct-smp.dtb"),
                "config": self.artifact(BASELINE / "evidence/config.resolved"),
            },
            "captures": {},
        }
        captures = {
            "fsbl": (
                "FSBL_STATE mode=00000000 pc=0000e3c8 opcode=ee070f15 "
                "ctrl=00300600 pll=00036008 lock=0000003f gate=00000000\n"
            ),
            "linux": (
                "Linux version 6.12.40-xilinx-g31626ef92ff1 (builder) #1\n"
                "CPU1: thread -1, cpu 1, socket 0, mpidr 80000001\n"
                "smp: Brought up 1 node, 2 CPUs\n"
            ),
            "cpu_online": "0-1\n",
            "cpuinfo": "processor : 0\nprocessor : 1\n",
            "cmdline": "console=ttyPS0,115200 earlycon rdinit=/init ip=off\n",
            "affinity": "CPU_AFFINITY cpu=0 observed=0 iterations=1000\n"
                        "CPU_AFFINITY cpu=1 observed=1 iterations=1000\n",
            "ccf": "clock enable_cnt prepare_cnt protect_count rate\n"
                   "fclk0 1 1 0 99999999\n",
        }
        for key, text in captures.items():
            path = self.base / f"{key}.txt"
            path.write_text(text, encoding="utf-8")
            self.receipt["captures"][key] = {
                "path": path.name,
                "sha256": digest(path.read_bytes()),
            }
        self.receipt["captures"]["ccf"]["source"] = "/sys/kernel/debug/clk/clk_summary"

        config_path = self.base / "config.debugfs-test"
        config = (BASELINE / "evidence/config.resolved").read_text(encoding="ascii")
        config = config.replace("# CONFIG_DEBUG_FS is not set", "CONFIG_DEBUG_FS=y")
        config_path.write_text(config, encoding="ascii")
        self.synthetic_config_hash = digest(config_path.read_bytes())
        self.receipt["artifacts"]["config"] = self.artifact(config_path)

    def artifact(self, path):
        data = Path(path).read_bytes()
        return {"path": str(Path(path).resolve()), "sha256": digest(data)}

    def check(self, receipt=None):
        return check_receipt(
            self.base,
            receipt or self.receipt,
            pinned_config_sha256=self.synthetic_config_hash,
        )

    def capture(self, name):
        return self.base / self.receipt["captures"][name]["path"]

    def test_synthetic_fixture_checks_two_online_and_executing_cpus(self):
        result = self.check()
        self.assertEqual(result["status"], "CAPTURE_CONSISTENCY_ONLY_REQUIRES_INDEPENDENT_REVIEW")
        self.assertEqual(result["online_cpus"], "0-1")
        self.assertEqual(result["ccf_fclk0_hz"], 99_999_999)
        self.assertIs(result["positive_attestation"], False)

    def test_actual_pinned_config_cannot_claim_clk_summary(self):
        receipt = deepcopy(self.receipt)
        receipt["artifacts"]["config"] = self.artifact(BASELINE / "evidence/config.resolved")
        with self.assertRaisesRegex(ReceiptError, "disables DEBUG_FS"):
            check_receipt(self.base, receipt)

    def test_rejects_wrong_pinned_artifact_and_smp_dt(self):
        cases = []
        receipt = deepcopy(self.receipt)
        receipt["artifacts"]["zimage"]["sha256"] = "0" * 64
        cases.append((receipt, "artifact zimage hash mismatch"))
        receipt = deepcopy(self.receipt)
        receipt["artifacts"]["fdt"] = self.artifact(ROOT / "build/w0-direct-up-review/direct-up.dtb")
        cases.append((receipt, "FDT is not the staged SMP tree"))
        for receipt, reason in cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(ReceiptError, reason):
                self.check(receipt)

    def test_rejects_single_core_and_missing_cpu1_execution_evidence(self):
        for name, value, reason in (
            ("cpu_online", "0\n", "online CPU set"),
            ("cpuinfo", "processor : 0\n", "processor set"),
            ("affinity", "CPU_AFFINITY cpu=0 observed=0 iterations=1000\n", "pinned execution witness"),
        ):
            with self.subTest(name=name):
                self.capture(name).write_text(value, encoding="utf-8")
                receipt = deepcopy(self.receipt)
                receipt["captures"][name]["sha256"] = digest(self.capture(name).read_bytes())
                with self.assertRaisesRegex(ReceiptError, reason):
                    self.check(receipt)
                self.capture(name).write_text({
                    "cpu_online": "0-1\n",
                    "cpuinfo": "processor : 0\nprocessor : 1\n",
                    "affinity": "CPU_AFFINITY cpu=0 observed=0 iterations=1000\n"
                                "CPU_AFFINITY cpu=1 observed=1 iterations=1000\n",
                }[name], encoding="utf-8")

    def test_rejects_bootargs_or_missing_kernel_smp_start(self):
        self.capture("cmdline").write_text("console=ttyPS0 nosmp\n", encoding="utf-8")
        receipt = deepcopy(self.receipt)
        receipt["captures"]["cmdline"]["sha256"] = digest(self.capture("cmdline").read_bytes())
        with self.assertRaisesRegex(ReceiptError, "suppresses SMP"):
            self.check(receipt)
        self.capture("cmdline").write_text(
            "console=ttyPS0,115200 earlycon rdinit=/init ip=off\n",
            encoding="utf-8",
        )
        self.capture("linux").write_text("Linux version 6.12.40-xilinx-g31626ef92ff1\n", encoding="utf-8")
        receipt = deepcopy(self.receipt)
        receipt["captures"]["cmdline"]["sha256"] = digest(self.capture("cmdline").read_bytes())
        receipt["captures"]["linux"]["sha256"] = digest(self.capture("linux").read_bytes())
        with self.assertRaisesRegex(ReceiptError, "CPU1 secondary-start"):
            self.check(receipt)

    def test_rejects_non_nominal_clock_identity_or_positive_claim(self):
        self.capture("ccf").write_text("fclk0 1 1 0 50000000\n", encoding="utf-8")
        receipt = deepcopy(self.receipt)
        receipt["captures"]["ccf"]["sha256"] = digest(self.capture("ccf").read_bytes())
        with self.assertRaisesRegex(ReceiptError, "no nominal FCLK0"):
            self.check(receipt)
        receipt = deepcopy(self.receipt)
        receipt["positive_attestation"] = True
        with self.assertRaisesRegex(ReceiptError, "cannot assert"):
            self.check(receipt)
        receipt = deepcopy(self.receipt)
        receipt["identity"]["boot_mode"] = "sd"
        with self.assertRaisesRegex(ReceiptError, "JTAG mode"):
            self.check(receipt)


if __name__ == "__main__":
    unittest.main()
