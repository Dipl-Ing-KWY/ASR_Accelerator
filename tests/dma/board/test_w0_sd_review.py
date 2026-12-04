"""Offline checks using the exact saved stock and generated review boot files."""

from pathlib import Path
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/verification"))
import stage_w0_sd_review as sd


class SdReviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock = sd.verified_bytes(*sd.STOCK_FILES["BOOT.BIN"])
        cls.fit = sd.verified_bytes(*sd.STOCK_FILES["image.ub"])
        cls.script = sd.verified_bytes(*sd.STOCK_FILES["boot.scr"])
        cls.audit = (sd.ARCHIVE / "BOOT-W0-100MHZ-AUDIT.BIN").read_bytes()
        cls.bit = sd.verified_bytes(*sd.BOOT_INPUTS["w0.bit"])

    def test_exact_review_package_reproduced(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as scratch:
            out = Path(scratch) / "audit"
            result = sd.stage(out)
            self.assertEqual(result["status"], "OFFLINE_REVIEW_ONLY_DO_NOT_INSTALL")
            self.assertFalse(result["ffn3_enabled"])
            self.assertEqual(sd.sha256((out / "BOOT.review.bin").read_bytes()),
                             "1beae7b268576ee24434268373b1e39ef31e087da19d367bb7137f85dfbf3c74")
            self.assertEqual(sd.sha256((out / "image.review.ub").read_bytes()),
                             "cc6e1a50dd56c41d003c93d6a0320953b8528d7c20f24d48ab49ea75d1190f7d")
            self.assertEqual((out / "rollback-stock/BOOT.BIN").read_bytes(), self.stock)
            self.assertEqual((out / "rollback-stock/image.ub").read_bytes(), self.fit)
            self.assertFalse((out / "BOOT.BIN").exists())
            candidate = (out / "BOOT.review.bin").read_bytes()
            table = struct.unpack_from("<I", candidate, 0x9c)[0]
            for index in (0, 1, 2, 3):
                with self.subTest(index=index):
                    offset = 4 * struct.unpack_from("<I", candidate, table + 64 * index + 20)[0]
                    changed = bytearray(candidate)
                    changed[offset] ^= 1
                    with self.assertRaises(ValueError):
                        sd.verify_boot(self.stock, self.audit, changed, self.bit)

    def test_clock_only_preserves_stock_linux_and_rootfs(self):
        updated = sd.clock_fit(self.fit)
        old, new = sd.fit_payloads(self.fit), sd.fit_payloads(updated)
        self.assertEqual(new["kernel"], old["kernel"])
        self.assertEqual(new["ramdisk"], old["ramdisk"])
        self.assertEqual(sum(a != b for a, b in zip(new["fdt"], old["fdt"])), 1)
        with self.assertRaisesRegex(ValueError, "baseline clock"):
            sd.clock_fit(updated)

    def test_bad_fit_hash_and_ambiguous_embedded_fdt_refused(self):
        fdt = sd.fit_payloads(self.fit)["fdt"]
        changed = bytearray(self.fit)
        changed[self.fit.index(fdt) + 32] ^= 1
        with self.assertRaisesRegex(ValueError, "hash"):
            sd.clock_fit(changed)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            sd.clock_fit(self.fit + fdt)

    def test_wrong_boot_script_crc_refused(self):
        sd.verify_script(self.script)
        with self.assertRaisesRegex(ValueError, "CRC"):
            sd.verify_script(self.script[:-1] + bytes([self.script[-1] ^ 1]))


if __name__ == "__main__":
    unittest.main()
