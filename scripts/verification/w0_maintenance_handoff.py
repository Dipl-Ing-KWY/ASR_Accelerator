#!/usr/bin/env python3
"""Verify file provenance candidates for a prospective W0 RAM maintenance boot."""

import hashlib
import io
from pathlib import Path
import struct
import xml.etree.ElementTree as ET
import zipfile


FSBL_SHA256 = "a507af4e2ee974594cac4dfa940ce522c18c2180867d4eadfe02cfc3dced1e1f"
FSBL_PS_INIT_SHA256 = "de789ae3b9cdbb49b4f01c5ae413517699a8925f4a757837a6e6d8919d414c48"
FSBL_PS_INIT_OBJECT_SHA256 = "e8c0f92e2ac55bf009921f1b6ec031939a7bbb48d4ec9862b87f69164f4d67f0"
XSA_SHA256 = "dffd3a9d382a19a38050f6553e7fb47186f64d4fde031571d8d53556d15504a1"
XSA_HWH_SHA256 = "8ca49ab7e31fd8568a188c9b5a3820530d21594fe2f3cab79a60868b2100a997"
XSA_PS_INIT_SHA256 = FSBL_PS_INIT_SHA256

class HandoffEvidenceError(ValueError):
    """The supplied pinned local artifact does not match expected evidence."""


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _require_hash(path, expected, what):
    data = path.read_bytes()
    actual = _sha(data)
    if actual != expected:
        raise HandoffEvidenceError(f"{what} SHA-256 mismatch: {actual}")
    return data


def _fsbl_loads(blob):
    if blob[:7] != b"\x7fELF\x01\x01\x01" or struct.unpack_from("<H", blob, 18)[0] != 40:
        raise HandoffEvidenceError("FSBL must be an ARM ELF32 little-endian image")
    entry, phoff = struct.unpack_from("<2I", blob, 24)
    phsize, phnum = struct.unpack_from("<2H", blob, 42)
    if phsize != 32 or phoff + phsize * phnum > len(blob):
        raise HandoffEvidenceError("FSBL ELF program table is malformed")
    loads = []
    for index in range(phnum):
        kind, offset, _vaddr, phys, filesz, memsz, _flags, _align = struct.unpack_from(
            "<8I", blob, phoff + index * phsize
        )
        if kind != 1:
            continue
        if offset + filesz > len(blob) or filesz > memsz:
            raise HandoffEvidenceError("FSBL ELF load segment is outside the file")
        loads.append({
            "start": phys,
            "end": phys + memsz,
            "file_bytes": filesz,
            "memory_bytes": memsz,
        })
    expected = [
        (0x00000000, 0x000105AC, 66988, 66988),
        (0x00014000, 0x0001C4E0, 16400, 34016),
        (0xFFFF0000, 0xFFFFD400, 0, 54272),
    ]
    actual = [(i["start"], i["end"], i["file_bytes"], i["memory_bytes"]) for i in loads]
    if entry != 0 or actual != expected:
        raise HandoffEvidenceError("preserved FSBL ELF entry/load extents differ from reviewed facts")
    return {"entry": entry, "load_extents_half_open": loads}


def _elf_symbol_sizes(blob):
    if len(blob) < 52 or blob[:7] != b"\x7fELF\x01\x01\x01":
        raise HandoffEvidenceError("expected ELF32 little-endian PS-init object or FSBL")
    header = struct.unpack_from("<16sHHIIIIIHHHHHH", blob)
    if header[2] != 40 or header[11] != 40 or header[12] > 65535:
        raise HandoffEvidenceError("unexpected ARM ELF section table")
    symbols = {}
    for index in range(header[12]):
        section = struct.unpack_from("<10I", blob, header[6] + 40 * index)
        if section[1] != 2 or not section[9]:
            continue
        strings_section = struct.unpack_from("<10I", blob, header[6] + 40 * section[6])
        strings = blob[strings_section[4]:strings_section[4] + strings_section[5]]
        for at in range(section[4], section[4] + section[5], section[9]):
            name_offset, _value, size, _info, _other, _shndx = struct.unpack_from(
                "<IIIBBH", blob, at
            )
            if name_offset < len(strings):
                end = strings.find(b"\0", name_offset)
                if end >= 0:
                    name = strings[name_offset:end].decode("ascii", "replace")
                    if name:
                        symbols.setdefault(name, size)
    return symbols


def _ps_init_link_facts(fsbl_path, fsbl):
    object_path = fsbl_path.with_name("ps7_init.o")
    if not object_path.is_file():
        return {
            "object_present": False,
            "object_sha256": None,
            "matching_symbol_sizes": {},
            "exact_source_to_elf_link_proven": False,
            "linker_map_present": fsbl_path.with_suffix(".map").is_file(),
        }
    obj = _require_hash(object_path, FSBL_PS_INIT_OBJECT_SHA256, "preserved PS-init object")
    obj_symbols = _elf_symbol_sizes(obj)
    fsbl_symbols = _elf_symbol_sizes(fsbl)
    expected_names = (
        "ps7_init", "ps7_config", "ps7_post_config",
        "ps7_debug_1_0", "ps7_clock_init_data_1_0",
        "ps7_ddr_init_data_1_0", "ps7_mio_init_data_1_0",
    )
    matching = {}
    for name in expected_names:
        if name not in obj_symbols or name not in fsbl_symbols:
            raise HandoffEvidenceError(f"PS-init function or table absent from ELF/object: {name}")
        if obj_symbols[name] != fsbl_symbols[name]:
            raise HandoffEvidenceError(f"PS-init ELF/object symbol size differs: {name}")
        matching[name] = obj_symbols[name]
    return {
        "object_present": True,
        "object_sha256": _sha(obj),
        "matching_symbol_sizes": matching,
        "debug_source_name_present_in_fsbl": b"ps7_init.c\0" in fsbl,
        "exact_source_to_elf_link_proven": False,
        "linker_map_present": fsbl_path.with_suffix(".map").is_file(),
    }


