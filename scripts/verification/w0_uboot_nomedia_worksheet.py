#!/usr/bin/env python3
"""Reproduce the blocked worksheet for the check-03 replacement boot chain."""

import argparse
import json
from pathlib import Path
import sys

from verify_uboot_nomedia_check import verify_archive
from verify_uboot_review_archive import VerificationError
from w0_boot_worksheet import EXPECTED_ARCHIVE_SHA256, prospective_intervals, replacement_members


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("uboot_archive", type=Path)
    parser.add_argument("uboot_inputs", type=Path)
    parser.add_argument("linux_archive", type=Path)
    args = parser.parse_args()
    try:
        uboot = verify_archive(args.uboot_archive, args.uboot_inputs / "baseline.config",
                               args.uboot_inputs / "seed.config")
        linux = replacement_members(args.linux_archive)
    except (OSError, ValueError, VerificationError, KeyError) as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 2
    worksheet = {
        "status": "BLOCKED",
        "boot_qualified": False,
        "reviewed_uboot": {
            "archive_sha256": uboot["archive"]["sha256"],
            "source_revision": uboot["source_revision"],
            "artifact_sha256": uboot["archive"]["artifact_sha256"],
            "seed_sha256": uboot["configuration"]["seed_sha256"],
            "flat_candidate": uboot["flat_candidate"],
        },
        "reviewed_linux": {"archive_sha256": EXPECTED_ARCHIVE_SHA256, "members": linux},
        "remaining_boot_inputs": dict.fromkeys((
            "fsbl", "ps_initialization_and_handoff", "routed_xsa_and_hp0_mapping_selection",
            "staging_and_entry_script", "manual_prompt_command_sequence", "volatile_environment",
            "replacement_fit", "selected_fit_configuration", "selected_initrd",
            "input_linux_dtb", "effective_linux_fdt",
        )),
        "physical_intervals": {
            **prospective_intervals(),
            "pre_lmb_external_staging_and_early_writes": None,
            "control_fdt_staging_and_relocation": None,
            "loados_before_linux_fdt_reservation_import": None,
            "final_uboot_lmb_reservations": None,
        },
    }
    print(json.dumps(worksheet, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
