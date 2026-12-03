"""Independent host fixtures for the pinned offline U-Boot config audit."""

import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = ROOT / "scripts" / "verification" / "w0_uboot_config.py"
SPEC = importlib.util.spec_from_file_location("w0_uboot_config", MODULE_PATH)
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


SAFE_MANUAL_CONFIG = """\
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
"""


class UbootConfigAuditTests(unittest.TestCase):
    def test_synthetic_minimal_manual_ram_controls_pass_but_never_qualify_boot(self):
        result = AUDIT.audit_config(SAFE_MANUAL_CONFIG)
        self.assertTrue(result["manual_ram_controls_ok"])
        self.assertEqual(result["missing_required"], [])
        self.assertEqual(result["enabled_forbidden"], [])
        self.assertFalse(result["boot_qualified"])

    def test_missing_manual_ram_guard_fails_closed(self):
        config = SAFE_MANUAL_CONFIG.replace("CONFIG_BOOTDELAY=-1\n", "")
        result = AUDIT.audit_config(config)
        self.assertFalse(result["manual_ram_controls_ok"])
        self.assertEqual(result["missing_required"], ["CONFIG_BOOTDELAY"])

    def test_autoboot_and_nonvolatile_backends_are_rejected(self):
        config = SAFE_MANUAL_CONFIG.replace("# CONFIG_USE_BOOTCOMMAND is not set\n", "").replace(
            "# CONFIG_MMC is not set\n", ""
        ) + "CONFIG_USE_BOOTCOMMAND=y\nCONFIG_MMC=y\n"
        result = AUDIT.audit_config(config)
        self.assertFalse(result["manual_ram_controls_ok"])
        self.assertEqual(result["enabled_forbidden"], ["CONFIG_MMC", "CONFIG_USE_BOOTCOMMAND"])

    def test_interactive_write_surfaces_are_reported_separately(self):
        config = SAFE_MANUAL_CONFIG + (
            "CONFIG_CMD_I2C=y\nCONFIG_CMD_EXT4_WRITE=y\nCONFIG_FAT_WRITE=y\n"
        )
        result = AUDIT.audit_config(config)
        self.assertTrue(result["manual_ram_controls_ok"])
        self.assertEqual(result["enabled_write_surfaces"], [
            "CONFIG_CMD_EXT4_WRITE", "CONFIG_CMD_I2C", "CONFIG_FAT_WRITE",
        ])
        self.assertFalse(result["boot_qualified"])

    def test_duplicate_and_malformed_settings_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            AUDIT.audit_config(SAFE_MANUAL_CONFIG + "CONFIG_CMDLINE=y\n")
        with self.assertRaisesRegex(ValueError, "malformed"):
            AUDIT.audit_config(SAFE_MANUAL_CONFIG + "CONFIG_MMC\n")
        invalid_bool = SAFE_MANUAL_CONFIG.replace("# CONFIG_MMC is not set\n", "") + "CONFIG_MMC=maybe\n"
        with self.assertRaisesRegex(ValueError, "invalid.*CONFIG_MMC"):
            AUDIT.audit_config(invalid_bool)

    def test_real_archived_config_exposes_eeprom_and_filesystem_write_commands(self):
        # This is the immutable extracted copy of the user-provided archive;
        # archive hashes and the exact config SHA are recorded in the evidence.
        config_path = ROOT / "build" / "uboot-review-independent" / "artifacts" / "u-boot.config"
        if not config_path.is_file():
            self.skipTest("authorized U-Boot evidence archive not extracted in this checkout")
        result = AUDIT.audit_config(config_path.read_text(encoding="utf-8"))
        self.assertTrue(result["manual_ram_controls_ok"])
        self.assertFalse(result["boot_qualified"])
        self.assertEqual(result["enabled_write_surfaces"], [
            "CONFIG_CMD_EXT4_WRITE", "CONFIG_CMD_I2C", "CONFIG_FAT_WRITE",
        ])
        self.assertEqual(result["other_review_surfaces"], [
            "CONFIG_CMD_FRU", "CONFIG_CMD_ZYNQ", "CONFIG_I2C_EEPROM", "CONFIG_NVMEM",
        ])


if __name__ == "__main__":
    unittest.main()
