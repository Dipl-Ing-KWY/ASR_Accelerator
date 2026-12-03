#!/usr/bin/env python3
"""Verify file provenance and emit a blocked RAM-maintenance input proposal."""

import argparse
import json
from pathlib import Path
import sys
import zlib

from validate_w0_pool_dt import parse_fdt
from w0_boot_worksheet import (
    EXPECTED_ARCHIVE_SHA256, HISTORICAL, child, digest, fit_payloads,
    prospective_intervals, replacement_members, string_prop, verified_bytes,
)


FIT_NAME = "W0-CLOCK100-NO-MEDIA-AUDIT.ub"
INLINE_DTB_SHA256 = "95509c013d5af06c7eb60ebec5a783a7eb55aea05c08127da1ac4acf3139dbf1"
INITRD_SHA256 = "fad2178aaf1ea7540d273c76bb0888ba765f1753fbcb19b7a8f2ac5075333bcd"
UBOOT_REPORT = Path(__file__).resolve().parents[2] / (
    "reports/P7-003/20261203-v06-08-ffn3-uboot-check03/export-audit.json"
)
UBOOT_REPORT_LF_SHA256 = "1ed40b8c33ce6c1ea56b90303b7f7f27424e7aa172b7f77122e3aadd6c0344a5"


def _startup_records(raw, wanted, *, exact):
    entries = {}
    offset = 0
    while offset + 110 <= len(raw):
        if raw[offset:offset + 6] != b"070701":
            raise ValueError("unexpected initrd newc header")
        mode = int(raw[offset + 14:offset + 22], 16)
        size = int(raw[offset + 54:offset + 62], 16)
        namesize = int(raw[offset + 94:offset + 102], 16)
        endname = offset + 110 + namesize
        begin = (endname + 3) & ~3
        end = begin + size
        if namesize < 1 or end > len(raw) or raw[endname - 1] != 0:
            raise ValueError("invalid or truncated initrd record")
        name = raw[offset + 110:endname - 1].decode("ascii").removeprefix("./")
        if name == "TRAILER!!!":
            if size or any(raw[end:]) or entries.keys() != wanted:
                raise ValueError("unexpected initrd trailer or startup inventory")
            return entries
        if exact and name not in wanted:
            raise ValueError(f"unreviewed initrd overlay entry: {name}")
        if name in wanted:
            if name in entries:
                raise ValueError(f"duplicate initrd startup record: {name}")
            content = raw[begin:end]
            record = {"sha256": digest(content), "mode": oct(mode)}
            if mode & 0o170000 == 0o120000:
                record["symlink"] = content.decode("ascii")
            if name == "etc/inittab":
                record["init_entries"] = [
                    line for line in content.decode("ascii").splitlines()
                    if any(term in line for term in (":sysinit:", ":initdefault:", "--autologin"))
                ]
            entries[name] = record
        offset = (end + 3) & ~3
    raise ValueError("initrd newc trailer missing")


def _initrd_startup(data):
    """Audit the base and the historical console overlay in archive order."""
    wanted = {"init", "etc/inittab", "etc/rcS.d/S04udev",
              "etc/rcS.d/S03mountall.sh", "etc/rcS.d/S06modutils.sh"}
    members = []
    for limit in (32 << 20, 4096):
        inflater = zlib.decompressobj(wbits=31)
        members.append(inflater.decompress(data, limit))
        if not inflater.eof:
            raise ValueError("expected a complete, bounded initrd gzip member")
        data = inflater.unused_data
    if data:
        raise ValueError("unexpected extra initrd gzip data")
    base = _startup_records(members[0], wanted, exact=False)
    overlay = _startup_records(members[1], {"etc/inittab"}, exact=True)
    return {
        "gzip_member_inflated_bytes": [len(member) for member in members],
        "startup_entries": {**base, **overlay},
        "base_inittab_sha256": base["etc/inittab"]["sha256"],
    }


