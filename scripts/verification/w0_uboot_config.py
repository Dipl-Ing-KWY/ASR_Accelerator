#!/usr/bin/env python3
"""Report manual RAM boot controls and interactive write surfaces in U-Boot."""

import argparse
import hashlib
import json
import re
from pathlib import Path


REQUIRED = {
    "CONFIG_BOOTDELAY": "-1",
    **dict.fromkeys(("CONFIG_CMDLINE", "CONFIG_CMD_BOOTM", "CONFIG_BOOTM_LINUX",
                     "CONFIG_CMD_FDT", "CONFIG_FIT", "CONFIG_FIT_FULL_CHECK",
                     "CONFIG_LMB", "CONFIG_OF_SEPARATE", "CONFIG_ENV_IS_NOWHERE"), "y"),
}
FORBIDDEN = {
    "CONFIG_USE_BOOTCOMMAND", "CONFIG_BOOTSTD", "CONFIG_DISTRO_DEFAULTS",
    "CONFIG_CMD_SAVEENV", "CONFIG_MMC", "CONFIG_MTD", "CONFIG_SPI",
    "CONFIG_DM_SPI", "CONFIG_DM_SPI_FLASH", "CONFIG_USB", "CONFIG_NET",
    "CONFIG_NET_LWIP", "CONFIG_PCI", "CONFIG_AHCI", "CONFIG_SCSI", "CONFIG_NVME",
    "CONFIG_SPL",
}
WRITE_SURFACES = {
    "CONFIG_CMD_I2C", "CONFIG_CMD_EEPROM", "CONFIG_CMD_FUSE",
    "CONFIG_CMD_EXT4_WRITE", "CONFIG_FAT_WRITE", "CONFIG_CMD_SAVEENV",
}
REVIEW_SURFACES = {"CONFIG_CMD_ZYNQ", "CONFIG_CMD_FRU", "CONFIG_I2C_EEPROM", "CONFIG_NVMEM"}
ASSIGNMENT = re.compile(r"(CONFIG_[A-Za-z0-9_]+)=(.+)")
UNSET = re.compile(r"# (CONFIG_[A-Za-z0-9_]+) is not set")


def audit_config(text):
    settings = {}
    for line in text.splitlines():
        if match := ASSIGNMENT.fullmatch(line):
            name, value = match.groups()
        elif match := UNSET.fullmatch(line):
            name, value = match[1], "n"
        elif line.startswith(("CONFIG_", "# CONFIG_")):
            raise ValueError(f"malformed configuration line: {line}")
        else:
            continue
        if name in settings:
            raise ValueError(f"duplicate configuration symbol: {name}")
        if (name in FORBIDDEN | WRITE_SURFACES | REVIEW_SURFACES or name.startswith("CONFIG_ENV_IS_IN_")) and value not in ("y", "m", "n"):
            raise ValueError(f"invalid state for {name}: {value}")
        settings[name] = value
    active = {name for name, value in settings.items() if value in ("y", "m")}
    missing = sorted(name for name, value in REQUIRED.items() if settings.get(name) != value)
    forbidden = sorted((active & FORBIDDEN) | {name for name in active if name.startswith("CONFIG_ENV_IS_IN_")})
    return {
        "manual_ram_controls_ok": not missing and not forbidden,
        "missing_required": missing,
        "enabled_forbidden": forbidden,
        "enabled_write_surfaces": sorted(active & WRITE_SURFACES),
        "other_review_surfaces": sorted(active & REVIEW_SURFACES),
        "boot_qualified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    try:
        raw = args.config.read_bytes()
        result = audit_config(raw.decode("utf-8"))
    except (OSError, ValueError) as error:
        parser.exit(2, f"BLOCKED: {error}\n")
    result["config_sha256"] = hashlib.sha256(raw).hexdigest()
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
