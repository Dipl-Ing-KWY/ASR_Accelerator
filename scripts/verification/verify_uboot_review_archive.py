#!/usr/bin/env python3
"""Verify the pinned offline U-Boot review archive without extracting it.

This tool establishes artifact identity and linker-address facts only. It does
not establish a prospective boot address, RAM staging, or runtime reservation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
import tarfile
from pathlib import Path
from typing import Any


EXPECTED_ARCHIVE_SHA256 = "ce9ebb41c4c1bd93248745deea3cb61ade3a19c7d2e0a3bfc64b549c24371122"
EXPECTED_ARCHIVE_SIZE = 1_694_966
EXPECTED_REVISION = "a09d2660433d3d1ade6a14a82b21a13c2bbb3821"
EXPECTED_FLAT_SHA256 = "df4d2968b41f9ea0166d4373d3239c80243d8eebeb1181c2f6e25d261fade169"
EXPECTED_COMPLETE = b"REVIEW_ONLY\n"

# The manifest covers these 12 evidence artifacts. SHA256SUMS is itself
# separately checked against a digest pinned here to prevent manifest swap.
EXPECTED_MANIFEST_SHA256 = "6a0ed1fc8ef8340e556433c22318be8e8bca140601ae3f1f2a0c679e46b6a2ab"
EXPECTED_ARTIFACTS = {
    "compiler.txt",
    "control.dtb",
    "identity.txt",
    "kconfig.diff",
    "navigator-uboot-review-only.bin",
    "source.txt",
    "u-boot",
    "u-boot-nodtb.bin",
    "u-boot.config",
    "u-boot.map",
    "u-boot.nm.txt",
    "u-boot.readelf.txt",
}
PREFIX = "artifacts/"


class VerificationError(Exception):
    """An evidence check failed."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_archive(path: Path) -> tuple[dict[str, bytes], dict[str, Any]]:
    raw_hash = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            raw_hash.update(chunk)
    size = path.stat().st_size
    if size != EXPECTED_ARCHIVE_SIZE:
        raise VerificationError(f"archive size mismatch: got {size}, expected {EXPECTED_ARCHIVE_SIZE}")
    if raw_hash.hexdigest() != EXPECTED_ARCHIVE_SHA256:
        raise VerificationError(f"archive SHA256 mismatch: got {raw_hash.hexdigest()}")

    members: dict[str, bytes] = {}
    metadata: dict[str, Any] = {}
    try:
        with tarfile.open(path, "r:gz") as archive:
            for member in archive.getmembers():
                name = member.name.rstrip("/")
                if name in {"", "."}:
                    continue
                if name in members or name in metadata:
                    raise VerificationError(f"duplicate archive member: {name}")
                if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                    raise VerificationError(f"unsupported archive member type: {name}")
                if member.isdir():
                    metadata[name] = {"type": "directory"}
                    continue
                if not member.isfile() or name.startswith("/") or ".." in Path(name).parts:
                    raise VerificationError(f"unsafe or unsupported archive member: {name}")
                extracted = archive.extractfile(member)
                if extracted is None:
                    raise VerificationError(f"cannot read archive member: {name}")
                payload = extracted.read()
                if len(payload) != member.size:
                    raise VerificationError(f"member size mismatch: {name}")
                members[name] = payload
    except (tarfile.TarError, OSError) as exc:
        raise VerificationError(f"cannot read archive: {exc}") from exc

    required_names = {"COMPLETE", "artifacts/SHA256SUMS"} | {
        PREFIX + name for name in EXPECTED_ARTIFACTS
    }
    if set(members) != required_names:
        missing = sorted(required_names - set(members))
        extra = sorted(set(members) - required_names)
        raise VerificationError(f"archive member set mismatch; missing={missing}, extra={extra}")
    if members["COMPLETE"] != EXPECTED_COMPLETE:
        raise VerificationError("COMPLETE marker is not REVIEW_ONLY")
    metadata["archive_sha256"] = raw_hash.hexdigest()
    metadata["archive_size"] = size
    return members, metadata


