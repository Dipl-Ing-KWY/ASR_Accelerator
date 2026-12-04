"""Check the concrete offline UP payload without invoking any target tool."""

import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/verification"))
from stage_w0_direct_up_review import INITRD, RAM, verify_direct_tree  # noqa: E402
from validate_w0_pool_dt import parse_fdt, sha256  # noqa: E402
from w0_boot_worksheet import child  # noqa: E402


SOURCE = ROOT / "build/ffn3-builtin-ram-linux-02/fit-review"
OUTPUT = ROOT / "build/w0-direct-up-review"


@unittest.skipUnless((SOURCE / "fdt.payload").is_file() and (OUTPUT / "direct-up.dtb").is_file(),
                     "generate pinned offline direct UP fixture first")
class DirectUpFixtureTests(unittest.TestCase):
    def setUp(self):
        self.base = (SOURCE / "fdt.payload").read_bytes()
        self.dtb = (OUTPUT / "direct-up.dtb").read_bytes()

    def test_exact_payload_and_selected_ranges(self):
        manifest = json.loads((OUTPUT / "manifest.json").read_bytes())
        self.assertEqual(manifest["status"], "OFFLINE_LAYOUT_ONLY_NOT_AUTHORIZED_FOR_LOAD")
        for staged, original in (("zImage", "kernel.payload"), ("initrd.cpio.gz", "ramdisk.payload")):
            data = (OUTPUT / staged).read_bytes()
            self.assertEqual(data, (SOURCE / original).read_bytes())
            self.assertEqual(sha256(data), manifest["payload_sha256"][staged])
        layout = verify_direct_tree(self.base, self.dtb)
        self.assertEqual(layout["computed_output"], 0x08008000)
        self.assertEqual(layout["intervals"]["initrd"], (INITRD, INITRD + 0x238))
        self.assertTrue(all(RAM[0] <= start < end <= RAM[1]
                            for start, end in layout["intervals"].values()))

    def test_live_device_or_argument_regression_is_rejected(self):
        root, _ = parse_fdt(self.dtb)
        args = child(root, "chosen").props["bootargs"]
        self.assertIn(b" nosmp nr_cpus=1\0", args)
        for old, new in ((b"nosmp", b"xxxxx"), (b"disabled\0", b"okay\0\0\0\0\0"),
                         (b"\x0b\x01\x02\x38", b"\x0b\x01\x02\x39")):
            with self.subTest(old=old):
                changed = self.dtb.replace(old, new, 1)
                self.assertNotEqual(changed, self.dtb)
                with self.assertRaisesRegex(ValueError, "unexpected property"):
                    verify_direct_tree(self.base, changed)


if __name__ == "__main__":
    unittest.main()
