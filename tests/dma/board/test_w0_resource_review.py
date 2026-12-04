"""File-only tests of the exact SMP observation proposal and targeted rejects."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/verification"))

import stage_w0_resource_review as review


class ResourceReviewTest(unittest.TestCase):
    def setUp(self):
        self.base = (review.SMP / "direct-smp-diag.dtb").read_bytes()
        self.hwh = (review.BOARD / "identity/run26-navigator_ps.hwh").read_bytes()
        directory = tempfile.TemporaryDirectory(dir=ROOT / "build")
        self.addCleanup(directory.cleanup)
        self.out = Path(directory.name)

    def compile(self, tree):
        source = self.out / "fixture.dts"
        binary = self.out / "fixture.dtb"
        source.write_bytes(("/dts-v1/;\n" + "\n".join(review.dts_lines(tree, apply_policy=False)) + "\n").encode("ascii"))
        subprocess.run(["dtc", "-I", "dts", "-O", "dtb", "-o", str(binary), str(source)],
                       check=True, capture_output=True)
        return binary.read_bytes()

    def test_exact_pins_and_reproducible_reservation_dtb(self):
        result = review.stage(self.out / "exact", "dtc")
        self.assertEqual(result["dtb_sha256"], "458857c3f73321406d53aaa12aebbb22487549e8e8f7c31c80c5fd18c8964b72")
        self.assertEqual(result["observation_reservation"], (0x0FFC0000, 0x10000000))
        self.assertIsNone(result["linux_virq"])
        self.assertIsNone(result["attestation"])

    def test_route_lacking_s2mm_hp0_rejected(self):
        changed = self.hwh.replace(b'ADDRESSBLOCK="HP0_DDR_LOWOCM"', b'ADDRESSBLOCK="other"')
        with self.assertRaisesRegex(ValueError, "routed HP0"):
            review.route_ranges(changed)

    def test_reservation_collision_and_escape_from_smp_bank(self):
        actual = self.compile(review.review_tree(self.base))
        for pool, message in (((0x08040000, 0x08080000), "overlap"),
                              ((0x10000000, 0x10040000), "outside")):
            with self.subTest(pool=pool), self.assertRaisesRegex(ValueError, message):
                review.verify(self.base, actual, 1321, pool)

    def test_effective_dt_rejects_competitors_and_wrong_pool_or_irq(self):
        for path, prop, value in (("/axi/dma-controller@f8003000", "status", b"okay\0"),
                                  ("/matrix@43c40000", "interrupts", review.cells(0, 30, 4)),
                                  ("/reserved-memory/ffn3@ffc0000", "reusable", b""),
                                  ("/reserved-memory/ffn3@ffc0000", "no-map", None)):
            with self.subTest(prop=prop):
                root = review.review_tree(self.base)
                props = review._inventory(root)[path]
                if value is None:
                    del props[prop]
                else:
                    props[prop] = value
                with self.assertRaisesRegex(ValueError, "DT delta"):
                    review.verify(self.base, self.compile(root), 1321)


if __name__ == "__main__":
    unittest.main()
