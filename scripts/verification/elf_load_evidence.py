#!/usr/bin/env python3
"""Read-only ELF/hash evidence extractor for the pinned ARM kernel build.

This tool deliberately reports linked ELF addresses only. It never infers a
physical load/boot address from p_paddr, a zImage byte count, or linker symbols.
It reads members directly from the gzip tar archive and does not extract them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import tarfile
import io
from pathlib import Path
from pathlib import PurePosixPath

EXPECTED_ARCHIVE_SHA256 = "26aaf2a8f37ff27d57b6f60dddf9368b21cf7778236777239cd3e415e74df8b0"
EXPECTED_ARCHIVE_SIZE = 24_971_569
EXPECTED_CONFIG_SHA256 = "6fe50c79f6ec5d64d30f89e0c7990d3e176bfdf62f9d9ba2bb3dac0053ff7fcb"
ARM_ELF_MACHINE = 40

INTERESTING = (
    "_text", "_stext", "_etext", "_sdata", "_edata", "__data_start",
    "__data_end", "__bss_start", "__bss_stop", "__bss_end", "_end",
    "__init_begin", "__init_end", "__image_copy_start", "__image_copy_end",
    "_start", "restart", "input_data", "input_data_end", "output_data",
    "output_data_end", "free_mem_ptr", "free_mem_end_ptr", "__image_end",
    "_sinittext", "_einittext", "__relocation_data_start",
    "wont_overwrite", "reloc_code_end", "decompress_kernel", "fdt_check_mem_start",
    "__piggy_size_addr", "_kernel_bss_size", "_got_start", "_got_end", "swapper_pg_dir",
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checked_slice(data: bytes, offset: int, size: int, what: str) -> bytes:
    if offset < 0 or size < 0 or offset + size > len(data):
        raise ValueError(f"truncated or invalid {what}: offset={offset} size={size}")
    return data[offset:offset + size]


def parse_elf(data: bytes, member: str) -> dict:
    if len(data) < 52 or data[:4] != b"\x7fELF":
        raise ValueError("not an ELF32 file")
    if data[4] != 1 or data[5] != 1:
        raise ValueError("expected ELF32 little-endian ARM artifact")
    # ELF32 header fields after ident.
    fields = struct.unpack_from("<HHIIIIIHHHHHH", data, 16)
    etype, machine, version, entry, phoff, shoff, flags, ehsize, phentsize, phnum, shentsize, shnum, shstrndx = fields
    if machine != ARM_ELF_MACHINE:
        raise ValueError(f"unexpected ELF machine {machine}; expected ARM (40)")
    if phentsize < 32 or shentsize < 40:
        raise ValueError("invalid ELF table entry size")
    segments = []
    for i in range(phnum):
        off = phoff + i * phentsize
        p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_flags, p_align = struct.unpack(
            "<IIIIIIII", checked_slice(data, off, 32, "program header")
        )
        if p_type == 1:  # PT_LOAD
            checked_slice(data, p_offset, p_filesz, "PT_LOAD bytes")
            if p_filesz > p_memsz or max(p_vaddr, p_paddr) + p_memsz > 1 << 32:
                raise ValueError("invalid ELF32 PT_LOAD memory extent")
            segments.append({
                "type": "PT_LOAD", "flags": p_flags, "align": p_align,
                "file_offset": p_offset,
                "file_size": p_filesz,
                "memory_size": p_memsz,
                "linked_virtual_half_open": [p_vaddr, p_vaddr + p_memsz],
                "elf_physical_field_half_open_linked_only": [p_paddr, p_paddr + p_memsz],
                "bss_or_zero_fill_bytes": p_memsz - p_filesz,
            })

    # Read symbol table and its linked string table, retaining selected names.
    symbols = []
    for i in range(shnum):
        sh = struct.unpack("<IIIIIIIIII", checked_slice(data, shoff + i * shentsize, 40, "section header"))
        sh_type, sh_offset, sh_size, sh_link, sh_entsize = sh[1], sh[4], sh[5], sh[6], sh[9]
        if sh_type != 2 or not sh_entsize:  # SHT_SYMTAB only
            continue
        if sh_link >= shnum:
            raise ValueError("symbol table has invalid string-table index")
        strsec = struct.unpack("<IIIIIIIIII", checked_slice(data, shoff + sh_link * shentsize, 40, "string section header"))
        strings = checked_slice(data, strsec[4], strsec[5], "symbol strings")
        table = checked_slice(data, sh_offset, sh_size, "symbol table")
        for pos in range(0, len(table) - sh_entsize + 1, sh_entsize):
            if sh_entsize < 16:
                raise ValueError("invalid ELF32 symbol entry size")
            nameoff, value, size, info, other, shndx = struct.unpack_from("<IIIBBH", table, pos)
            if nameoff >= len(strings):
                continue
            end = strings.find(b"\0", nameoff)
            if end < 0:
                continue
            name = strings[nameoff:end].decode("utf-8", "replace")
            if name and (name in INTERESTING or name.startswith((
                    "input_data", "output_data", "free_mem", "__bss_",
                    "__data_", "__image_copy_"))):
                symbols.append({"name": name, "linked_value": value, "size": size,
                                "section_index": shndx, "binding_type": info})
    return {
        "member": member, "sha256": sha256(data), "size": len(data),
        "elf_type": etype, "machine": machine, "entry_linked": entry,
        "flags": flags, "load_segments": segments, "selected_symbols": symbols,
        "address_semantics": "ELF linked fields only; no runtime physical placement established",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", help="read-only evidence.tar.gz or already verified evidence directory")
    ap.add_argument("--archive-sha256", default=EXPECTED_ARCHIVE_SHA256)
    ap.add_argument("--archive-size", type=int, default=EXPECTED_ARCHIVE_SIZE)
    ap.add_argument("--config-sha256", default=EXPECTED_CONFIG_SHA256)
    ap.add_argument("--config-member", help="exact archive member for resolved .config")
    ap.add_argument("--output", help="write JSON report; default stdout")
    args = ap.parse_args()
    try:
        source = Path(args.input)
        archive = None
        if source.is_dir():
            report_source = {"kind": "verified-directory-input", "path": str(source.resolve()),
                             "status": "directory members are individually hashed; archive identity must be verified separately"}
        else:
            archive = source.read_bytes()
            actual_archive_hash = sha256(archive)
            if len(archive) != args.archive_size or actual_archive_hash != args.archive_sha256:
                raise ValueError(f"archive identity mismatch: size={len(archive)} sha256={actual_archive_hash}")
            report_source = {"kind": "archive", "path": str(source.resolve()), "size": len(archive), "sha256": actual_archive_hash,
                             "status": "hash/size verified; caller must also verify COMPLETE marker"}
        report = {"input": report_source,
                  "resolved_config": None, "elf_artifacts": [],
                  "non_elf_artifacts": [],
                  "limitations": ["No physical boot/load address, decompressor runtime scratch range, or exclusivity is inferred.",
                                  "No assemble, image deployment, boot, DMA, or hardware operation is performed."]}
        if archive is not None:
            tf = tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz")
            members = tf.getmembers()
            names = [m.name for m in members]
            if len(names) != len(set(names)):
                raise ValueError("archive contains duplicate member paths")
            iterable = []
            for m in members:
                p = PurePosixPath(m.name)
                if p.is_absolute() or ".." in p.parts or not m.isfile():
                    continue
                src = tf.extractfile(m)
                if src is not None:
                    iterable.append((m.name, p, src.read()))
        else:
            iterable = []
            for path in sorted(p for p in source.rglob("*") if p.is_file()):
                rel = path.relative_to(source).as_posix()
                iterable.append((rel, PurePosixPath(rel), path.read_bytes()))
        for member_name, p, data in iterable:
            if args.config_member == member_name or (args.config_member is None and p.name in (".config", "maintenance.config.resolved")):
                ch = sha256(data)
                report["resolved_config"] = {"member": member_name, "sha256": ch,
                                              "expected_sha256": args.config_sha256,
                                              "verified": ch == args.config_sha256}
            if data.startswith(b"\x7fELF"):
                try:
                    report["elf_artifacts"].append(parse_elf(data, member_name))
                except ValueError as exc:
                    report["non_elf_artifacts"].append({"member": member_name, "sha256": sha256(data),
                                                        "parse_error": str(exc)})
            elif any(token in p.name.lower() for token in ("zimage", "image", "system.map", "map")):
                report["non_elf_artifacts"].append({"member": member_name, "size": len(data), "sha256": sha256(data)})
        if report["resolved_config"] is None:
            raise ValueError("resolved .config member not found; supply --config-member")
        if not report["resolved_config"]["verified"]:
            raise ValueError("resolved config SHA256 mismatch")
        if not report["elf_artifacts"]:
            raise ValueError("no ELF artifacts found in archive")
        output = json.dumps(report, indent=2, sort_keys=True) + "\n"
        if args.output:
            with open(args.output, "w", encoding="utf-8", newline="\n") as f:
                f.write(output)
        else:
            sys.stdout.write(output)
        return 0
    except (OSError, tarfile.TarError, ValueError, struct.error) as exc:
        print(f"elf_load_evidence: ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
