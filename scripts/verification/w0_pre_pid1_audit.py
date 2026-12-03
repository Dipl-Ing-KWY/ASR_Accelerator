#!/usr/bin/env python3
"""Hash-bound, read-only pre-PID1 evidence audit for the pinned W0 kernel build.

This tool records resolved configuration and linked-symbol facts. It does not
prove boot-time reachability or runtime behavior. In particular, initramfs and
init-selection semantics cannot be source-verified here because the supplied
pinned source subset does not include init/initramfs.c or init/main.c. The
linked startup paths are recorded as ELF observations, not proof of execution.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tarfile
from pathlib import Path
from typing import Any

from elf_load_evidence import sha256
from w0_pre_pid1_elf import inspect_startup_elf


EXPECTED_ARCHIVE_SHA256 = "26aaf2a8f37ff27d57b6f60dddf9368b21cf7778236777239cd3e415e74df8b0"
EXPECTED_ARCHIVE_SIZE = 24_971_569
EXPECTED_CONFIG_SHA256 = "6fe50c79f6ec5d64d30f89e0c7990d3e176bfdf62f9d9ba2bb3dac0053ff7fcb"
EXPECTED_VMLINUX_SHA256 = "431597b3986504049ac00a3fee4e35d871a0ce1ee796819fc4dc0b8bf3c8164b"
EXPECTED_SYSTEM_MAP_SHA256 = "e57ca60cfb18f4d1aace4f5e0ad7d29bb4d339af8427471f32f34506e3aa2414"
EXPECTED_KERNEL_REVIEW_SHA256 = "cc6d2e214ee1d4be85f76a7f8890270b43d54bbd9a62ec2ca827058851db286a"
PINNED_REVISION = "31626ef92ff11f9d3dee01926720572666fcc65a"

CONFIG_SELECTORS = (
    # Initramfs and command-line arbitration.
    "INITRAMFS_SOURCE", "INITRAMFS_FORCE", "BLK_DEV_INITRD", "RD_GZIP",
    "CMDLINE", "CMDLINE_FORCE", "CMDLINE_EXTEND",
    "DEFAULT_INIT", "BOOT_CONFIG", "ATAGS",
    # Persistent or externally sourced block/filesystem/network paths.
    "USB", "USB_STORAGE", "BLK_DEV_SD", "BLK_DEV_RAM", "ROOT_NFS", "IP_PNP",
    "NFS_FS", "MMC", "MTD", "MTD_SPI_NOR", "MTD_NAND", "UBI",
    "I2C", "EEPROM_AT24", "EEPROM_AT25", "NVMEM", "NVMEM_SYSFS", "SPI",
    "SPI_ZYNQ_QSPI", "PCI", "PCI_MSI", "PCIEPORTBUS", "PCIE_XILINX",
    "ATA", "EXT4_FS", "FAT_FS", "JFFS2_FS",
    # Driver/probe and platform failure-path exposure.
    "DMADEVICES", "DMA_ENGINE", "PL330_DMA", "MACB", "XILINX_WATCHDOG",
    "CADENCE_WATCHDOG", "WATCHDOG", "WATCHDOG_NOWAYOUT", "WATCHDOG_HANDLE_BOOT_ENABLED",
    "ARM_ZYNQ_CPUIDLE",
    "CPU_IDLE", "SUSPEND", "XILINX_XADC", "EDAC_SYNOPSYS", "OF_OVERLAY",
    "DEVMEM", "NET", "SERIAL_EARLYCON", "SERIAL_XILINX_PS_UART_CONSOLE",
)

STARTUP_SYMBOLS = (
    "do_populate_rootfs", "populate_rootfs", "kernel_init_freeable", "kernel_init",
    "prepare_namespace", "initrd_load", "run_init_process", "try_to_run_init_process",
    "early_init_dt_scan_chosen", "init_setup", "rdinit_setup", "setup_arch",
    "zynq_init_machine", "zynq_init_late", "zynq_irq_init", "zynq_timer_init",
    "zynq_memory_init", "zynq_early_slcr_init", "zynq_early_efuse_init",
    "zynq_pm_late_init", "zynq_cpuidle_probe", "zynq_clk_setup", "zynq_secondary_init",
    "cdns_wdt_probe", "w0_static_audit", "w0_static_clock_audit",
    "of_platform_default_populate_init", "of_platform_device_create_pdata",
    "of_platform_bus_create", "pl330_driver_init", "ip_auto_config",
    "ip_auto_config_setup", "clk_disable_unused",
)


def parse_config(config_text: str) -> dict[str, str | None]:
    """Return exact Kconfig values for audit selectors; absent stays None."""
    all_values: dict[str, str] = {}
    for line in config_text.splitlines():
        match = re.fullmatch(r"CONFIG_([A-Z0-9_]+)=(.*)", line)
        if match:
            all_values[match.group(1)] = match.group(2)
            continue
        match = re.fullmatch(r"# CONFIG_([A-Z0-9_]+) is not set", line)
        if match:
            all_values[match.group(1)] = "n"
    return {name: all_values.get(name) for name in CONFIG_SELECTORS}


def _read_member(tf: tarfile.TarFile, name: str) -> bytes:
    member = tf.getmember(name)
    if not member.isfile():
        raise ValueError(f"expected regular archive member: {name}")
    stream = tf.extractfile(member)
    if stream is None:
        raise ValueError(f"cannot read archive member: {name}")
    return stream.read()


def _read_hash_manifest(data: bytes) -> dict[str, str]:
    manifest: dict[str, str] = {}
    for line_no, line in enumerate(data.decode("ascii").splitlines(), 1):
        match = re.fullmatch(r"([0-9a-f]{64})  \./([A-Za-z0-9_.-]+)", line)
        if not match:
            raise ValueError(f"invalid SHA256SUMS row {line_no}")
        digest, basename = match.groups()
        if basename in manifest:
            raise ValueError(f"duplicate SHA256SUMS member: {basename}")
        manifest[basename] = digest
    if len(manifest) != 25:
        raise ValueError(f"expected 25 inner hashes, found {len(manifest)}")
    return manifest


def _parse_system_map(data: bytes) -> dict[str, str]:
    symbols: dict[str, str] = {}
    for line in data.decode("ascii", errors="strict").splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{8})\s+([A-Za-z])\s+(\S+)", line)
        if match:
            address, _, name = match.groups()
            symbols[name] = "0x" + address.lower()
    return symbols


def _check_source_subset(source_archive: Path) -> dict[str, Any]:
    """Hash-check the supplied pinned source subset and report missing init code."""
    result: dict[str, Any] = {
        "path": str(source_archive),
        "expected_sha256": EXPECTED_KERNEL_REVIEW_SHA256,
        "sha256": None,
        "identity": "missing",
        "files": {},
        "source_gaps": ["init/initramfs.c", "init/main.c"],
    }
    if not source_archive.is_file():
        return result
    source_bytes = source_archive.read_bytes()
    digest = sha256(source_bytes)
    result["sha256"] = digest
    if digest != EXPECTED_KERNEL_REVIEW_SHA256:
        result["identity"] = "mismatch"
        raise ValueError("kernel-review.tar SHA-256 mismatch")
    result["identity"] = "verified-subset"
    with tarfile.open(fileobj=io.BytesIO(source_bytes), mode="r:") as source_tf:
        names = {m.name for m in source_tf.getmembers() if m.isfile()}
        for path in ("init/initramfs.c", "init/main.c"):
            if path in names:
                result["source_gaps"].remove(path)
                file_bytes = _read_member(source_tf, path)
                result["files"][path] = {"sha256": sha256(file_bytes), "bytes": len(file_bytes)}
        platform = "drivers/of/platform.c"
        if platform in names:
            source = _read_member(source_tf, platform)
            result["files"][platform] = {"sha256": sha256(source), "bytes": len(source)}
            text = source.decode("utf-8", errors="replace")
            result["of_population_observation"] = {
                "file_hash_bound_by_archive": True,
                "availability_check_token_present": "of_device_is_available" in text,
                "scope": "source token observation only; exact paths require source review",
            }
    return result


def audit_archive(path: str | Path) -> dict[str, Any]:
    """Validate the approved export and return conservative host-side facts."""
    archive_path = Path(path)
    if not archive_path.is_file():
        raise ValueError(f"evidence archive does not exist: {archive_path}")
    archive_bytes = archive_path.read_bytes()
    archive_digest = sha256(archive_bytes)
    if len(archive_bytes) != EXPECTED_ARCHIVE_SIZE:
        raise ValueError(f"archive size mismatch: {len(archive_bytes)}")
    if archive_digest != EXPECTED_ARCHIVE_SHA256:
        raise ValueError("evidence archive SHA-256 mismatch")

    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as tf:
        members = tf.getmembers()
        names = [m.name for m in members]
        if len(names) != len(set(names)):
            raise ValueError("duplicate archive member name")
        expected_names = {"COMPLETE", "evidence", *("evidence/" + n for n in (
            "olddefconfig.log", "build.log", "maintenance.config.no-media-input",
            "image-sizes.txt", "vmlinux.nm.txt", "zImage-wrapper.elf.nm.txt",
            "SHA256SUMS", "SCOPE.txt", "zImage-wrapper.elf", "resolved-config.digest",
            "zImage", "recipe-inputs.sha256", "staged-audit-sources.sha256",
            "layout-sources.sha256", "vmlinux.readelf.txt", "toolchain.txt",
            "vmlinux.lds", "zImage-wrapper.lds", "zImage-wrapper.elf.readelf.txt",
            "config-seed.digest", "vmlinux", "System.map", "Image",
            "maintenance.config.resolved", "maintenance.config.seed",
            "zImage-wrapper.disassembly.txt",
        ))}
        if set(names) != expected_names:
            raise ValueError("unexpected evidence archive member set")
        complete = _read_member(tf, "COMPLETE").decode("ascii").strip()
        if complete != "REVIEW_ONLY evidence verified":
            raise ValueError("unexpected completion marker")
        manifest = _read_hash_manifest(_read_member(tf, "evidence/SHA256SUMS"))
        evidence_basenames = {
            Path(m.name).name for m in members if m.isfile() and m.name.startswith("evidence/")
        }
        if evidence_basenames != set(manifest) | {"SHA256SUMS"}:
            raise ValueError("SHA256SUMS does not cover the exact evidence member set")
        artifact_hashes: dict[str, str] = {}
        for basename, expected in manifest.items():
            content = _read_member(tf, "evidence/" + basename)
            actual = sha256(content)
            if actual != expected:
                raise ValueError(f"inner hash mismatch: {basename}")
            artifact_hashes[basename] = actual

        config_bytes = _read_member(tf, "evidence/maintenance.config.resolved")
        if sha256(config_bytes) != EXPECTED_CONFIG_SHA256:
            raise ValueError("resolved config SHA-256 mismatch")
        vmlinux = _read_member(tf, "evidence/vmlinux")
        if sha256(vmlinux) != EXPECTED_VMLINUX_SHA256:
            raise ValueError("vmlinux SHA-256 mismatch")
        map_bytes = _read_member(tf, "evidence/System.map")
        if sha256(map_bytes) != EXPECTED_SYSTEM_MAP_SHA256:
            raise ValueError("System.map SHA-256 mismatch")
        toolchain = _read_member(tf, "evidence/toolchain.txt").decode("utf-8", errors="replace")
        if PINNED_REVISION not in toolchain:
            raise ValueError("pinned Linux revision absent from toolchain evidence")
        map_text = map_bytes.decode("ascii")
        symbols = _parse_system_map(map_bytes)
        initcall_symbols = sorted(
            name for name in symbols if name.startswith("__initcall_") or
            re.fullmatch(r"__initcall[0-9A-Za-z_]+_(?:start|end)", name)
        )
        relevant_initcalls = [n for n in initcall_symbols if re.search(
            r"zynq|pl330|qspi|watchdog|w0_static|macb|ip_auto|clk_disable|of_platform",
            n, re.I,
        )]
        startup_elf = inspect_startup_elf(vmlinux, map_text)
        system_map_facts = {
            name: {"present": name in symbols, "linked_address": symbols.get(name)}
            for name in STARTUP_SYMBOLS
        }
        config_values = parse_config(config_bytes.decode("utf-8", errors="strict"))
        scope_text = _read_member(tf, "evidence/SCOPE.txt").decode("utf-8", errors="replace")

    source_archive = archive_path.resolve().parent.parent / "kernel-review.tar"
    source_review = _check_source_subset(source_archive)
    source_gaps = source_review["source_gaps"]
    source_semantics = {
        "external_initramfs_overwrite_or_force_arbitration": "source comparison unproven: exact init/initramfs.c absent",
        "rdinit_vs_init_cmdline_arbitration": "source comparison unproven: exact init/main.c absent",
        "missing_early_init_root_mount_fallback": "source comparison unproven: exact init/main.c absent",
        "conventional_init_fallback_after_exec_failure": "source comparison unproven: exact init/main.c absent",
    }
    return {
        "archive_identity": {"path": str(archive_path), "bytes": len(archive_bytes),
                             "sha256": archive_digest, "verified": True},
        "inner_artifact_hashes": artifact_hashes,
        "pinned_revision": PINNED_REVISION,
        "resolved_config_facts": config_values,
        "system_map_facts": system_map_facts,
        "initcall_symbols": {"count": len(initcall_symbols), "relevant": relevant_initcalls,
                             "meaning": "linked initcall records; not proof each runs or is reachable"},
        "of_population_fact": source_review.get("of_population_observation", {
            "file_hash_bound_by_archive": False,
            "availability_check_token_present": None,
            "scope": "unproven",
        }),
        "source_review": source_review,
        "source_gaps": source_gaps,
        "source_semantics": source_semantics,
        "startup_elf": startup_elf,
        "scope": scope_text.strip(),
        "runtime_status": "blocked_unproven",
        "runtime_claim": "no boot, pre-PID1 execution, root policy, or safe failure path is established by offline linked artifacts",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", help="read-only pinned evidence.tar.gz")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(audit_archive(args.archive), indent=2, sort_keys=True))
    except (OSError, tarfile.TarError, UnicodeError, ValueError) as exc:
        print(f"audit failed closed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
