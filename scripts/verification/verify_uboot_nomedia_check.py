#!/usr/bin/env python3
"""Verify the pinned offline no-media U-Boot export and resolved config."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tarfile
from pathlib import Path
from typing import Any

import verify_uboot_review_archive as elf_review
import w0_uboot_nomedia_config as config_gate
from w0_uboot_nomedia_prompt import inspect_prompt


EXPECTED_ARCHIVE_SHA256 = "6a68f0aec11cf425c567f121c12814d6a2058fd2dfaae40c1e68b04197971a67"
EXPECTED_ARCHIVE_SIZE = 2_045_939
EXPECTED_BASELINE_SHA256 = "7589a38492c7a5d029d514c58f7ade3c27b5c109ae30ef9f33daf451a98fbf5e"
EXPECTED_SEED_SHA256 = "76c2009e509fffbfb9e9f4715ac32fa809e31dfcf78d79887f1edc9f2b2d4955"
EXPECTED_FLAT_SHA256 = "3e8f72478bf7c82d993b59759e9997295d06001d833074051215038b049405b4"
EXPECTED_CONTROL_DTB_SHA256 = "be6f90025ee0de5a50e5753ad45c640feecb0827cf468c2d17b2a195688f9537"
EXPECTED_REVISION = "a09d2660433d3d1ade6a14a82b21a13c2bbb3821"
EXPECTED_ARTIFACTS = {
    "blocked-symbols.txt",
    "command-table.txt",
    "compiler.txt",
    "control.dtb",
    "identity.txt",
    "kconfig.diff",
    "linked-disassembly.txt",
    "linked-symbols.txt",
    "navigator-uboot-review-only.bin",
    "resolved-status.json",
    "resolved.diff",
    "selector-audit.txt",
    "source-autoboot.c",
    "source-fs.c",
    "source-main.c",
    "source.txt",
    "u-boot",
    "u-boot-nodtb.bin",
    "u-boot.config",
    "u-boot.map",
    "u-boot.nm.txt",
    "u-boot.readelf.txt",
}
EXPECTED_EXTRA_MEMBERS = {
    "review.log",
    "wrapper-exit.txt",
    "exit.txt",
    "phase.txt",
}

REQUIRED_COMMANDS = {
    "bdinfo", "bootm", "fdt", "iminfo", "printenv", "setenv"
}
ABSENT_COMMANDS = {
    "eeprom", "eraseenv", "ext4write", "fatwrite", "fuse", "fru", "i2c",
    "save", "saveenv", "tlv_eeprom", "zynq"
}
REVIEWED_OFF_SYMBOLS = {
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


VerificationError = elf_review.VerificationError


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _archive_members(path: Path) -> dict[str, bytes]:
    raw_hash = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            raw_hash.update(chunk)
    if path.stat().st_size != EXPECTED_ARCHIVE_SIZE:
        raise VerificationError("archive size differs from the pinned export")
    if raw_hash.hexdigest() != EXPECTED_ARCHIVE_SHA256:
        raise VerificationError("archive SHA-256 differs from the pinned export")

    files: dict[str, bytes] = {}
    seen: set[str] = set()
    try:
        with tarfile.open(path, "r:gz") as archive:
            for member in archive.getmembers():
                name = member.name.rstrip("/")
                if name in {"", "."}:
                    continue
                if name in seen:
                    raise VerificationError(f"duplicate archive member: {name}")
                seen.add(name)
                if member.isdir():
                    continue
                if (
                    not member.isfile()
                    or name.startswith("/")
                    or ".." in Path(name).parts
                ):
                    raise VerificationError(f"unsafe archive member: {name}")
                stream = archive.extractfile(member)
                if stream is None:
                    raise VerificationError(f"cannot read archive member: {name}")
                data = stream.read()
                if len(data) != member.size:
                    raise VerificationError(f"member length mismatch: {name}")
                files[name] = data
    except (OSError, tarfile.TarError) as error:
        raise VerificationError(f"cannot read archive: {error}") from error

    expected_names = {"COMPLETE", "artifacts/SHA256SUMS"} | EXPECTED_EXTRA_MEMBERS | {
        f"artifacts/{name}" for name in EXPECTED_ARTIFACTS
    }
    if set(files) != expected_names:
        raise VerificationError(
            "archive members differ from pinned 22 artifacts and manifest"
        )
    if files["COMPLETE"] != b"REVIEW_ONLY\n":
        raise VerificationError("archive COMPLETE does not identify a review export")
    if (files["phase.txt"], files["exit.txt"], files["wrapper-exit.txt"]) != (
        b"BUILD_AND_LINKED_CHECKS_PASS\n", b"0\n", b"0\n"
    ):
        raise VerificationError("archive build and wrapper completion records disagree")
    return files


def _manifest_checks(files: dict[str, bytes]) -> dict[str, str]:
    actual: dict[str, str] = {}
    for line_no, line in enumerate(
        files["artifacts/SHA256SUMS"].decode("ascii").splitlines(), 1
    ):
        match = re.fullmatch(r"([0-9a-f]{64})  \./([A-Za-z0-9_.-]+)", line)
        if not match:
            raise VerificationError(f"invalid inner manifest line {line_no}")
        digest, name = match.groups()
        if name in actual:
            raise VerificationError(f"duplicate inner manifest entry {name}")
        actual[name] = digest
    if set(actual) != EXPECTED_ARTIFACTS:
        raise VerificationError("inner manifest does not contain the pinned 22 files")
    for name, digest in actual.items():
        if _sha(files[f"artifacts/{name}"]) != digest:
            raise VerificationError(f"inner SHA-256 mismatch for {name}")
    if actual["navigator-uboot-review-only.bin"] != EXPECTED_FLAT_SHA256:
        raise VerificationError("flat image differs from the pinned candidate")
    if actual["control.dtb"] != EXPECTED_CONTROL_DTB_SHA256:
        raise VerificationError("control FDT differs from the prior reviewed input")
    return actual


def _apply_unified_diff(baseline: str, patch: str) -> str:
    """Apply a standard unified diff while requiring each context line to match."""
    source = baseline.splitlines(keepends=True)
    patch_lines = patch.splitlines(keepends=True)
    output: list[str] = []
    source_pos = 0
    patch_pos = 0
    saw_hunk = False
    hunk_pattern = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

    while patch_pos < len(patch_lines):
        header = patch_lines[patch_pos].rstrip("\r\n")
        if not header.startswith("@@"):
            patch_pos += 1
            continue
        match = hunk_pattern.match(header)
        if not match:
            raise VerificationError("malformed unified diff hunk header")
        saw_hunk = True
        old_start = int(match.group(1))
        old_count = int(match.group(2) or "1")
        target_pos = old_start - 1 if old_start else 0
        if target_pos < source_pos or target_pos > len(source):
            raise VerificationError("unified diff hunk has invalid source offset")
        output.extend(source[source_pos:target_pos])
        source_pos = target_pos
        patch_pos += 1
        consumed = 0

        while patch_pos < len(patch_lines):
            line = patch_lines[patch_pos]
            if line.startswith("@@"):
                break
            if line.startswith("\\"):
                patch_pos += 1
                continue
            if not line or line[0] not in " +-":
                raise VerificationError("malformed unified diff hunk line")
            prefix, content = line[0], line[1:]
            if prefix in " -":
                if source_pos >= len(source) or source[source_pos] != content:
                    raise VerificationError("resolved.diff context does not match baseline")
                source_pos += 1
                consumed += 1
            if prefix in " +":
                output.append(content)
            patch_pos += 1
        if consumed != old_count:
            raise VerificationError("unified diff hunk source count mismatch")
    if not saw_hunk:
        raise VerificationError("resolved.diff has no hunks")
    output.extend(source[source_pos:])
    return "".join(output)


def _command_addresses(text: str) -> dict[str, int]:
    addresses = {}
    for line in text.splitlines():
        match = re.fullmatch(
            r"([0-9a-fA-F]+)\s+\w\s+_u_boot_list_2_cmd_2_([A-Za-z0-9_]+)",
            line.strip(),
        )
        if match:
            address, name = match.groups()
            addresses[name] = int(address, 16)
    return addresses


def verify_archive(
    archive_path: Path, baseline_path: Path, seed_path: Path
) -> dict[str, Any]:
    baseline = baseline_path.read_bytes()
    seed = seed_path.read_bytes()
    if _sha(baseline) != EXPECTED_BASELINE_SHA256:
        raise VerificationError("baseline.config SHA-256 mismatch")
    if _sha(seed) != EXPECTED_SEED_SHA256:
        raise VerificationError("seed.config SHA-256 mismatch")
    if config_gate.prepare_seed(baseline) != seed:
        raise VerificationError("seed is not the deterministic pinned review seed")

    files = _archive_members(archive_path)
    digests = _manifest_checks(files)
    prefix = "artifacts/"
    config_bytes = files[prefix + "u-boot.config"]
    config_text = config_bytes.decode("utf-8")
    baseline_text = baseline.decode("utf-8")
    seed_text = seed.decode("utf-8")
    config_result = config_gate.validate_resolved(
        config_text, baseline_text=baseline_text
    )
    seed_settings = config_gate._settings(seed_text)
    resolved_settings = config_gate._settings(config_text)
    if any(resolved_settings.get(name) not in (None, "n") for name in REVIEWED_OFF_SYMBOLS):
        raise VerificationError("resolved config re-enables a reviewed-off write selector")
    if any(seed_settings.get(name) != "n" for name in REVIEWED_OFF_SYMBOLS):
        raise VerificationError("pinned seed does not turn off every reviewed symbol")

    diff_text = files[prefix + "resolved.diff"].decode("utf-8")
    if _apply_unified_diff(baseline_text, diff_text) != config_text:
        raise VerificationError("archived resolved.diff does not reconstruct u-boot.config")

    source_text = files[prefix + "source.txt"].decode("utf-8")
    if f"revision={EXPECTED_REVISION}" not in source_text:
        raise VerificationError("source.txt does not identify the pinned U-Boot revision")
    identity = files[prefix + "identity.txt"].decode("utf-8")
    if "OFFLINE REVIEW ONLY; NOT BOOT-QUALIFIED" not in identity:
        raise VerificationError("identity.txt omits the offline-only limit")
    if f"Current SHA256: {EXPECTED_FLAT_SHA256}" not in identity:
        raise VerificationError("identity.txt does not bind the new flat candidate")

    flat = files[prefix + "navigator-uboot-review-only.bin"]
    nodtb = files[prefix + "u-boot-nodtb.bin"]
    control_dtb = files[prefix + "control.dtb"]
    if flat != nodtb + control_dtb:
        raise VerificationError("flat candidate is not nodtb followed by control FDT")

    elf_data = files[prefix + "u-boot"]
    elf = elf_review._parse_elf32(elf_data)
    segment = elf["load_segment"]
    if elf["objcopy_reconstruction"] != nodtb:
        raise VerificationError("ELF allocated load sections do not reconstruct nodtb")
    map_symbols = elf_review._parse_map_symbols(files[prefix + "u-boot.map"])
    selected_symbols = {}
    for name in ("_start", "_end", "__bss_start", "__bss_end"):
        if name not in elf["symbols"] or name not in map_symbols:
            raise VerificationError(f"ELF/map is missing symbol {name}")
        if elf["symbols"][name] != map_symbols[name]:
            raise VerificationError(f"ELF/map symbol disagreement for {name}")
        selected_symbols[name] = elf["symbols"][name]
    if elf["entry"] != selected_symbols["_start"]:
        raise VerificationError("ELF entry and _start disagree")
    if segment["filesz"] != len(nodtb):
        raise VerificationError("ELF PT_LOAD file extent differs from nodtb size")

    command_text = files[prefix + "command-table.txt"].decode("utf-8")
    command_addresses = _command_addresses(command_text)
    commands = set(command_addresses)
    if not REQUIRED_COMMANDS <= commands:
        raise VerificationError(
            f"manual command registrations missing: {sorted(REQUIRED_COMMANDS - commands)}"
        )
    if ABSENT_COMMANDS & commands:
        raise VerificationError(
            f"targeted persistent commands remain registered: {sorted(ABSENT_COMMANDS & commands)}"
        )
    for command, address in command_addresses.items():
        symbol = f"_u_boot_list_2_cmd_2_{command}"
        if elf["symbols"].get(symbol) != address:
            raise VerificationError(f"command-table ELF address mismatch for {command}")
    command_prefix = "_u_boot_list_2_cmd_2_"
    elf_commands = {name.removeprefix(command_prefix) for name in elf["symbols"]
                    if name.startswith(command_prefix)}
    if elf_commands != commands:
        raise VerificationError("exported command table omits linked ELF registrations")

    writer_symbols = {
        "i2c_eeprom_write",
        "do_i2c",
        "ext4fs_write",
        "file_fat_write",
        "fs_write",
        "do_save_wrapper",
    }
    linked_symbols = set(elf["symbols"])
    writer_symbols_present = sorted(writer_symbols & linked_symbols)
    if writer_symbols_present:
        raise VerificationError(
            f"targeted persistent writer symbols remain linked: {writer_symbols_present}"
        )
    if "fs_write_unsupported" not in linked_symbols:
        raise VerificationError("expected unsupported generic filesystem writer stub is absent")

    prompt = inspect_prompt(
        {
            "u-boot": elf_data,
            "control.dtb": control_dtb,
            "linked-disassembly.txt": files[prefix + "linked-disassembly.txt"],
        },
        elf,
    )

    return {
        "status": "PASS",
        "scope": "offline export integrity, resolved configuration, ELF pairing, and linked command table",
        "archive": {
            "sha256": EXPECTED_ARCHIVE_SHA256,
            "size": EXPECTED_ARCHIVE_SIZE,
            "inner_artifact_count": len(digests),
            "artifact_sha256": digests,
        },
        "source_revision": EXPECTED_REVISION,
        "configuration": {
            "baseline_sha256": _sha(baseline),
            "seed_sha256": _sha(seed),
            "resolved_sha256": _sha(config_bytes),
            "resolved_diff_sha256": digests["resolved.diff"],
            "seed_bytes_match_pinned_generator": True,
            "resolved_diff_reconstructs_config": True,
            "manual_ram_controls_ok": config_result["manual_ram_controls_ok"],
            "required_off_ok": config_result["required_off_ok"],
            "newly_enabled_symbols": config_result["newly_enabled_symbols"],
        },
        "flat_candidate": {
            "sha256": EXPECTED_FLAT_SHA256,
            "size": len(flat),
            "boot_qualified": False,
            "control_dtb_sha256": _sha(control_dtb),
            "appended_control_dtb_matches_flat": True,
            "linked_entry": elf["entry"],
            "linked_symbols": selected_symbols,
            "prospective_load_address": None,
            "runtime_relocation": None,
        },
        "commands": {
            "registered": sorted(commands),
            "required_manual_present": sorted(REQUIRED_COMMANDS),
            "targeted_persistent_commands_absent": sorted(ABSENT_COMMANDS),
            "command_table_addresses_match_elf": True,
            "targeted_writer_symbols_absent": sorted(writer_symbols),
            "unsupported_fs_write_stub_present": True,
            "subcommand_semantics_reviewed": False,
            "prompt": prompt,
        },
        "residual_review": [
            "GPIO, bind/unbind, sysboot, arbitrary memory and execution commands remain in the linked command table.",
            "env and environment command subsets remain and require review against the selected script.",
            "The command table identifies top-level registrations only; it does not prove that every subcommand or alternate writer path is absent.",
            "The control FDT is appended to the flat U-Boot image and supplies the U-Boot prompt path. It is not the effective Linux payload FDT.",
        ],
        "placement": {
            "status": "BLOCKED",
            "selected_boot_script": None,
            "selected_environment": None,
            "selected_fit": None,
            "selected_initrd": None,
            "effective_linux_fdt": None,
            "physical_intervals": None,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--seed", required=True, type=Path)
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args(argv)
    try:
        result = verify_archive(args.archive, args.baseline, args.seed)
    except (OSError, UnicodeError, VerificationError, ValueError) as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 2
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