def _manifest_checks(members: dict[str, bytes]) -> dict[str, str]:
    manifest = members["artifacts/SHA256SUMS"]
    if EXPECTED_MANIFEST_SHA256 and sha256(manifest) != EXPECTED_MANIFEST_SHA256:
        raise VerificationError("SHA256SUMS manifest digest mismatch")
    actual: dict[str, str] = {}
    for line_no, line in enumerate(manifest.decode("ascii").splitlines(), 1):
        match = re.fullmatch(r"([0-9a-f]{64})  \./([A-Za-z0-9_.-]+)", line)
        if not match:
            raise VerificationError(f"invalid SHA256SUMS line {line_no}")
        digest, name = match.groups()
        if name in actual:
            raise VerificationError(f"duplicate manifest entry: {name}")
        actual[name] = digest
    if set(actual) != EXPECTED_ARTIFACTS:
        raise VerificationError("SHA256SUMS entries do not match the pinned 12 artifact names")
    for name, digest in actual.items():
        got = sha256(members[PREFIX + name])
        if got != digest:
            raise VerificationError(f"inner SHA256 mismatch for {name}: got {got}, expected {digest}")
    if actual["navigator-uboot-review-only.bin"] != EXPECTED_FLAT_SHA256:
        raise VerificationError("flat candidate digest differs from the specifically pinned review image")
    return actual


def _parse_elf32(data: bytes) -> dict[str, Any]:
    if len(data) < 52 or data[:4] != b"\x7fELF":
        raise VerificationError("u-boot is not an ELF file")
    if data[4] != 1 or data[5] != 1 or data[6] != 1:
        raise VerificationError("expected ELF32 little-endian version 1")
    header = struct.unpack_from("<16sHHIIIIIHHHHHH", data, 0)
    (_ident, elf_type, machine, version, entry, phoff, shoff, flags, ehsize,
     phentsize, phnum, shentsize, shnum, shstrndx) = header
    if (elf_type, machine, version, ehsize) != (2, 40, 1, 52):
        raise VerificationError("expected ARM ELF32 ET_EXEC with standard ELF header")
    if phentsize != 32 or shentsize != 40:
        raise VerificationError("unexpected ELF32 table entry size")
    if phoff + phentsize * phnum > len(data) or shoff + shentsize * shnum > len(data):
        raise VerificationError("ELF table extends beyond file")

    phdrs = []
    for index in range(phnum):
        values = struct.unpack_from("<IIIIIIII", data, phoff + index * phentsize)
        p_type, offset, vaddr, paddr, filesz, memsz, pflags, align = values
        if offset + filesz > len(data):
            raise VerificationError(f"program header {index} extends beyond ELF file")
        phdrs.append({"type": p_type, "offset": offset, "vaddr": vaddr,
                      "paddr": paddr, "filesz": filesz, "memsz": memsz,
                      "flags": pflags, "align": align})
    loads = [segment for segment in phdrs if segment["type"] == 1]
    if len(loads) != 1:
        raise VerificationError(f"expected exactly one PT_LOAD segment, found {len(loads)}")

    raw_sections = []
    for index in range(shnum):
        raw_sections.append(struct.unpack_from("<IIIIIIIIII", data, shoff + index * shentsize))
    sections = raw_sections
    symbols: dict[str, int] = {}
    for section in sections:
        _name, sh_type, _flags, _addr, offset, size, link, _info, _align, entsize = section
        if sh_type != 2:  # SHT_SYMTAB
            continue
        if link >= len(sections) or entsize != 16 or size % entsize:
            raise VerificationError("malformed ELF symbol table")
        strings_sec = sections[link]
        strings = data[strings_sec[4]:strings_sec[4] + strings_sec[5]]
        sym_bytes = data[offset:offset + size]
        if len(strings) != strings_sec[5] or len(sym_bytes) != size:
            raise VerificationError("symbol table/string table outside ELF file")
        for pos in range(0, size, entsize):
            name_off, value, _sym_size, _info, _other, _shndx = struct.unpack_from("<IIIBBH", sym_bytes, pos)
            if name_off >= len(strings):
                continue
            end = strings.find(b"\0", name_off)
            if end < 0:
                continue
            name = strings[name_off:end].decode("ascii", errors="replace")
            if name:
                symbols.setdefault(name, value)
    # ELF LOAD bytes and objcopy's flat binary differ at alignment holes: the
    # linked file commonly stores zero-filled gaps, while objcopy emits 0xff.
    # Reconstruct the binary from allocated file-backed sections and make each
    # hole explicit instead of comparing raw PT_LOAD bytes.
    load = loads[0]
    reconstructed = bytearray(b"\xff" * load["filesz"])
    occupied: list[tuple[int, int]] = []
    load_sections = []
    for sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size, _link, _info, _align, _entsize in sections:
        if not (sh_flags & 0x2) or sh_size == 0:  # SHF_ALLOC
            continue
        file_end = sh_offset + sh_size
        if sh_offset < load["offset"] or file_end > load["offset"] + load["filesz"]:
            continue
        rel_start = sh_addr - load["vaddr"]
        rel_end = rel_start + sh_size
        if rel_start < 0 or rel_end > load["filesz"]:
            continue
        if any(rel_start < end and start < rel_end for start, end in occupied):
            raise VerificationError("overlapping allocated PROGBITS sections in PT_LOAD")
        occupied.append((rel_start, rel_end))
        reconstructed[rel_start:rel_end] = data[sh_offset:file_end]
        load_sections.append({"vaddr": sh_addr, "offset": sh_offset, "size": sh_size,
                              "relative_start": rel_start, "relative_end": rel_end})
    occupied.sort()
    gaps = []
    cursor = 0
    for gap_start, gap_end in occupied:
        if cursor < gap_start:
            gaps.append((cursor, gap_start))
        cursor = max(cursor, gap_end)
    if cursor < load["filesz"]:
        gaps.append((cursor, load["filesz"]))
    gap_bytes_are_zero = all(
        data[load["offset"] + begin:load["offset"] + end] == b"\x00" * (end - begin)
        for begin, end in gaps
    )
    return {"type": elf_type, "machine": machine, "entry": entry, "flags": flags,
            "program_headers": phdrs, "load_segment": load, "symbols": symbols,
            "objcopy_reconstruction": bytes(reconstructed), "load_sections": load_sections,
            "load_gaps": gaps, "load_gap_source_bytes_zero": gap_bytes_are_zero}


