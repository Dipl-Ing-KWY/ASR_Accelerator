"""Independent fixtures for the review-only no-media U-Boot config gate."""

import hashlib
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = ROOT / "scripts" / "verification" / "w0_uboot_nomedia_config.py"
sys.path.insert(0, str(MODULE_PATH.parent))
SPEC = importlib.util.spec_from_file_location("w0_uboot_nomedia_config", MODULE_PATH)
GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GATE)

REAL_CONFIG = ROOT / "build" / "host" / "w0-uboot-review-02" / "artifacts" / "u-boot.config"
PINNED_CONFIG_SHA256 = "7589a38492c7a5d029d514c58f7ade3c27b5c109ae30ef9f33daf451a98fbf5e"

REVIEW_ONLY = (
    "CONFIG_I2C",
    "CONFIG_DM_I2C",
    "CONFIG_I2C_MUX",
    "CONFIG_I2C_MUX_PCA954x",
    "CONFIG_CMD_I2C",
    "CONFIG_CMD_EEPROM",
    "CONFIG_CMD_FUSE",
    "CONFIG_I2C_EEPROM",
    "CONFIG_NVMEM",
    "CONFIG_CMD_FRU",
    "CONFIG_CMD_ZYNQ",
    "CONFIG_CMD_TLV_EEPROM",
    "CONFIG_W1_EEPROM",
    "CONFIG_EXT4_WRITE",
    "CONFIG_CMD_EXT4_WRITE",
    "CONFIG_CMD_FS_GENERIC",
    "CONFIG_FAT_WRITE",
    "CONFIG_SYS_I2C_CADENCE",
)

SAFE_RESOLVED_CONFIG = """\
CONFIG_ARM=y
CONFIG_ARCH_ZYNQ=y
CONFIG_OF_CONTROL=y
CONFIG_NO_NET=y
CONFIG_CMD_BDI=y
CONFIG_CMD_IMI=y
CONFIG_BOOTDELAY=-1
CONFIG_CMDLINE=y
CONFIG_CMD_BOOTM=y
CONFIG_BOOTM_LINUX=y
CONFIG_CMD_FDT=y
CONFIG_FIT=y
CONFIG_FIT_FULL_CHECK=y
CONFIG_LMB=y
CONFIG_OF_SEPARATE=y
CONFIG_ENV_IS_NOWHERE=y
# CONFIG_USE_BOOTCOMMAND is not set
# CONFIG_BOOTSTD is not set
# CONFIG_DISTRO_DEFAULTS is not set
# CONFIG_CMD_SAVEENV is not set
# CONFIG_MMC is not set
# CONFIG_MTD is not set
# CONFIG_SPI is not set
# CONFIG_DM_SPI is not set
# CONFIG_DM_SPI_FLASH is not set
# CONFIG_USB is not set
# CONFIG_NET is not set
# CONFIG_NET_LWIP is not set
# CONFIG_PCI is not set
# CONFIG_AHCI is not set
# CONFIG_SCSI is not set
# CONFIG_NVME is not set
# CONFIG_SPL is not set
# CONFIG_I2C is not set
# CONFIG_DM_I2C is not set
# CONFIG_I2C_MUX is not set
# CONFIG_I2C_MUX_PCA954x is not set
# CONFIG_SYS_I2C_CADENCE is not set
# CONFIG_CMD_I2C is not set
# CONFIG_CMD_EEPROM is not set
# CONFIG_CMD_FUSE is not set
# CONFIG_I2C_EEPROM is not set
# CONFIG_NVMEM is not set
# CONFIG_CMD_FRU is not set
# CONFIG_CMD_ZYNQ is not set
# CONFIG_CMD_TLV_EEPROM is not set
# CONFIG_W1_EEPROM is not set
# CONFIG_EXT4_WRITE is not set
# CONFIG_CMD_EXT4_WRITE is not set
# CONFIG_CMD_FS_GENERIC is not set
# CONFIG_FAT_WRITE is not set
"""


