"""Independent fixtures for the pinned no-media U-Boot export review."""

import hashlib
import importlib.util
import io
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[3]
SCRIPT_DIR = ROOT / "scripts" / "verification"
sys.path.insert(0, str(SCRIPT_DIR))
MODULE_PATH = SCRIPT_DIR / "verify_uboot_nomedia_check.py"
SPEC = importlib.util.spec_from_file_location("verify_uboot_nomedia_check", MODULE_PATH)
VERIFY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VERIFY)

ARCHIVE = ROOT.parent / "target-linux-evidence" / "uboot-nomedia-check-03" / "evidence.tar.gz"
EVIDENCE_INPUTS = (
    ROOT.parent / "target-linux-evidence" / "uboot-nomedia-check-03" / "inputs"
)
BASELINE = EVIDENCE_INPUTS / "baseline.config"
REQUIRED_MANUAL_COMMANDS = {"bdinfo", "bootm", "fdt", "iminfo", "printenv", "setenv"}
ABSENT_WRITE_COMMANDS = {
    "eeprom", "ext4write", "fatwrite", "fuse", "fru", "i2c", "save", "zynq"
}


def archive_members(path):
    with tarfile.open(path, "r:gz") as archive:
        return {
            member.name: archive.extractfile(member).read()
            for member in archive.getmembers()
            if member.isfile()
        }


def write_archive(path, members):
    with tarfile.open(path, "w:gz") as archive:
        for name, payload in sorted(members.items()):
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))


def refresh_manifest(members):
    artifact_names = sorted(VERIFY.EXPECTED_ARTIFACTS)
    rows = [
        f"{hashlib.sha256(members['artifacts/' + name]).hexdigest()}  ./{name}"
        for name in artifact_names
    ]
    members["artifacts/SHA256SUMS"] = ("\n".join(rows) + "\n").encode("ascii")


class UbootNoMediaExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ARCHIVE.is_file() or not BASELINE.is_file():
            raise unittest.SkipTest("pinned local U-Boot evidence is unavailable")
        cls.baseline = BASELINE.read_bytes()
        cls.seed = VERIFY.config_gate.prepare_seed(cls.baseline)
        cls.members = archive_members(ARCHIVE)

    def test_exact_export_passes_and_leaves_boot_inputs_unselected(self):
        result = VERIFY.verify_archive(ARCHIVE, BASELINE, self._seed_file())

        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["archive"]["inner_artifact_count"], 22)
        self.assertEqual(result["source_revision"], VERIFY.EXPECTED_REVISION)
        self.assertTrue(result["configuration"]["resolved_diff_reconstructs_config"])
        self.assertTrue(result["configuration"]["required_off_ok"])
        self.assertFalse(result["flat_candidate"]["boot_qualified"])
        self.assertTrue(result["flat_candidate"]["appended_control_dtb_matches_flat"])
        self.assertIsNone(result["flat_candidate"]["prospective_load_address"])
        self.assertEqual(result["placement"]["status"], "BLOCKED")
        self.assertIsNone(result["placement"]["selected_fit"])
        self.assertIsNone(result["placement"]["effective_linux_fdt"])

        commands = set(result["commands"]["registered"])
        self.assertTrue(REQUIRED_MANUAL_COMMANDS <= commands)
        self.assertTrue(ABSENT_WRITE_COMMANDS.isdisjoint(commands))
        self.assertIn("gpio", commands)
        self.assertIn("bind", commands)
        self.assertIn("sysboot", commands)
        self.assertIn("mw", commands)
        self.assertIn("go", commands)
        self.assertIn("run", commands)
        self.assertIn("source", commands)
        prompt = result["commands"]["prompt"]
        self.assertFalse(prompt["prompt_witnessed"])
        self.assertEqual(prompt["default_bootdelay"], "-1")
        self.assertEqual(
            prompt["subcommands"]["cmd_env_sub"],
            ("default", "delete", "edit", "export", "grep", "import", "print", "run", "set", "exists"),
        )
        self.assertIn("loados", prompt["subcommands"]["cmd_bootm_sub"])
        self.assertFalse(prompt["control_dtb_config_present"])
        self.assertTrue(all(
            value == "disabled"
            for value in prompt["control_dtb_i2c_status"].values()
        ))

    def test_reenabled_targeted_command_is_rejected_after_manifest_refresh(self):
        members = dict(self.members)
        command_name = "artifacts/command-table.txt"
        members[command_name] += b"04047000 D _u_boot_list_2_cmd_2_i2c\n"
        refresh_manifest(members)
        self._assert_synthetic_rejected(members, "targeted persistent commands remain")

    def test_removed_required_manual_command_is_rejected(self):
        members = dict(self.members)
        command_name = "artifacts/command-table.txt"
        members[command_name] = b"".join(
            line for line in members[command_name].splitlines(keepends=True)
            if b"_u_boot_list_2_cmd_2_bootm" not in line
        )
        refresh_manifest(members)
        self._assert_synthetic_rejected(members, "manual command registrations missing")

    def test_changed_dtb_suffix_cannot_pass_flat_pairing(self):
        members = dict(self.members)
        flat_name = "artifacts/navigator-uboot-review-only.bin"
        changed = bytearray(members[flat_name])
        changed[-1] ^= 0x01
        members[flat_name] = bytes(changed)
        refresh_manifest(members)
        self._assert_synthetic_rejected(members, "flat image differs from the pinned candidate")

    def test_resolved_diff_must_reconstruct_the_exported_config(self):
        members = dict(self.members)
        name = "artifacts/resolved.diff"
        members[name] += b"\n# inconsistent trailing change\n"
        refresh_manifest(members)
        self._assert_synthetic_rejected(
            members, "unified diff"
        )

    def test_command_address_must_match_the_linked_elf(self):
        members = dict(self.members)
        name = "artifacts/command-table.txt"
        original = members[name]
        members[name] = original.replace(
            b"040466c4 D _u_boot_list_2_cmd_2_bootm",
            b"040466c8 D _u_boot_list_2_cmd_2_bootm",
            1,
        )
        self.assertNotEqual(original, members[name])
        refresh_manifest(members)
        self._assert_synthetic_rejected(
            members, "command-table ELF address mismatch for bootm"
        )

    def _seed_file(self):
        if not hasattr(self, "_scratch"):
            self._scratch = tempfile.TemporaryDirectory(dir=ROOT / "build")
            self.addCleanup(self._scratch.cleanup)
            self._seed = Path(self._scratch.name) / "review.seed"
            self._seed.write_bytes(self.seed)
        return self._seed

    def _assert_synthetic_rejected(self, members, message):
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as scratch:
            path = Path(scratch) / "mutated.tar.gz"
            write_archive(path, members)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            size = path.stat().st_size
            with mock.patch.object(VERIFY, "EXPECTED_ARCHIVE_SHA256", digest), \
                 mock.patch.object(VERIFY, "EXPECTED_ARCHIVE_SIZE", size):
                with self.assertRaisesRegex(VERIFY.VerificationError, message):
                    VERIFY.verify_archive(path, BASELINE, self._seed_file())


if __name__ == "__main__":
    unittest.main()
