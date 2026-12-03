#!/usr/bin/env python3
"""Fail-closed structural review for an inert W0 FFN3 pool candidate.

This tool never creates a reserved-memory node, configures an allocator, edits a
boot image, or establishes physical placement authority.  A passing result means
only that the supplied assertions fit the parsed DT and pinned source inputs.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import re
import struct
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
EXPECTED_DTB_SHA256 = "95509c013d5af06c7eb60ebec5a783a7eb55aea05c08127da1ac4acf3139dbf1"
ARM_OF_ARCHIVE_SHA256 = "41e9eda172f193eb2982545121974d59f2cebf67e2830e9294d3cf0f98a6bfb4"
KERNEL_REVIEW_ARCHIVE_SHA256 = "cc6d2e214ee1d4be85f76a7f8890270b43d54bbd9a62ec2ca827058851db286a"
KERNEL_REVISION = "31626ef92ff11f9d3dee01926720572666fcc65a"
ROUTED_TCL = ROOT / "scripts/build/build_navigator_w0.tcl"
ROUTED_TCL_SHA256 = "b1c135f5d42504c14ebc609841fc48e89aa71c96521cc51b0f2a6f07b7fbf874"
EXPECTED_CONFIG_SEED_SHA256 = "452d1b0dcd7a7006973ac562b408534dbb8fc955671cfc715c5b51045ef17bd4"
PAGE_SIZE = 4096
MIN_POOL_BYTES = 167936
DT_MEMORY_LIMIT = 0x40000000


class ReviewError(ValueError):
    pass


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checked_repo_file(value: str, what: str) -> Path:
    path = Path(value).resolve(strict=True)
    try:
        path.relative_to(ROOT)
    except ValueError as exc:
        raise ReviewError(f"{what} must be inside this checkout: {path}") from exc
    if not path.is_file():
        raise ReviewError(f"{what} is not a regular file: {path}")
    return path


def _read_u32(blob: bytes, offset: int) -> int:
    if offset < 0 or offset + 4 > len(blob):
        raise ReviewError("truncated FDT")
    return struct.unpack_from(">I", blob, offset)[0]


class Node:
    def __init__(self, name: str, parent: "Node | None" = None) -> None:
        self.name = name
        self.parent = parent
        self.props: dict[str, bytes] = {}
        self.children: list[Node] = []

    @property
    def path(self) -> str:
        if self.parent is None:
            return "/"
        prefix = self.parent.path.rstrip("/")
        return f"{prefix}/{self.name}"


def parse_fdt(blob: bytes) -> tuple[Node, list[tuple[int, int]]]:
    if len(blob) < 40 or _read_u32(blob, 0) != 0xD00DFEED:
        raise ReviewError("input is not a flattened device tree")
    total = _read_u32(blob, 4)
    off_struct = _read_u32(blob, 8)
    off_strings = _read_u32(blob, 12)
    off_reserve = _read_u32(blob, 16)
    version = _read_u32(blob, 20)
    size_strings = _read_u32(blob, 32)
    size_struct = _read_u32(blob, 36)
    if version < 17 or total > len(blob) or total < 40:
        raise ReviewError("unsupported or malformed FDT header")
    if off_struct + size_struct > total or off_strings + size_strings > total or off_reserve >= total:
        raise ReviewError("FDT block lies outside declared totalsize")
    if off_reserve % 8 or off_struct % 4 or off_strings % 4:
        raise ReviewError("FDT block alignment is invalid")
    struct_range = (off_struct, off_struct + size_struct)
    strings_range = (off_strings, off_strings + size_strings)
    if struct_range[0] < strings_range[1] and strings_range[0] < struct_range[1]:
        raise ReviewError("FDT structure and strings blocks overlap")
    strings = blob[off_strings : off_strings + size_strings]
    pos = off_struct
    end = off_struct + size_struct
    stack: list[Node] = []
    root: Node | None = None
    terminated = False
    while pos < end:
        token = _read_u32(blob, pos)
        pos += 4
        if token == 1:  # FDT_BEGIN_NODE
            nul = blob.find(b"\0", pos, end)
            if nul < 0:
                raise ReviewError("unterminated FDT node name")
            name = blob[pos:nul].decode("ascii", errors="strict")
            pos = (nul + 4) & ~3
            parent = stack[-1] if stack else None
            node = Node(name, parent)
            if parent:
                parent.children.append(node)
            elif root is None:
                root = node
            else:
                raise ReviewError("multiple FDT roots")
            stack.append(node)
        elif token == 2:  # FDT_END_NODE
            if not stack:
                raise ReviewError("unbalanced FDT end-node")
            stack.pop()
        elif token == 3:  # FDT_PROP
            if not stack or pos + 8 > end:
                raise ReviewError("malformed FDT property")
            length = _read_u32(blob, pos)
            nameoff = _read_u32(blob, pos + 4)
            pos += 8
            if nameoff >= len(strings):
                raise ReviewError("FDT property name offset out of range")
            nameend = strings.find(b"\0", nameoff)
            if nameend < 0:
                raise ReviewError("unterminated FDT property name")
            name = strings[nameoff:nameend].decode("ascii", errors="strict")
            if pos + length > end or name in stack[-1].props:
                raise ReviewError("truncated or duplicate FDT property")
            stack[-1].props[name] = blob[pos : pos + length]
            pos = (pos + length + 3) & ~3
        elif token == 4:  # FDT_NOP
            continue
        elif token == 9:  # FDT_END
            if stack or root is None:
                raise ReviewError("malformed FDT termination")
            terminated = True
            break
        else:
            raise ReviewError(f"unsupported FDT token {token}")
    if root is None or not terminated:
        raise ReviewError("FDT has no complete root/termination token")

    reserves: list[tuple[int, int]] = []
    pos = off_reserve
    while True:
        if pos + 16 > total:
            raise ReviewError("unterminated FDT memreserve map")
        if (pos < struct_range[1] and struct_range[0] < pos + 16) or (pos < strings_range[1] and strings_range[0] < pos + 16):
            raise ReviewError("FDT memreserve map overlaps another block")
        address, size = struct.unpack_from(">QQ", blob, pos)
        pos += 16
        if address == 0 and size == 0:
            break
        if size == 0 or address + size > (1 << 64):
            raise ReviewError("invalid FDT memreserve extent")
        reserves.append((address, address + size))
    return root, reserves


def _cells(raw: bytes | None, default: int, name: str, *, empty_ok: bool = False) -> int:
    if raw is None:
        return default
    if len(raw) == 0 and empty_ok:
        return default
    if len(raw) != 4:
        raise ReviewError(f"{name} must be one 32-bit cell")
    value = _read_u32(raw, 0)
    if value not in (1, 2):
        raise ReviewError(f"{name} cell count {value} is unsupported")
    return value


def _string(raw: bytes | None) -> str:
    if raw is None or not raw.endswith(b"\0"):
        return ""
    return raw[:-1].decode("ascii", errors="strict")


def _u32s(raw: bytes, name: str) -> list[int]:
    if len(raw) % 4:
        raise ReviewError(f"{name} is not a whole number of cells")
    return list(struct.unpack(f">{len(raw) // 4}I", raw)) if raw else []


def _decode_reg(node: Node, addr_cells: int, size_cells: int) -> list[tuple[int, int]]:
    raw = node.props.get("reg")
    if raw is None:
        raise ReviewError(f"{node.path} lacks static reg; dynamic/implicit ranges unsupported")
    cells = _u32s(raw, f"{node.path}/reg")
    stride = addr_cells + size_cells
    if stride <= 0 or len(cells) == 0 or len(cells) % stride:
        raise ReviewError(f"{node.path}/reg has unsupported cell layout")
    extents = []
    for offset in range(0, len(cells), stride):
        address = 0
        size = 0
        for value in cells[offset : offset + addr_cells]:
            address = (address << 32) | value
        for value in cells[offset + addr_cells : offset + stride]:
            size = (size << 32) | value
        if size == 0 or address + size > (1 << 64):
            raise ReviewError(f"{node.path}/reg has invalid extent")
        extents.append((address, address + size))
    return extents


def _walk(node: Node):
    yield node
    for child in node.children:
        yield from _walk(child)


def inspect_dt(blob: bytes) -> dict[str, Any]:
    root, memreserve = parse_fdt(blob)
    root_addr = _cells(root.props.get("#address-cells"), 2, "/#address-cells")
    root_size = _cells(root.props.get("#size-cells"), 1, "/#size-cells")
    if root_addr != 1 or root_size != 1:
        raise ReviewError("target compatibility requires 32-bit root addresses and sizes")
    memory: list[tuple[int, int]] = []
    for node in root.children:
        if _string(node.props.get("device_type")) == "memory" or node.name.startswith("memory@"):
            memory.extend(_decode_reg(node, root_addr, root_size))
    if not memory:
        raise ReviewError("no root-level physical memory extent")
    memory.sort()
    if any(memory[i][1] > memory[i + 1][0] for i in range(len(memory) - 1)):
        raise ReviewError("overlapping or aliased root memory extents")

    exclusions: list[dict[str, Any]] = [
        {"kind": "fdt-memreserve", "start": start, "end": end}
        for start, end in memreserve
    ]
    bootloader_points: list[int] = []
    for node in _walk(root):
        if node.name == "u-boot" and "bootscr-address" in node.props:
            address_cells = _u32s(node.props["bootscr-address"], f"{node.path}/bootscr-address")
            if len(address_cells) not in (1, 2):
                raise ReviewError(f"unsupported {node.path}/bootscr-address width")
            address = 0
            for value in address_cells:
                address = (address << 32) | value
            bootloader_points.append(address)
    chosen = next((child for child in root.children if child.name == "chosen"), None)
    if chosen:
        bootargs = _string(chosen.props.get("bootargs"))
        if re.search(r"(?:^|\s)cma=[^\s]+", bootargs):
            raise ReviewError("bootargs cma= override is unsupported for the fixed pool policy")
        if re.search(r"(?:^|\s)(?:mem|memmap|crashkernel)=[^\s]+", bootargs):
            raise ReviewError("bootargs physical-memory/crashkernel override is unsupported")
        if "linux,initrd-start" in chosen.props or "linux,initrd-end" in chosen.props:
            start_raw = chosen.props.get("linux,initrd-start")
            end_raw = chosen.props.get("linux,initrd-end")
            if start_raw is None or end_raw is None:
                raise ReviewError("initrd start/end are incomplete")
            start_cells, end_cells = _u32s(start_raw, "initrd-start"), _u32s(end_raw, "initrd-end")
            if len(start_cells) != root_addr or len(end_cells) != root_addr:
                raise ReviewError("initrd address width differs from root address cells")
            start = end = 0
            for value in start_cells:
                start = (start << 32) | value
            for value in end_cells:
                end = (end << 32) | value
            if end <= start:
                raise ReviewError("invalid initrd extent")
            exclusions.append({"kind": "initrd", "start": start, "end": end})

    for node in _walk(root):
        if "linux,cma-default" in node.props or "linux,dma-default" in node.props:
            raise ReviewError(f"{node.path} selects an implicit default CMA pool")
        if "linux,usable-memory-range" in node.props:
            raise ReviewError(f"{node.path} overrides the usable physical memory range")
    reserved = next((child for child in root.children if child.name == "reserved-memory"), None)
    if reserved:
        addr_cells = _cells(reserved.props.get("#address-cells"), root_addr, "/reserved-memory/#address-cells")
        size_cells = _cells(reserved.props.get("#size-cells"), root_size, "/reserved-memory/#size-cells")
        if addr_cells != root_addr or size_cells != root_size:
            raise ReviewError("reserved-memory cell geometry differs from root")
        if "ranges" not in reserved.props or reserved.props["ranges"] != b"":
            raise ReviewError("translated/nonempty reserved-memory ranges are unsupported")
        for node in reserved.children:
            if "size" in node.props or "alignment" in node.props or "alloc-ranges" in node.props:
                raise ReviewError(f"dynamic reserved-memory child unsupported: {node.path}")
            for start, end in _decode_reg(node, addr_cells, size_cells):
                exclusions.append({"kind": "reserved-memory", "node": node.path, "start": start, "end": end})

    for node in _walk(root):
        if "dma-coherent" in node.props:
            raise ReviewError(f"coherent DMA declaration unsupported: {node.path}")
        if any(prop in node.props for prop in ("iommus", "iommu-map", "iommu-map-mask", "dma-ranges", "dma-parent")):
            raise ReviewError(f"IOMMU or bus-address translation binding unsupported: {node.path}")
        if "memory-region" in node.props:
            raise ReviewError(f"existing memory-region association unsupported: {node.path}")
    return {
        "root_address_cells": root_addr,
        "root_size_cells": root_size,
        "memory": [{"start": s, "end": e} for s, e in memory],
        "exclusions": sorted(exclusions, key=lambda x: (x["start"], x["end"], x["kind"])),
        "bootloader_address_points": sorted(set(bootloader_points)),
        "bootargs": _string(chosen.props.get("bootargs")) if chosen else "",
        "translation": "identity asserted only by supplied HP0 mapping evidence; not proven by this DT",
        "dma_path": "noncoherent direct/no-IOMMU asserted only by supplied evidence; no DT binding proves it",
    }


def _int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ReviewError(f"{label} must be a nonnegative integer")
    return value


def _assertion(obj: dict[str, Any], key: str) -> dict[str, Any]:
    if not isinstance(obj, dict) or not isinstance(obj.get("evidence"), dict):
        raise ReviewError(f"missing {key} evidence record")
    evidence = obj["evidence"]
    file = checked_repo_file(str(evidence.get("path", "")), f"{key} evidence")
    digest = str(evidence.get("sha256", "")).lower()
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or sha256(file.read_bytes()) != digest:
        raise ReviewError(f"{key} evidence file hash mismatch")
    if not isinstance(evidence.get("statement"), str) or not evidence["statement"].strip():
        raise ReviewError(f"{key} must include a human-readable evidence statement")
    return {"start": _int(obj.get("start"), f"{key}.start"), "end": _int(obj.get("end"), f"{key}.end"),
            "evidence_path": file.relative_to(ROOT).as_posix(), "evidence_sha256": digest,
            "statement": evidence["statement"].strip()}


def _evidence_reference(evidence: Any, key: str) -> dict[str, Any]:
    if not isinstance(evidence, dict):
        raise ReviewError(f"missing {key} evidence record")
    file = checked_repo_file(str(evidence.get("path", "")), f"{key} evidence")
    digest = str(evidence.get("sha256", "")).lower()
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or sha256(file.read_bytes()) != digest:
        raise ReviewError(f"{key} evidence file hash mismatch")
    statement = evidence.get("statement")
    if not isinstance(statement, str) or not statement.strip():
        raise ReviewError(f"{key} must include a human-readable evidence statement")
    return {"evidence_path": file.relative_to(ROOT).as_posix(), "evidence_sha256": digest,
            "statement": statement.strip()}


def review(dtb_path: Path, seed_path: Path, plan_path: Path, out_dir: Path) -> dict[str, Any]:
    out_dir = out_dir.resolve()
    try:
        out_dir.relative_to(ROOT)
    except ValueError as exc:
        raise ReviewError("output directory must be inside this checkout") from exc
    if out_dir.exists() and (any(out_dir.iterdir()) or (out_dir / "pool-review.json").exists() or (out_dir / "candidate.dtsi").exists()):
        raise ReviewError("output directory must be absent or empty")
    dtb = dtb_path.read_bytes()
    dtb_digest = sha256(dtb)
    if dtb_digest != EXPECTED_DTB_SHA256:
        raise ReviewError(f"effective maintenance DTB hash mismatch: {dtb_digest}")
    config_seed = seed_path.read_bytes()
    config_seed_hash = sha256(config_seed)
    if config_seed_hash != EXPECTED_CONFIG_SEED_SHA256:
        raise ReviewError(f"config seed hash mismatch: {config_seed_hash}")
    if not config_seed.startswith(b"# W0 maintenance review seed. Kconfig resolution required.\n"):
        raise ReviewError("config input is not the generated maintenance-only seed")
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    config_policy = importlib.import_module("scripts.build.prepare_w0_pool_config")
    try:
        config_policy.check_policy(config_policy.parse_config(config_seed.decode("utf-8")))
    except (UnicodeError, ValueError) as exc:
        raise ReviewError(f"config seed policy check failed: {exc}") from exc
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if not isinstance(plan, dict) or plan.get("schema_version") != 1:
        raise ReviewError("plan must be a JSON object with schema_version=1")
    hp0 = plan.get("hp0_ddr_allowlist")
    boots = plan.get("bootloader_exclusions")
    if not isinstance(hp0, list) or not hp0 or not isinstance(boots, list) or not boots:
        raise ReviewError("explicit HP0 DDR allowlist and bootloader exclusion evidence are required")
    allowlist = []
    for i, span in enumerate(hp0):
        if not isinstance(span, dict):
            raise ReviewError(f"HP0 DDR allowlist[{i}] must be an object")
        entry = _assertion({"start": span.get("start"), "end": span.get("end"), "evidence": span.get("evidence")}, f"HP0 DDR allowlist[{i}]")
        if entry["end"] <= entry["start"]:
            raise ReviewError("HP0 DDR allowlist spans must have positive size")
        allowlist.append(entry)
    boot_exclusions = []
    for i, span in enumerate(boots):
        if not isinstance(span, dict) or span.get("role") not in ("bootloader-image", "kernel-image"):
            raise ReviewError(f"bootloader_exclusions[{i}] role must be bootloader-image or kernel-image")
        entry = _assertion({"start": span.get("start"), "end": span.get("end"), "evidence": span.get("evidence")}, f"bootloader exclusion[{i}]")
        if entry["end"] <= entry["start"]:
            raise ReviewError("bootloader/kernel exclusion must have positive size")
        entry["role"] = span["role"]
        boot_exclusions.append(entry)
    if not any(span["role"] == "bootloader-image" for span in boot_exclusions) or not any(span["role"] == "kernel-image" for span in boot_exclusions):
        raise ReviewError("source-bound full bootloader-image and kernel-image exclusions are both required")
    pool = plan.get("pool")
    if not isinstance(pool, dict):
        raise ReviewError("exact candidate pool start/end are required")
    pool_start, pool_end = _int(pool.get("start"), "pool.start"), _int(pool.get("end"), "pool.end")
    if pool_end <= pool_start or pool_start % PAGE_SIZE or pool_end % PAGE_SIZE:
        raise ReviewError("pool must be nonempty and aligned to the 4 KiB ARM page size")
    if pool_end > DT_MEMORY_LIMIT or pool_end - pool_start < MIN_POOL_BYTES:
        raise ReviewError("pool exceeds the known HP0 memory limit or is below the FFN3 minimum arena size")
    placement = plan.get("pool_placement_evidence")
    placement_ref = _evidence_reference(placement, "pool placement")
    placement_ref.update({"start": pool_start, "end": pool_end})
    config_expected = plan.get("config_seed_sha256")
    if config_expected != config_seed_hash:
        raise ReviewError("config seed hash does not match the plan")

    dt = inspect_dt(dtb)
    matrix = next((node for node in _walk(parse_fdt(dtb)[0]) if node.name == "matrix@43c40000"), None)
    if matrix is None or _string(matrix.props.get("status")) != "disabled":
        raise ReviewError("pinned maintenance DT must contain the W0 matrix node disabled")
    for span in allowlist + boot_exclusions:
        if span["end"] <= span["start"]:
            raise ReviewError("evidence span must have positive size")
    contained = any(pool_start >= span["start"] and pool_end <= span["end"] for span in allowlist)
    if not contained:
        raise ReviewError("pool is not fully contained by a single declared HP0 DDR allowlist span")
    if not any(pool_start >= span["start"] and pool_end <= span["end"] for span in dt["memory"]):
        raise ReviewError("pool is outside all effective DT physical memory ranges")
    exclusions = list(dt["exclusions"])
    exclusions.extend({"kind": "bootloader-exclusion", "start": e["start"], "end": e["end"], "evidence_sha256": e["evidence_sha256"]} for e in boot_exclusions)
    for span in exclusions:
        if pool_start < span["end"] and span["start"] < pool_end:
            raise ReviewError(f"pool overlaps {span['kind']} exclusion [{span['start']:#x}, {span['end']:#x})")
    for point in dt["bootloader_address_points"]:
        if not any(span["role"] == "bootloader-image" and span["start"] <= point < span["end"] for span in boot_exclusions):
            raise ReviewError(f"bootscr-address {point:#x} is not covered by a source-bound bootloader image exclusion")

    routed_raw_hash = sha256(ROUTED_TCL.read_bytes())
    routed_hash = sha256(ROUTED_TCL.read_bytes().replace(b"\r\n", b"\n"))
    if routed_hash != ROUTED_TCL_SHA256:
        raise ReviewError(f"routed HP0 source hash changed: {routed_hash}")
    result: dict[str, Any] = {
        "schema_version": 1,
        "review_kind": "offline_structural_precheck",
        "source_identity": {
            "linux_revision": KERNEL_REVISION,
            "arm_of_archive_sha256": ARM_OF_ARCHIVE_SHA256,
            "kernel_review_archive_sha256": KERNEL_REVIEW_ARCHIVE_SHA256,
            "routed_mapping_source": ROUTED_TCL.relative_to(ROOT).as_posix(),
            "routed_mapping_sha256": routed_hash,
            "routed_mapping_raw_sha256": routed_raw_hash,
            "routed_mapping_hash_canonicalization": "CRLF normalized to LF before SHA-256",
        },
        "inputs": {
            "effective_dtb_sha256": dtb_digest,
            "config_seed_sha256": config_seed_hash,
            "plan_sha256": sha256(plan_path.read_bytes()),
        },
        "config_seed_scope": "digest-bound input only; no Kconfig resolution/build/runtime witness",
        "platform_geometry": {"arm32": True, "page_shift": 12, "page_size_bytes": PAGE_SIZE,
                               "pool_alignment_proven": "4 KiB only; allocator/CMA pageblock granularity unresolved"},
        "dt_facts": dt,
        "asserted_hp0_ddr_allowlist": allowlist,
        "asserted_bootloader_exclusions": boot_exclusions,
        "asserted_pool": {"start": pool_start, "end": pool_end, "bytes": pool_end - pool_start,
                          "placement_evidence": placement_ref},
        "physical_placement_status": "UNVERIFIED_ASSERTION_ONLY",
        "candidate_status": "INERT_DIAGNOSTIC_ONLY",
        "deployable": False,
        "activation_allowed": False,
        "reason": "the validator checks geometry and source identity, but cannot independently establish authorized DDR placement, HP0 translation/aperture, allocator binding, or replacement boot state",
    }
    canonical = json.dumps(result, sort_keys=True, indent=2) + "\n"
    # The generated fragment is diagnostic metadata only; it is not an allocator binding.
    snippet = (
        "/dts-v1/;\n\n/ {\n"
        "    chosen {\n"
        '        asr,ffn3-pool-review-state = "INERT_DIAGNOSTIC_ONLY";\n'
        f"        asr,ffn3-pool-review-base = /bits/ 64 <0x{pool_start:016x}>;\n"
        f"        asr,ffn3-pool-review-size = /bits/ 64 <0x{pool_end - pool_start:016x}>;\n"
        '        asr,ffn3-pool-review-deployable = <0>;\n'
        "    };\n};\n"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        with (out_dir / "pool-review.json").open("x", encoding="utf-8", newline="\n") as output:
            output.write(canonical)
        with (out_dir / "candidate.dtsi").open("x", encoding="utf-8", newline="\n") as output:
            output.write(snippet)
    except FileExistsError as exc:
        raise ReviewError("output artifact already exists; refusing to overwrite") from exc
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dtb", required=True, help="hash-pinned effective maintenance DTB")
    parser.add_argument("--config-seed", required=True, help="actual private config seed generated by the companion helper")
    parser.add_argument("--plan", required=True, help="explicit evidence assertion JSON")
    parser.add_argument("--out", required=True, help="new output directory")
    args = parser.parse_args(argv)
    try:
        dtb = checked_repo_file(args.dtb, "DTB")
        seed = checked_repo_file(args.config_seed, "config seed")
        plan = checked_repo_file(args.plan, "plan")
        out = Path(args.out).resolve()
        try:
            out.relative_to(ROOT)
        except ValueError as exc:
            raise ReviewError("output directory must be inside this checkout") from exc
        if out.exists() and any(out.iterdir()):
            raise ReviewError("output directory must be absent or empty")
        result = review(dtb, seed, plan, out)
        print(f"PASS structural precheck; physical placement remains {result['physical_placement_status']}; deployable=false")
        return 0
    except (OSError, json.JSONDecodeError, UnicodeError, ReviewError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