class UbootNoMediaConfigTests(unittest.TestCase):
    def test_synthetic_resolved_manual_ram_config_passes_review_gate(self):
        result = GATE.validate_resolved(SAFE_RESOLVED_CONFIG)
        self.assertTrue(result["manual_ram_controls_ok"])
        self.assertEqual(result["other_review_surfaces"], [])
        self.assertFalse(result["boot_qualified"])

    def test_pinned_real_config_is_negative_and_emits_candidate_seed(self):
        if not REAL_CONFIG.is_file():
            self.skipTest("verified U-Boot archive extraction is unavailable")
        original = REAL_CONFIG.read_bytes()
        self.assertEqual(hashlib.sha256(original).hexdigest(), PINNED_CONFIG_SHA256)

        with self.assertRaisesRegex(ValueError, "required-off|review|write|surface"):
            GATE.validate_resolved(original.decode("utf-8"), baseline_text=original.decode("utf-8"))

        seed = GATE.prepare_seed(original)
        self.assertNotEqual(seed, original)
        seed_text = seed.decode("utf-8")
        for symbol in REVIEW_ONLY:
            self.assertRegex(seed_text, rf"(?m)^# {symbol} is not set$")
        self.assertTrue(
            GATE.validate_resolved(seed_text, baseline_text=original.decode("utf-8"))[
                "manual_ram_controls_ok"
            ]
        )
        self.assertEqual(hashlib.sha256(REAL_CONFIG.read_bytes()).hexdigest(), PINNED_CONFIG_SHA256)

    def test_each_flagged_surface_fails_closed_when_enabled(self):
        for symbol in REVIEW_ONLY:
            with self.subTest(symbol=symbol):
                candidate = SAFE_RESOLVED_CONFIG.replace(
                    f"# {symbol} is not set\n", ""
                ) + f"{symbol}=y\n"
                with self.assertRaisesRegex(ValueError, "required-off|review|write|surface"):
                    GATE.validate_resolved(candidate)

    def test_manual_boot_requirement_and_inherited_media_forbidden_remain_enforced(self):
        without_cli = SAFE_RESOLVED_CONFIG.replace("CONFIG_CMDLINE=y\n", "")
        with self.assertRaisesRegex(ValueError, "required|manual"):
            GATE.validate_resolved(without_cli)

        with_media = SAFE_RESOLVED_CONFIG + "CONFIG_MMC=y\n"
        with self.assertRaisesRegex(ValueError, "forbidden|MMC|media"):
            GATE.validate_resolved(with_media)

    def test_baseline_comparison_rejects_an_unreviewed_new_active_symbol(self):
        candidate = SAFE_RESOLVED_CONFIG + "CONFIG_UNREVIEWED_STORAGE_WRITER=y\n"
        baseline_text = REAL_CONFIG.read_text(encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unexpected newly enabled symbols"):
            GATE.validate_resolved(candidate, baseline_text=baseline_text)

    def test_hidden_off_symbol_is_allowed_but_malformed_present_value_is_rejected(self):
        absent = SAFE_RESOLVED_CONFIG.replace("# CONFIG_EXT4_WRITE is not set\n", "")
        baseline_text = REAL_CONFIG.read_text(encoding="utf-8")
        self.assertTrue(
            GATE.validate_resolved(absent, baseline_text=baseline_text)["required_off_ok"]
        )

        malformed = SAFE_RESOLVED_CONFIG.replace(
            "# CONFIG_EXT4_WRITE is not set\n", "CONFIG_EXT4_WRITE=wat\n"
        )
        with self.assertRaisesRegex(ValueError, "required-off|invalid|state|value|CONFIG_EXT4_WRITE"):
            GATE.validate_resolved(malformed)

    def test_prepare_requires_exact_pinned_source_bytes(self):
        with self.assertRaisesRegex(ValueError, "hash|SHA|pinned"):
            GATE.prepare_seed(SAFE_RESOLVED_CONFIG.encode("utf-8"))

    def test_validate_cli_requires_verified_baseline_and_rejects_reenabled_surface(self):
        if not REAL_CONFIG.is_file():
            self.skipTest("verified U-Boot archive extraction is unavailable")
        baseline = REAL_CONFIG.read_bytes()
        candidate = GATE.prepare_seed(baseline)
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp_dir:
            temp = Path(temp_dir)
            candidate_path = temp / "candidate.config"
            baseline_path = temp / "baseline.config"
            candidate_path.write_bytes(candidate)
            baseline_path.write_bytes(baseline)

            accepted = subprocess.run(
                [sys.executable, "-B", str(MODULE_PATH), "validate", str(candidate_path),
                 "--baseline", str(baseline_path)],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(accepted.returncode, 0, accepted.stderr)

            missing_baseline = subprocess.run(
                [sys.executable, "-B", str(MODULE_PATH), "validate", str(candidate_path)],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(missing_baseline.returncode, 0)

            unsafe = candidate.decode("utf-8").replace(
                "# CONFIG_CMD_I2C is not set\n", "CONFIG_CMD_I2C=y\n"
            )
            candidate_path.write_text(unsafe, encoding="utf-8")
            rejected = subprocess.run(
                [sys.executable, "-B", str(MODULE_PATH), "validate", str(candidate_path),
                 "--baseline", str(baseline_path)],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(rejected.returncode, 0)


if __name__ == "__main__":
    unittest.main()