def _parse_map_symbols(map_data: bytes) -> dict[str, int]:
    symbols: dict[str, int] = {}
    pattern = re.compile(r"^\s*0x([0-9a-fA-F]+)\s+(?:0x[0-9a-fA-F]+\s+)?([A-Za-z_.$][\w.$]*)\b")
    for line in map_data.decode("utf-8", errors="replace").splitlines():
        match = pattern.match(line)
        if match:
            value, name = match.groups()
            symbols[name] = int(value, 16)
    return symbols


def verify_archive(path: Path) -> dict[str, Any]:
    members, archive_info = _read_archive(path)
    digests = _manifest_checks(members)
    identity = members[PREFIX + "identity.txt"].decode("utf-8", errors="replace")
    source = members[PREFIX + "source.txt"].decode("utf-8", errors="replace")
    if f"revision={EXPECTED_REVISION}" not in source:
        raise VerificationError("source.txt does not pin the expected source revision")
    if f"Current SHA256: {EXPECTED_FLAT_SHA256}" not in identity or "identical: False" not in identity:
        raise VerificationError("identity.txt does not distinguish the flat candidate from historical image")
    if "OFFLINE REVIEW ONLY; NOT BOOT-QUALIFIED" not in identity:
        raise VerificationError("identity.txt lacks the offline-only qualification")

    flat = members[PREFIX + "navigator-uboot-review-only.bin"]
    nodtb = members[PREFIX + "u-boot-nodtb.bin"]
    control_dtb = members[PREFIX + "control.dtb"]
    if flat != nodtb + control_dtb:
        raise VerificationError("flat candidate is not exactly nodtb followed by control.dtb")

    elf_data = members[PREFIX + "u-boot"]
    elf = _parse_elf32(elf_data)
    segment = elf["load_segment"]
    if elf["entry"] != 0x04000000:
        raise VerificationError(f"unexpected ELF linked entry: 0x{elf['entry']:08x}")
    if segment["vaddr"] != 0x04000000 or segment["paddr"] != 0x04000000:
        raise VerificationError("PT_LOAD linked VMA/PADDR does not match pinned linked base")
    if segment["filesz"] != len(nodtb) or segment["memsz"] < segment["filesz"]:
        raise VerificationError("PT_LOAD size does not match nodtb flat load image")
    load_bytes = elf_data[segment["offset"]:segment["offset"] + segment["filesz"]]
    if not elf["load_sections"] or elf["objcopy_reconstruction"] != nodtb:
        raise VerificationError("allocated ELF sections do not reconstruct u-boot-nodtb.bin")
    if not elf["load_gap_source_bytes_zero"]:
        raise VerificationError("ELF bytes in objcopy alignment gaps are not zero as expected")
    if len(nodtb) != segment["filesz"] or len(load_bytes) != segment["filesz"]:
        raise VerificationError("ELF PT_LOAD file extent length mismatch")

    map_symbols = _parse_map_symbols(members[PREFIX + "u-boot.map"])
    symbols = elf["symbols"]
    key_symbols = ["__image_copy_start", "_start", "__image_copy_end",
                   "__rel_dyn_start", "__rel_dyn_end", "_image_binary_end",
                   "_end", "__bss_start", "__bss_end"]
    selected = {}
    for name in key_symbols:
        if name not in symbols or name not in map_symbols:
            raise VerificationError(f"required ELF/map symbol missing: {name}")
        if symbols[name] != map_symbols[name]:
            raise VerificationError(
                f"ELF/map symbol disagreement for {name}: 0x{symbols[name]:x} vs 0x{map_symbols[name]:x}"
            )
        selected[name] = symbols[name]
    start = selected["__image_copy_start"]
    copied_end = selected["__image_copy_end"]
    rel_start = selected["__rel_dyn_start"]
    rel_end = selected["__rel_dyn_end"]
    bss_start = selected["__bss_start"]
    bss_end = selected["__bss_end"]
    if start != elf["entry"] or copied_end <= start or rel_start != copied_end:
        raise VerificationError("linker copy-image/relocation boundary is inconsistent")
    if not (copied_end == rel_start <= rel_end == selected["_end"] == selected["_image_binary_end"]):
        raise VerificationError("linker relocation-table/image-end boundaries are inconsistent")
    if bss_end < bss_start or bss_start != copied_end:
        raise VerificationError("linker BSS boundary is inconsistent with copy-image end")
    if segment["vaddr"] + segment["memsz"] != rel_end:
        raise VerificationError("ELF PT_LOAD memory extent does not match linker image end")

    intervals = [
        {"name": "PT_LOAD file-backed linked image", "kind": "linked_elf_vaddr_paddr",
         "start": segment["vaddr"], "end_exclusive": segment["vaddr"] + segment["filesz"]},
        {"name": "U-Boot image-copy core", "kind": "linked_map_image_copy",
         "start": start, "end_exclusive": copied_end},
        {"name": "relocation records", "kind": "linked_map_relocation_table",
         "start": rel_start, "end_exclusive": rel_end},
        {"name": "BSS clear interval", "kind": "linked_map_bss",
         "start": bss_start, "end_exclusive": bss_end},
        {"name": "flat appended control FDT", "kind": "file_offset_only",
         "start": len(nodtb), "end_exclusive": len(flat)},
    ]
    for interval in intervals:
        interval["start_hex"] = f"0x{interval['start']:08x}"
        interval["end_exclusive_hex"] = f"0x{interval['end_exclusive']:08x}"
    return {
        "status": "PASS",
        "scope": "offline identity, ELF/map pairing, and linked-address intervals only",
        "archive": archive_info,
        "artifact_sha256": digests,
        "source_revision": EXPECTED_REVISION,
        "historical_identity": "new flat hash differs from the previously hardware-witnessed 41151571 image; no evidence transfer",
        "elf": {"sha256": sha256(elf_data), "size": len(elf_data), "class": "ELF32",
                "machine": "ARM", "type": "ET_EXEC", "entry_linked": elf["entry"],
                "entry_linked_hex": f"0x{elf['entry']:08x}",
                "pt_load": {key: value for key, value in segment.items()},
                "selected_symbols_linked": {name: {"value": value, "hex": f"0x{value:08x}"}
                                             for name, value in selected.items()}},
        "flat_candidate": {"sha256": sha256(flat), "size": len(flat),
                           "nodtb_size": len(nodtb), "appended_control_dtb_size": len(control_dtb),
                           "pairing": "flat bytes exactly equal nodtb bytes concatenated with control.dtb",
                           "nodtb_pairing": "allocated ELF PT_LOAD file-backed sections reconstruct nodtb; objcopy alignment holes are 0xff"},
        "elf_flat_pairing": {"pt_load_raw_sha256": sha256(load_bytes),
                             "section_count": len(elf["load_sections"]),
                             "objcopy_gap_intervals_relative": [
                                 {"start": begin, "end_exclusive": end,
                                  "raw_elf_gap_bytes": "zero", "objcopy_flat_fill": "0xff"}
                                 for begin, end in elf["load_gaps"]]},
        "intervals": intervals,
        "placement": {"prospective_load_address": None, "runtime_relocation": None,
                      "runtime_stack_heap_scratch": None,
                      "reason": "ELF/map values are linked fields; no selected RAM-only boot inputs or execution establish staging/relocation"},
        "review_limits": [
            "No VM boot, board boot, or interactive U-Boot command was run by this verifier.",
            "PT_LOAD PADDR and VADDR are reported as ELF linked fields and are not physical placement proof.",
            "BSS and relocation table reuse the same linked start; this report records separate linker lifetimes and does not infer simultaneous physical occupancy.",
            "The appended control FDT is a file offset interval only; its runtime address is unselected.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="pinned evidence.tar.gz path")
    parser.add_argument("--json-out", type=Path, help="write deterministic JSON result to this path")
    args = parser.parse_args(argv)
    try:
        result = verify_archive(args.archive)
    except (VerificationError, OSError, UnicodeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