def historical_payloads(fit_path, standalone_dtb_path):
    fit = verified_bytes(fit_path, HISTORICAL[FIT_NAME])
    candidates = fit_payloads(fit)
    tree, _ = parse_fdt(fit)
    configuration = string_prop(child(tree, "configurations"), "default")
    images = child(tree, "images")
    ramdisk = child(images, candidates["ramdisk"]["node"]).props["data"]
    inline_dtb = child(images, candidates["fdt"]["node"]).props["data"]
    standalone_dtb = verified_bytes(standalone_dtb_path, INLINE_DTB_SHA256)
    if inline_dtb != standalone_dtb or candidates["ramdisk"]["sha256"] != INITRD_SHA256:
        raise ValueError("recovered historical subimage identity mismatch")
    dt, reserved = parse_fdt(inline_dtb)
    chosen = child(dt, "chosen")
    axi = child(dt, "axi")
    status = {}
    for node in (child(dt, "matrix@43c40000"), child(axi, "mmc@e0100000"),
                 child(axi, "dma-controller@f8003000")):
        status[node.path] = (
            string_prop(node, "status") if "status" in node.props else "okay (implicit)"
        )
    proposed = {"selected": False, "inert_proven": False, "reusable_as_is": False}
    return {
        "source_fit": {"sha256": digest(fit), "bytes": len(fit), "configuration": configuration},
        "historical_kernel": {**candidates["kernel"], "selected": False},
        "initrd": {**candidates["ramdisk"], **proposed, **_initrd_startup(ramdisk)},
        "input_linux_dtb": {
            **candidates["fdt"], **proposed,
            "standalone_copy_matches_inline": True,
            "is_effective_linux_fdt": False,
            "historical_bootargs": string_prop(chosen, "bootargs"),
            "historical_fdt_header_reservations_half_open": reserved,
            "device_status": status,
        },
    }


def build_manifest(ram_dir, p0_dir, linux_archive, standalone_dtb_path):
    from w0_maintenance_handoff import review_handoff

    linux = replacement_members(linux_archive)
    payloads = historical_payloads(ram_dir / FIT_NAME, standalone_dtb_path)
    if linux["zImage"]["sha256"] == payloads["historical_kernel"]["sha256"]:
        raise ValueError("historical FIT unexpectedly identifies the replacement kernel")
    audit_text = UBOOT_REPORT.read_text(encoding="utf-8")
    if digest(audit_text.encode("utf-8")) != UBOOT_REPORT_LF_SHA256:
        raise ValueError("prior check-03 audit record SHA-256 mismatch")
    uboot = json.loads(audit_text)
    return {
        "status": "BLOCKED",
        "boot_qualified": False,
        "verified_inputs": {
            "handoff": review_handoff(
                p0_dir / "fsbl/executable.elf", p0_dir / "navigator-w0-100mhz.xsa",
                p0_dir / "fsbl/ps7_init.c",
            ),
            "architectural_hp0_ddr_decode": {
                "authority": "AMD UG585 v1.15 Table 1, system-level Address Map",
                "ddr_half_open": [0x00100000, 0x40000000],
                "excluded_ocm_aliases_half_open": [[0, 0x00100000], [0xfffc0000, 0x100000000]],
                "scope": "design address type, independent of low remap",
                "replacement_runtime_witnessed": False,
            },
            "replacement_linux": {"archive_sha256": EXPECTED_ARCHIVE_SHA256, "members": linux},
            "prior_uboot_review": {
                "report_lf_sha256": UBOOT_REPORT_LF_SHA256,
                "archive_sha256": uboot["archive"]["sha256"],
                "flat_candidate": uboot["flat_candidate"],
            },
            "historical_payloads": payloads,
        },
        "final_selection": dict.fromkeys((
            "fsbl_and_ps_initialization", "routed_handoff", "uboot", "external_staging_manifest",
            "manual_command_sequence", "volatile_environment", "replacement_fit",
            "selected_fit_configuration", "kernel", "initrd", "maintenance_pid1",
            "input_linux_dtb", "effective_linux_fdt",
        )),
        "prospective_addresses": {
            **prospective_intervals(),
            "fsbl_and_handoff": None,
            "uboot_entry": None,
            "pre_lmb_writes": None,
            "loados_writes_before_payload_fdt_reservations": None,
            "final_uboot_lmb_reservations": None,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("ram_dir", "p0_dir", "linux_archive", "standalone_dtb"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        result = build_manifest(args.ram_dir, args.p0_dir, args.linux_archive, args.standalone_dtb)
    except (OSError, ValueError, KeyError, zlib.error) as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