def _xsa_facts(blob):
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            names = set(archive.namelist())
            required = {"navigator_ps.hwh", "ps7_init.c"}
            if not required <= names:
                raise HandoffEvidenceError("routed XSA lacks HWH or ps7_init.c")
            hwh = archive.read("navigator_ps.hwh")
            ps_init = archive.read("ps7_init.c")
    except (zipfile.BadZipFile, OSError) as error:
        raise HandoffEvidenceError(f"routed XSA is not a readable ZIP archive: {error}") from error
    if _sha(hwh) != XSA_HWH_SHA256:
        raise HandoffEvidenceError("routed XSA HWH digest differs from reviewed route")
    if _sha(ps_init) != XSA_PS_INIT_SHA256:
        raise HandoffEvidenceError("XSA embedded PS initialization source digest mismatch")

    try:
        root = ET.fromstring(hwh)
        modules = {item.attrib["INSTANCE"]: item for item in root.iter("MODULE")}
        ps = modules["ps7"]
        mover = modules["w0_mover"]
        wanted = {"PCW_DDR_RAM_BASEADDR", "PCW_DDR_RAM_HIGHADDR", "PCW_USE_HIGH_OCM"}
        parameters = {item.attrib["NAME"]: item.attrib["VALUE"]
                      for item in ps.iter("PARAMETER") if item.get("NAME") in wanted}
        routes = [{
            key: item.attrib[key]
            for key in ("MASTERBUSINTERFACE", "SLAVEBUSINTERFACE", "BASEVALUE",
                        "HIGHVALUE", "ADDRESSBLOCK")
        } for item in mover.iter("MEMRANGE") if item.get("ADDRESSBLOCK") == "HP0_DDR_LOWOCM"]
    except (ET.ParseError, KeyError) as error:
        raise HandoffEvidenceError(f"routed XSA HWH parse failed: {error}") from error

    expected_params = {
        "PCW_DDR_RAM_BASEADDR": "0x00100000",
        "PCW_DDR_RAM_HIGHADDR": "0x3FFFFFFF",
        "PCW_USE_HIGH_OCM": "0",
    }
    expected_routes = [
        {"MASTERBUSINTERFACE": "M_AXI_MM2S", "SLAVEBUSINTERFACE": "S_AXI_HP0",
         "BASEVALUE": "0x00000000", "HIGHVALUE": "0x3FFFFFFF", "ADDRESSBLOCK": "HP0_DDR_LOWOCM"},
        {"MASTERBUSINTERFACE": "M_AXI_S2MM", "SLAVEBUSINTERFACE": "S_AXI_HP0",
         "BASEVALUE": "0x00000000", "HIGHVALUE": "0x3FFFFFFF", "ADDRESSBLOCK": "HP0_DDR_LOWOCM"},
    ]
    if parameters != expected_params or sorted(routes, key=lambda x: x["MASTERBUSINTERFACE"]) != expected_routes:
        raise HandoffEvidenceError("PS parameters or W0 HP0 ranges differ from reviewed routed XSA")
    return {
        "hwh_sha256": _sha(hwh),
        "embedded_ps7_init_c_sha256": _sha(ps_init),
        "ps_parameters": parameters,
        "w0_mover_routes": routes,
        "runtime_mapping_witnessed": False,
    }, ps_init


def review_handoff(fsbl_elf, routed_xsa, fsbl_ps_init_c):
    """Check exact preserved FSBL/XSA pair and PS-init identity, without selecting it."""
    fsbl_path, xsa_path, init_path = Path(fsbl_elf), Path(routed_xsa), Path(fsbl_ps_init_c)
    fsbl = _require_hash(fsbl_path, FSBL_SHA256, "preserved FSBL")
    xsa = _require_hash(xsa_path, XSA_SHA256, "routed XSA")
    init_source = _require_hash(init_path, FSBL_PS_INIT_SHA256, "FSBL PS initialization source")
    xsa_facts, embedded_init = _xsa_facts(xsa)
    if embedded_init != init_source:
        raise HandoffEvidenceError("FSBL PS initialization source does not match exact routed XSA")
    return {
        "reuse_proposals": {
            "fsbl": {"sha256": _sha(fsbl), "bytes": len(fsbl),
                     **_fsbl_loads(fsbl)},
            "routed_xsa": {"sha256": _sha(xsa), "bytes": len(xsa),
                           **xsa_facts},
            "ps_initialization_source": {
                "sha256": _sha(init_source),
                "matches_embedded_routed_xsa": True,
                "elf_link_review": _ps_init_link_facts(fsbl_path, fsbl),
            },
        },
        "selection": {"fsbl": None, "handoff_xsa": None, "ps_initialization": None},
        "selection_status": "REUSE_PROPOSAL_ONLY",
        "boot_qualified": False,
    }
