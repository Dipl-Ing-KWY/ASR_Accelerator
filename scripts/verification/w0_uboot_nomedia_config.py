#!/usr/bin/env python3
"""Prepare and check a review-only U-Boot no-media config candidate."""

import argparse
import hashlib
import json
from pathlib import Path

import w0_uboot_config as audit


BASELINE_SHA256 = "7589a38492c7a5d029d514c58f7ade3c27b5c109ae30ef9f33daf451a98fbf5e"

# These commands and backends appeared in the exact archived config or were
# identified by the archived binary/config review as media-write surfaces.
REQUIRED_OFF = {
    "CONFIG_CMD_I2C",
    "CONFIG_CMD_EEPROM",
    "CONFIG_CMD_FUSE",
    "CONFIG_CMD_EXT4_WRITE",
    "CONFIG_EXT4_WRITE",
    "CONFIG_FAT_WRITE",
    "CONFIG_CMD_SAVEENV",
    "CONFIG_CMD_FS_GENERIC",
    "CONFIG_CMD_TLV_EEPROM",
    "CONFIG_CMD_FRU",
    "CONFIG_CMD_ZYNQ",
    "CONFIG_I2C_EEPROM",
    "CONFIG_NVMEM",
    "CONFIG_I2C",
    "CONFIG_DM_I2C",
    "CONFIG_I2C_MUX",
    "CONFIG_I2C_MUX_PCA954x",
    "CONFIG_SYS_I2C_CADENCE",
    "CONFIG_W1_EEPROM",
}
REQUIRED_MANUAL = {
    "CONFIG_ARM": "y",
    "CONFIG_ARCH_ZYNQ": "y",
    "CONFIG_OF_CONTROL": "y",
    "CONFIG_NO_NET": "y",
    "CONFIG_CMD_BDI": "y",
    "CONFIG_CMD_IMI": "y",
    **audit.REQUIRED,
}


def _settings(text):
    settings = {}
    for line in text.splitlines():
        if match := audit.ASSIGNMENT.fullmatch(line):
            name, value = match.groups()
        elif match := audit.UNSET.fullmatch(line):
            name, value = match[1], "n"
        elif line.startswith(("CONFIG_", "# CONFIG_")):
            raise ValueError(f"malformed configuration line: {line}")
        else:
            continue
        if name in settings:
            raise ValueError(f"duplicate configuration symbol: {name}")
        settings[name] = value
    return settings


def _check_baseline(raw):
    digest = hashlib.sha256(raw).hexdigest()
    if digest != BASELINE_SHA256:
        raise ValueError(
            f"baseline SHA-256 mismatch: expected {BASELINE_SHA256}, got {digest}"
        )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("baseline config is not UTF-8") from error
    audit.audit_config(text)
    settings = _settings(text)
    missing = sorted(REQUIRED_OFF - settings.keys())
    if missing:
        raise ValueError(f"baseline omits required review symbols: {missing}")
    return text, settings


def prepare_seed(raw):
    """Return a full config seed with only the review denylist changed."""
    text, settings = _check_baseline(raw)
    baseline_audit = audit.audit_config(text)
    if not baseline_audit["manual_ram_controls_ok"]:
        raise ValueError("pinned baseline lacks required manual RAM boot controls")

    replacements = {
        name: f"# {name} is not set"
        for name in REQUIRED_OFF
    }
    output = []
    seen = set()
    for line in text.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        match = audit.ASSIGNMENT.fullmatch(content)
        unset = audit.UNSET.fullmatch(content)
        name = match[1] if match else (unset[1] if unset else None)
        if name in replacements:
            ending = line[len(content):]
            output.append(replacements[name] + ending)
            seen.add(name)
        else:
            output.append(line)
    if seen != REQUIRED_OFF:
        raise ValueError(f"could not rewrite required symbols: {sorted(REQUIRED_OFF - seen)}")

    seed = "".join(output)
    validate_resolved(seed, baseline_text=text)
    return seed.encode("utf-8")


def validate_resolved(text, baseline_text=None):
    """Validate manual controls, inherited prohibitions, and write surfaces."""
    result = audit.audit_config(text)
    settings = _settings(text)

    missing_manual = sorted(
        name for name, value in REQUIRED_MANUAL.items() if settings.get(name) != value
    )
    if not result["manual_ram_controls_ok"] or missing_manual:
        raise ValueError(
            "manual RAM controls failed: "
            f"missing={sorted(set(result['missing_required']) | set(missing_manual))}, "
            f"forbidden={result['enabled_forbidden']}"
        )
    baseline_settings = None
    if baseline_text is not None:
        baseline_raw = baseline_text.encode("utf-8")
        _check_baseline(baseline_raw)
        baseline_settings = _settings(baseline_text)
    active_required_off = sorted(
        name for name in REQUIRED_OFF
        if settings.get(name) not in (None, "n")
    )
    if active_required_off:
        raise ValueError(f"required-off symbols are missing or active: {active_required_off}")

    if baseline_settings is not None:
        resolved_active = {name for name, value in settings.items() if value in ("y", "m")}
        baseline_active = {
            name for name, value in baseline_settings.items() if value in ("y", "m")
        }
        newly_enabled = sorted(resolved_active - baseline_active)
        if newly_enabled:
            raise ValueError(f"unexpected newly enabled symbols: {newly_enabled}")

    result.update(
        {
            "required_off_ok": True,
            "required_off_symbols": sorted(REQUIRED_OFF),
            "newly_enabled_symbols": [],
            "boot_qualified": False,
        }
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    prepare = commands.add_parser("prepare", help="write a review-only config seed")
    prepare.add_argument("baseline", type=Path)
    prepare.add_argument("output", type=Path)

    validate = commands.add_parser("validate", help="check resolved Kconfig output")
    validate.add_argument("config", type=Path)
    validate.add_argument("--baseline", required=True, type=Path)

    args = parser.parse_args()
    try:
        baseline_raw = args.baseline.read_bytes()
        if args.command == "prepare":
            candidate = prepare_seed(baseline_raw)
            with args.output.open("xb") as output:
                output.write(candidate)
            print(json.dumps({
                "status": "CANDIDATE_SEED_ONLY",
                "baseline_sha256": hashlib.sha256(baseline_raw).hexdigest(),
                "candidate_sha256": hashlib.sha256(candidate).hexdigest(),
                "output": str(args.output),
                "boot_qualified": False,
            }, indent=2, sort_keys=True))
            return 0

        config_raw = args.config.read_bytes()
        config_text = config_raw.decode("utf-8")
        baseline_text = baseline_raw.decode("utf-8")
        result = validate_resolved(config_text, baseline_text=baseline_text)
        result["config_sha256"] = hashlib.sha256(config_raw).hexdigest()
        result["baseline_sha256"] = hashlib.sha256(baseline_raw).hexdigest()
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except (OSError, UnicodeDecodeError, ValueError) as error:
        parser.exit(2, f"BLOCKED: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
