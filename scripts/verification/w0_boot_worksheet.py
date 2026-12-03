#!/usr/bin/env python3
"""Reproduce the blocked W0 replacement-boot worksheet from pinned inputs."""

import argparse
import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path

from elf_load_evidence import EXPECTED_ARCHIVE_SHA256, EXPECTED_CONFIG_SHA256
from validate_w0_pool_dt import parse_fdt


HISTORICAL = {
    "W0-CLOCK100-NO-MEDIA-AUDIT.ub": "0840239c81aa13f5cf8a86e43fccd54a498347127a6d51f62b143144c5a56808",
    "navigator-uboot-final.bin": "41151571b127ba3e559d709cc520e104a31a9fe5662834646a2c12ac0fc5186c",
    "asr-clock100-jtag-ram.tcl": "a2f2471c6c6369a94b1bdf7e4518b2634cf233c7bf5b84db4a986236abb8de30",
    "resume-verified-ram.tcl": "5b8511163d44450daefac50304df133092724c3fd3538a9a85a5d405c8bf0c3d",
    "phase2-20261203T143627034Z-uart.log": "6a95902db323b44355456f0bcd537076a20dbff34cfd861c1ec4841c54338979",
}
REPLACEMENT = {
    "zImage": "88616c07df080da9d1e742945b6c1142302480687a98b9e3b9142207880363e8",
    "Image": "9688e816a7464d08ee1c5c7ae9946450b76859207a544a7813e8abc25203c6c0",
    "maintenance.config.resolved": EXPECTED_CONFIG_SHA256,
    "zImage-wrapper.disassembly.txt": "132ad2a8ae159796b7d84d78a139780e3fa66172060400420afb8ad7470ef74c",
}


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def verified_bytes(path, expected):
    data = path.read_bytes()
    if digest(data) != expected:
        raise ValueError(f"{path.name}: SHA-256 mismatch")
    return data


def child(parent, name):
    matches = [node for node in parent.children if node.name == name]
    if len(matches) != 1:
        raise ValueError(f"FIT node absent or ambiguous: {name}")
    return matches[0]


def string_prop(node, name):
    value = node.props.get(name, b"")
    if not value.endswith(b"\0") or not value[:-1] or b"\0" in value[:-1]:
        raise ValueError(f"missing or invalid FIT property: {name}")
    return value[:-1].decode("ascii")


def fit_payloads(blob):
    root, _ = parse_fdt(blob)
    configs = child(root, "configurations")
    selected = child(configs, string_prop(configs, "default"))
    images = child(root, "images")
    result = {}
    for role in ("kernel", "fdt", "ramdisk"):
        name = string_prop(selected, role)
        node = child(images, name)
        data = node.props.get("data")
        if not data or any(prop in node.props for prop in ("data-offset", "data-position", "data-size")):
            raise ValueError(f"{role}: expected inline FIT payload")
        sha = digest(data)
        hashes = [part.props.get("value") for part in node.children
                  if part.props.get("algo") == b"sha256\0"]
        if hashes != [bytes.fromhex(sha)]:
            raise ValueError(f"{role}: FIT SHA-256 missing, ambiguous or mismatched")
        result[role] = {"node": name, "bytes": len(data), "sha256": sha}
    return result


def prospective_intervals():
    return dict.fromkeys((
        "uboot_staging", "uboot_relocation_heap_stack_tables", "fit_staging",
        "zimage_load", "wrapper_linked_to_physical", "wrapper_self_copy",
        "wrapper_stack_and_heap", "wrapper_translation_table", "kernel_output_and_bss",
        "initrd_staging_and_relocation", "fdt_copies_and_final", "linux_early_reservations",
    ))


def replacement_members(path):
    data = verified_bytes(path, EXPECTED_ARCHIVE_SHA256)
    members = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        if archive.extractfile("COMPLETE").read().strip() != b"REVIEW_ONLY evidence verified":
            raise ValueError("review completion marker missing or invalid")
        for name, sha in REPLACEMENT.items():
            blob = archive.extractfile(f"evidence/{name}").read()
            if digest(blob) != sha:
                raise ValueError(f"{name}: replacement member SHA-256 mismatch")
            members[name] = {"sha256": sha, "bytes": len(blob)}
    return members


def worksheet(archive, historical):
    replacement = replacement_members(archive)
    old_fit = verified_bytes(historical / "W0-CLOCK100-NO-MEDIA-AUDIT.ub",
                             HISTORICAL["W0-CLOCK100-NO-MEDIA-AUDIT.ub"])
    selected = fit_payloads(old_fit)
    for name, sha in HISTORICAL.items():
        if name != "W0-CLOCK100-NO-MEDIA-AUDIT.ub":
            verified_bytes(historical / name, sha)
    return {
        "status": "BLOCKED",
        "historical": {"file_sha256": HISTORICAL, "selected_payloads": selected,
                       "fit_matches_replacement_kernel":
                           selected["kernel"]["sha256"] == replacement["zImage"]["sha256"]},
        "prospective": {
            "kernel_archive_sha256": EXPECTED_ARCHIVE_SHA256,
            "kernel_members": replacement,
            "missing_pairs": {
                "uboot_elf_and_map": "No verified ELF/map pair for the historical no-media binary.",
                "boot_script_and_environment": "Historical commands only; replacement staging, limits and entry context not approved.",
                "fit_configuration": "No exact FIT selects the replacement zImage.",
                "initrd": "Historical inline bytes are recoverable; no replacement selection is bound.",
                "effective_dtb": "Historical inline DT and observed fixups do not identify replacement effective bytes.",
                "xsa_and_route": "Historical handoff and route are design evidence only; replacement artifact selection unbound.",
            },
            "physical_intervals": prospective_intervals(),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("historical", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(worksheet(args.archive, args.historical), indent=2, sort_keys=True))
    except (OSError, ValueError, tarfile.TarError, KeyError) as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
