"""Independent fail-closed fixtures for the W0 boot provenance worksheet."""

import hashlib
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import w0_boot_worksheet as worksheet  # noqa: E402


def _pad4(data):
    return data + bytes((-len(data)) % 4)


def _fdt(nodes):
    """Build the small valid flattened tree subset consumed by the parser."""
    strings = bytearray()
    name_offsets = {}
    structure = bytearray()

    def token(value):
        structure.extend(struct.pack(">I", value))

    def node(name, properties=(), children=()):
        token(1)
        structure.extend(_pad4(name.encode("ascii") + b"\0"))
        for key, value in properties:
            if key not in name_offsets:
                name_offsets[key] = len(strings)
                strings.extend(key.encode("ascii") + b"\0")
            token(3)
            structure.extend(struct.pack(">II", len(value), name_offsets[key]))
            structure.extend(_pad4(value))
        for child_name, child_props, child_nodes in children:
            node(child_name, child_props, child_nodes)
        token(2)

    node("", (), nodes)
    token(9)
    reserve_offset = 40
    reserve = bytes(16)
    struct_offset = reserve_offset + len(reserve)
    strings_offset = struct_offset + len(structure)
    total = strings_offset + len(strings)
    header = struct.pack(
        ">10I", 0xD00DFEED, total, struct_offset, strings_offset,
        reserve_offset, 17, 16, 0, len(strings), len(structure)
    )
    return header + reserve + structure + strings


def _str(value):
    return value.encode("ascii") + b"\0"


def _image(name, payload):
    hash_node = (
        "hash-1",
        (("algo", _str("sha256")), ("value", hashlib.sha256(payload).digest())),
        (),
    )
    return (
        name,
        (("data", payload),),
        (hash_node,),
    )


class W0BootWorksheetTests(unittest.TestCase):
    def test_hash_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.bin"
            path.write_bytes(b"fixture bytes")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                worksheet.verified_bytes(path, "0" * 64)

    def test_default_old_fit_kernel_does_not_bind_replacement_zimage(self):
        old_kernel = b"historical FIT kernel payload"
        replacement_zimage = b"prospective replacement zImage"
        fit = _fdt((
            ("images", (), (
                _image("kernel-old", old_kernel),
                _image("kernel-replacement", replacement_zimage),
                _image("fdt-old", b"historical fdt"),
                _image("ramdisk-old", b"historical ramdisk"),
            )),
            ("configurations", (("default", _str("conf-old")),), (
                ("conf-old", (("kernel", _str("kernel-old")),
                               ("fdt", _str("fdt-old")),
                               ("ramdisk", _str("ramdisk-old"))), ()),
            )),
        ))

        selected = worksheet.fit_payloads(fit)

        self.assertEqual(selected["kernel"]["node"], "kernel-old")
        self.assertEqual(selected["kernel"]["sha256"], hashlib.sha256(old_kernel).hexdigest())
        self.assertNotEqual(selected["kernel"]["sha256"],
                            hashlib.sha256(replacement_zimage).hexdigest())

    def test_missing_proposed_pairs_leave_all_physical_intervals_null(self):
        replacement = {
            "zImage": {"sha256": "a" * 64, "bytes": 1},
            "Image": {"sha256": "b" * 64, "bytes": 1},
            "maintenance.config.resolved": {"sha256": "c" * 64, "bytes": 1},
            "zImage-wrapper.disassembly.txt": {"sha256": "d" * 64, "bytes": 1},
        }
        with mock.patch.object(worksheet, "replacement_members", return_value=replacement), \
             mock.patch.object(worksheet, "verified_bytes", return_value=b"historical"), \
             mock.patch.object(worksheet, "fit_payloads", return_value={
                 "kernel": {"node": "old", "sha256": "e" * 64},
                 "fdt": {"node": "old-dtb", "sha256": "f" * 64},
                 "ramdisk": {"node": "old-initrd", "sha256": "1" * 64},
             }):
            report = worksheet.worksheet(Path("fixture.tar.gz"), Path("fixture-history"))

        self.assertEqual(report["status"], "BLOCKED")
        self.assertFalse(report["historical"]["fit_matches_replacement_kernel"])
        self.assertTrue(report["prospective"]["missing_pairs"])
        self.assertTrue(report["prospective"]["physical_intervals"])
        self.assertTrue(all(value is None for value in
                            report["prospective"]["physical_intervals"].values()))


if __name__ == "__main__":
    unittest.main()
