#!/usr/bin/env python3
"""Reproduce the file-derived facts for the recorded W0 RAM boot."""

import argparse
import hashlib
import io
import json
import re
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path


FILES = {
    "fit": ("W0-CLOCK100-NO-MEDIA-AUDIT.ub", "0840239c81aa13f5cf8a86e43fccd54a498347127a6d51f62b143144c5a56808"),
    "uboot": ("navigator-uboot-final.bin", "41151571b127ba3e559d709cc520e104a31a9fe5662834646a2c12ac0fc5186c"),
    "fsbl": ("fsbl/executable.elf", "a507af4e2ee974594cac4dfa940ce522c18c2180867d4eadfe02cfc3dced1e1f"),
    "xsa": ("navigator-w0-100mhz.xsa", "dffd3a9d382a19a38050f6553e7fb47186f64d4fde031571d8d53556d15504a1"),
}
PAYLOADS = {
    "kernel": (0xdc, 0x518ef0, "fa3fe00edffa11d9d007430c1282bc5fae1c8e0fb905a8ff95610485d8257cd8"),
    "fdt": (0x5190b8, 0x37b0, "95509c013d5af06c7eb60ebec5a783a7eb55aea05c08127da1ac4acf3139dbf1"),
    "ramdisk": (0x51c938, 0xed3514, "fad2178aaf1ea7540d273c76bb0888ba765f1753fbcb19b7a8f2ac5075333bcd"),
}


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def verified(path, expected):
    blob = path.read_bytes()
    if digest(blob) != expected:
        raise ValueError(f"{path.name} SHA-256 mismatch")
    return blob


def decode_zimage(blob):
    magic, start, end = struct.unpack_from("<3I", blob, 0x24)
    if (magic, start, end) != (0x016F2818, 0, len(blob)):
        raise ValueError("unexpected historical ARM zImage header")
    streams = []
    for match in re.finditer(rb"\x1f\x8b\x08", blob):
        compressed = blob[match.start():]
        inflater = zlib.decompressobj(wbits=31)
        try:
            data = inflater.decompress(compressed, 32 << 20)
        except zlib.error:
            continue
        if inflater.eof and len(data) > 1 << 20:
            streams.append({
                "zimage_offset": hex(match.start()),
                "gzip_bytes": len(compressed) - len(inflater.unused_data),
                "inflated_bytes": len(data),
                "inflated_sha256": digest(data),
            })
    if len(streams) != 1:
        raise ValueError("expected one complete historical kernel gzip stream")
    return streams[0]


def decode_fsbl(blob):
    if blob[:7] != b"\x7fELF\x01\x01\x01" or struct.unpack_from("<H", blob, 18)[0] != 40:
        raise ValueError("unexpected historical FSBL ELF format")
    entry, phoff = struct.unpack_from("<2I", blob, 24)
    phsize, phnum = struct.unpack_from("<2H", blob, 42)
    extents = []
    for i in range(phnum):
        kind, _, _, phys, filesz, memsz, _, _ = struct.unpack_from("<8I", blob, phoff + i * phsize)
        if kind == 1:
            extents.append({"start": hex(phys), "end": hex(phys + memsz),
                            "file_bytes": filesz, "memory_bytes": memsz})
    return {"entry": hex(entry), "load_extents": extents}


def decode_handoff(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        hwh = archive.read("navigator_ps.hwh")
    modules = {module.attrib["INSTANCE"]: module for module in ET.fromstring(hwh).iter("MODULE")}
    names = ("PCW_DDR_RAM_BASEADDR", "PCW_DDR_RAM_HIGHADDR", "PCW_USE_HIGH_OCM")
    params = {p.attrib["NAME"]: p.attrib["VALUE"]
              for p in modules["ps7"].iter("PARAMETER") if p.get("NAME") in names}
    ranges = [
        {key: item.attrib[key] for key in ("MASTERBUSINTERFACE", "SLAVEBUSINTERFACE",
                                           "BASEVALUE", "HIGHVALUE", "ADDRESSBLOCK")}
        for item in modules["w0_mover"].iter("MEMRANGE")
        if item.get("ADDRESSBLOCK") == "HP0_DDR_LOWOCM"
    ]
    return {"hwh_sha256": digest(hwh), "ps_parameters": {name: params[name] for name in names},
            "w0_mover_routes": ranges}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ram_evidence", type=Path)
    parser.add_argument("clock_p0_evidence", type=Path)
    args = parser.parse_args()
    paths = {name: (args.ram_evidence if name in ("fit", "uboot") else args.clock_p0_evidence) / relative
             for name, (relative, _) in FILES.items()}
    blobs = {name: verified(path, FILES[name][1]) for name, path in paths.items()}
    fit = blobs["fit"]
    if struct.unpack_from(">2I", fit) != (0xd00dfeed, len(fit)):
        raise ValueError("unexpected historical FIT header")
    payloads = {name: fit[offset:offset + size] for name, (offset, size, _) in PAYLOADS.items()}
    for name, blob in payloads.items():
        if digest(blob) != PAYLOADS[name][2]:
            raise ValueError(f"{name} FIT subimage SHA-256 mismatch")
    uboot = blobs["uboot"]
    control_offset = 0x5c490
    magic, control_size = struct.unpack_from(">2I", uboot, control_offset)
    if magic != 0xd00dfeed or control_offset + control_size != len(uboot):
        raise ValueError("unexpected historical U-Boot control FDT extent")
    result = {
        "scope": "historical file-derived facts only; inflated size is not a physical extent",
        "sha256": {name: digest(blob) for name, blob in blobs.items()},
        "staging": {"fit": ["0x8000000", hex(0x08000000 + len(fit))],
                    "uboot": ["0x4000000", hex(0x04000000 + len(uboot))]},
        "uboot_control_fdt": {"start": hex(0x04000000 + control_offset),
                              "bytes": control_size, "sha256": digest(uboot[control_offset:])},
        "fit_payloads": {name: {"fit_offset": hex(offset), "bytes": size, "sha256": sha}
                         for name, (offset, size, sha) in PAYLOADS.items()},
        "kernel_zimage": decode_zimage(payloads["kernel"]),
        "fsbl": decode_fsbl(blobs["fsbl"]),
        "xsa": decode_handoff(blobs["xsa"]),
    }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
