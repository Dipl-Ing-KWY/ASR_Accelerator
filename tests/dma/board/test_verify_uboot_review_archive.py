"""Independent positive and mutation fixtures for the pinned U-Boot archive."""

import hashlib
import importlib.util
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = ROOT / "scripts" / "verification" / "verify_uboot_review_archive.py"
SPEC = importlib.util.spec_from_file_location("verify_uboot_review_archive", MODULE_PATH)
VERIFY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VERIFY)
ARCHIVE = ROOT.parent / "target-linux-evidence" / "uboot-offline-review-02" / "evidence.tar.gz"


def archive_members(path):
    with tarfile.open(path, "r:gz") as tar:
        return {member.name: tar.extractfile(member).read()
                for member in tar.getmembers() if member.isfile()}


def write_synthetic_archive(path, members):
    with tarfile.open(path, "w:gz") as tar:
        for name, payload in sorted(members.items()):
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))


def update_manifest(members):
    names = sorted(VERIFY.EXPECTED_ARTIFACTS)
    rows = [f"{hashlib.sha256(members['artifacts/' + name]).hexdigest()}  ./{name}"
            for name in names]
    members["artifacts/SHA256SUMS"] = ("\n".join(rows) + "\n").encode("ascii")


class UbootArchiveVerifierTests(unittest.TestCase):
    def test_exact_authorized_archive_passes_and_never_qualifies_boot(self):
        if not ARCHIVE.is_file():
            self.skipTest("authorized sibling U-Boot evidence archive is unavailable")
        result = VERIFY.verify_archive(ARCHIVE)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["source_revision"], VERIFY.EXPECTED_REVISION)
        self.assertEqual(result["flat_candidate"]["sha256"], VERIFY.EXPECTED_FLAT_SHA256)
        self.assertEqual(result["placement"]["prospective_load_address"], None)
        self.assertIsNone(result["placement"]["runtime_relocation"])

    def test_manifest_consistent_but_mismatched_flat_pair_fails(self):
        if not ARCHIVE.is_file():
            self.skipTest("authorized sibling U-Boot evidence archive is unavailable")
        members = archive_members(ARCHIVE)
        dtb_name = "artifacts/control.dtb"
        changed = bytearray(members[dtb_name])
        changed[-1] ^= 0x01
        members[dtb_name] = bytes(changed)
        update_manifest(members)
        with tempfile.TemporaryDirectory() as scratch:
            synthetic = Path(scratch) / "mutated.tar.gz"
            write_synthetic_archive(synthetic, members)
            raw_hash = hashlib.sha256(synthetic.read_bytes()).hexdigest()
            manifest_hash = hashlib.sha256(members["artifacts/SHA256SUMS"]).hexdigest()
            with mock.patch.object(VERIFY, "EXPECTED_ARCHIVE_SHA256", raw_hash), \
                 mock.patch.object(VERIFY, "EXPECTED_ARCHIVE_SIZE", synthetic.stat().st_size), \
                 mock.patch.object(VERIFY, "EXPECTED_MANIFEST_SHA256", manifest_hash):
                with self.assertRaisesRegex(VERIFY.VerificationError, "flat candidate is not exactly"):
                    VERIFY.verify_archive(synthetic)

    def test_inner_digest_mismatch_fails_before_pair_interpretation(self):
        if not ARCHIVE.is_file():
            self.skipTest("authorized sibling U-Boot evidence archive is unavailable")
        members = archive_members(ARCHIVE)
        name = "artifacts/u-boot.map"
        members[name] += b"\n# mutation\n"
        with tempfile.TemporaryDirectory() as scratch:
            synthetic = Path(scratch) / "bad-manifest.tar.gz"
            write_synthetic_archive(synthetic, members)
            raw_hash = hashlib.sha256(synthetic.read_bytes()).hexdigest()
            with mock.patch.object(VERIFY, "EXPECTED_ARCHIVE_SHA256", raw_hash), \
                 mock.patch.object(VERIFY, "EXPECTED_ARCHIVE_SIZE", synthetic.stat().st_size):
                with self.assertRaisesRegex(VERIFY.VerificationError, "inner SHA256 mismatch for u-boot.map"):
                    VERIFY.verify_archive(synthetic)

    def test_manifest_consistent_elf_load_byte_mutation_fails_pairing(self):
        if not ARCHIVE.is_file():
            self.skipTest("authorized sibling U-Boot evidence archive is unavailable")
        members = archive_members(ARCHIVE)
        name = "artifacts/u-boot"
        changed = bytearray(members[name])
        changed[0x1000 + 0x200] ^= 0x01
        members[name] = bytes(changed)
        update_manifest(members)
        with tempfile.TemporaryDirectory() as scratch:
            synthetic = Path(scratch) / "mutated-elf.tar.gz"
            write_synthetic_archive(synthetic, members)
            raw_hash = hashlib.sha256(synthetic.read_bytes()).hexdigest()
            manifest_hash = hashlib.sha256(members["artifacts/SHA256SUMS"]).hexdigest()
            with mock.patch.object(VERIFY, "EXPECTED_ARCHIVE_SHA256", raw_hash), \
                 mock.patch.object(VERIFY, "EXPECTED_ARCHIVE_SIZE", synthetic.stat().st_size), \
                 mock.patch.object(VERIFY, "EXPECTED_MANIFEST_SHA256", manifest_hash):
                with self.assertRaisesRegex(VERIFY.VerificationError, "ELF|allocated ELF sections"):
                    VERIFY.verify_archive(synthetic)


if __name__ == "__main__":
    unittest.main()
