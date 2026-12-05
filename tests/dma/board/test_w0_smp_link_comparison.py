"""Offline regression for the two saved W0 SMP boots and their linked binaries."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/verification"))

import check_w0_one_job as job
import check_w0_resource_boot as observation
import compare_w0_smp_links as link
from elf_load_evidence import sha256


BUILD = ROOT / "build"
RUNS = BUILD / "w0-smp-detached"
GOOD = RUNS / "20261205-001453-9e4ca6319ab9"
BAD = RUNS / "20261205-094911-2a75d09a2d88"
OBSERVER = BUILD / "ffn3-builtin-ram-linux-02/evidence"
OWNER = BUILD / "w0-owner-link-root-02/verified/evidence"
OBJDUMP = "D:/vivado/2025.2/Vivado/gnu/aarch32/nt/gcc-arm-linux-gnueabi/bin/arm-linux-gnueabihf-objdump.exe"


class SavedSmpLinks(unittest.TestCase):
    def test_exact_fdt_and_smp_code(self):
        for run, directory, digest in (
                (GOOD, OBSERVER, "8c32ac1a8d4fea42bcff0e81152853803222ee8bb3a04e9918d480b1eb3bec59"),
                (BAD, OWNER, "7d18e78f82592875637a278b3ece0f47555e8a23434dab0b0e6c6e7ae5510043")):
            saved = (run / "readback/zImage").read_bytes()
            self.assertEqual(sha256(saved), digest)
            self.assertEqual(saved, (directory / "zImage").read_bytes())
        self.assertEqual(link.fdt_delta(GOOD / "readback/resource-observe.dtb",
                                        BAD / "readback/reference-one-job.dtb"),
                         [["/chosen", "linux,initrd-end", ["0b011965", "0b0cb690"]]])
        a, b = [link.Link(ev / "vmlinux", OBJDUMP) for ev in (OBSERVER, OWNER)]
        self.assertEqual(len(link.compare(a, b, "__cpu_up")["word_changes"]), 10)
        self.assertEqual(len(link.compare(a, b, "zynq_cpun_start")["word_changes"]), 6)
        for name in link.FUNCTIONS:
            with self.subTest(function=name):
                result = link.compare(a, b, name)
                if name == "w0_boot_init":
                    self.assertEqual(result["status"], "different disassembly length")
                else:
                    self.assertNotIn("other word change", {row[3] for row in result["word_changes"]})

    def test_branch_opcode_change_is_not_address_only(self):
        self.assertEqual(link.classify(None, None, (4, 1, "b c0100000 <x>"), (4, 2, "bl c0200000 <x>")),
                         ("other word change", None))

    def test_saved_observer_passes_while_owner_refuses_confirmation(self):
        def read_original(directory, expected):
            data = (directory / "uart.raw.log").read_bytes()
            self.assertEqual(sha256(data), expected)
            return data.decode().replace("\r\n", "\n")

        good = read_original(GOOD, "d9ed714e13dc6de51dfebe515a09bc872ffb6e979bf4d073824b7e7d492bea87")
        fields, iomem = observation.within_boot(good, observation.bound_fdt(BUILD / "w0-resource-boot-final-01"),
                                                observation.smp_witness(good))
        observation.check_clock(fields)
        observation.check_irq(fields)
        observation.check_pool(good, fields, iomem)
        bad = read_original(BAD, "86714ec970ddf4ddf2bdddb327bcd2dc0e06d9280b6c35320a43430ecf2bea76")
        self.assertIn("CPU1: failed to come online\n", bad)
        with self.assertRaisesRegex(ValueError, "failure in the original console capture"):
            job.ready(bad, "3635087ccd9447e08e8ed7ee7356ead5a9fc7cb470b812149ca3ffc59e853fd5", 0xffc0000, 0xffc0000)
        self.assertFalse((BAD / "owner-send-once").exists())
        self.assertFalse((BAD / "owner-ready.json").exists())
        self.assertEqual(sha256((RUNS / "active").read_bytes()),
                         "02d47c9f05904fd4bc09279ca225cdf9bf8be554524badb8d740735225405a59")


if __name__ == "__main__":
    unittest.main()
