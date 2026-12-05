#!/usr/bin/env python3
"""Offline review of the fixed owner userspace and relink geometry."""

import argparse
import json
import re
from pathlib import Path
import struct
import subprocess
import zlib

from elf_load_evidence import parse_elf
import stage_w0_one_job as stage
from w0_direct_ram_bounds import bounds


review = stage.review
ROOT = review.ROOT
BUNDLE = ROOT / "build/w0-one-job-r44-review"
BUNDLE_SHA = "759ecd997ea6f5b25bb87090f44d84a3a0f19e4f77e79f7a724e230204f7e89f"
CONFIG_SHA = "a2cdfe0daec6e61832838f328c70ea1e4ece276c0bf61347b98e50b98f804bd8"
REFERENCE = review.KERNEL / "evidence"
REGION = review.POOL
PAYLOADS = {"zImage": review.ZIMAGE, "reference-one-job.dtb": review.FDT, "initrd.cpio.gz": review.INITRD}
BUILD_FILES = ("manifest.txt", "ram-review-artifacts.txt", "config.resolved", "embedded.config",
               "vmlinux", "System.map", "Image", "zImage", "zImage-wrapper.elf",
               "zImage-wrapper.symbols", "zImage-wrapper.disassembly", "owner-init.dis",
               "reference-one-job.dtb", "pinned-kernel-dma-coherent.c", "pinned-kernel-dma-mapping.c",
               "pinned-drivers-of-of_reserved_mem.c", "pinned-include-linux-dma-direct.h")


def userspace(tar):
    inputs = json.loads(review.verified_bytes(BUNDLE / "manifest.json", BUNDLE_SHA))["files"]
    files = {name: review.verified_bytes(BUNDLE / name, entry["sha256"]) for name, entry in inputs.items()
             if name not in stage.PAYLOADS}
    for name in files:
        if len(files[name]) != inputs[name]["bytes"]:
            raise ValueError(f"{name} size differs")
    archive = BUNDLE / "initrd.cpio.gz"
    contents = subprocess.check_output([tar, "-tf", str(archive)]).decode("ascii").splitlines()
    if [name.rstrip("/") for name in contents] != ["dev", "proc", "sys", "dev/console", "init", *stage.PAYLOADS]:
        raise ValueError("unexpected initramfs entries")
    for name in ("init", *stage.PAYLOADS):
        source = "init.arm" if name == "init" else name
        extracted = subprocess.check_output([tar, "-xOf", str(archive), name])
        entry = inputs[source]
        if len(extracted) != entry["bytes"] or review.sha256(extracted) != entry["sha256"]:
            raise ValueError(f"archive bytes differ for {name}")
        files[source] = extracted
    stage.verify_oracle(*(files[name] for name in ("p2.a.bin", "p2.b.bin", "p2.c.i32le")))
    base = review.verified_bytes(stage.BASE_FDT, review.INPUTS[stage.BASE_FDT])
    tree, memreserve = review.parse_fdt(files["reference-one-job.dtb"])
    if memreserve or review._inventory(tree) != review._inventory(review.review_tree(base, len(files[archive.name]))):
        raise ValueError("exact FDT differs from reviewed W0, SPI31, SMP and reserved DDR policy")
    hwh = review.BOARD / "identity/run26-navigator_ps.hwh"
    review.route_ranges(review.verified_bytes(hwh, review.INPUTS[hwh]))
    base, end = REGION
    if not all(lo <= base < end <= hi for lo, hi in (review.DDR, review.HP0, review.RAM)):
        raise ValueError("reserved interval outside DDR, routed HP0 or DT bank")
    sizes = tuple(len(files[name]) for name in ("p2.a.bin", "p2.b.bin", "p2.c.i32le"))
    rounded = 4096 << ((sum(sizes) - 1) // 4096).bit_length()
    if base % rounded or end - base != rounded or any(n % 4096 for n in sizes):
        raise ValueError("exclusive pool does not match the page-order allocation")
    return files


def symbols(data, *names):
    result = {}
    for name in names:
        found = [int(parts[0], 16) for row in data.splitlines()
                 if len(parts := row.split()) == 3 and parts[-1] == name.encode("ascii")]
        if len(found) != 1:
            raise ValueError(f"expected exactly one symbol {name}")
        result[name] = found[0]
    return result


def geometry(zimage, image, wrapper, linker, fdt_bytes, initrd_size, reference_zimage):
    w = symbols(wrapper, "wont_overwrite", "LC0", "_edata", "_end", "input_data", "input_data_end")
    k = symbols(linker, "_text", "_edata", "_end", "secondary_startup")
    if k["_text"] != 0xc0008000 or not k["_text"] <= k["secondary_startup"] < k["_edata"] <= k["_end"]:
        raise ValueError("linked kernel base or secondary entry differs")
    if not 0 < len(image) == k["_edata"] - k["_text"]:
        raise ValueError("linked Image length differs from its initialized extent")
    if (w["wont_overwrite"], w["LC0"], w["input_data"]) != (0x1b4, 0x29c, 0x66d6):
        raise ValueError("compressed wrapper control geometry differs")
    # Compare the fixed entry code. Only the image length field may change.
    if zimage[:0x2c] != reference_zimage[:0x2c] or zimage[0x30:0x29c] != reference_zimage[0x30:0x29c]:
        raise ValueError("compressed wrapper entry code differs")
    if (not 0 < w["input_data"] < w["input_data_end"] <= len(zimage) == w["_edata"]
            or not w["_edata"] <= w["_end"] == w["_edata"] + 0x18
            or struct.unpack_from("<III", zimage, 0x24) != (0x016f2818, 0, len(zimage))):
        raise ValueError("compressed wrapper header, section size or BSS exceeds reviewed limit")
    data = zimage[w["input_data"]:w["input_data_end"]]
    unzip = zlib.decompressobj(wbits=31)
    extracted = unzip.decompress(data, len(image) + 1)
    if not unzip.eof or extracted != image or unzip.unused_data not in (b"", struct.pack("<I", len(image))):
        raise ValueError("zImage compressed data does not reproduce the linked Image")
    envelope = bounds(review.ZIMAGE, review.FDT, fdt_bytes, review.INITRD,
                      (*review.FSBL_LOAD, REGION), initrd_size=initrd_size,
                      image_size=len(image), kernel_extent=k["_end"] - k["_text"],
                      zimage_size=len(zimage), wrapper_guard=w["_end"] + 0x1000 + 0x10000 + 0x4000)["intervals"]
    if any(not (review.RAM[0] <= start < end <= review.RAM[1])
           for name, (start, end) in envelope.items() if not name.startswith("occupied_")):
        raise ValueError("payload interval outside the SMP bank")
    return envelope


def elf_pair(data):
    specs = (("vmlinux", "System.map", ("_text", "_edata", "_end")),
             ("zImage-wrapper.elf", "zImage-wrapper.symbols",
              ("_text", "_edata", "_end", "input_data", "input_data_end", "wont_overwrite")))
    for name, mapping, names in specs:
        elf = parse_elf(data[name], name)
        expected = symbols(data[mapping], *names)
        actual = {sym["name"]: sym["linked_value"] for sym in elf["selected_symbols"]}
        load = elf["load_segments"]
        if (not load or elf["entry_linked"] != expected["_text"]
                or any(actual.get(key) != value for key, value in expected.items())):
            raise ValueError(f"{name} ELF and symbols differ")
        if name == "vmlinux":
            for segment in load:
                start, end = segment["elf_physical_field_half_open_linked_only"]
                if not expected["_text"] <= start < end <= expected["_end"]:
                    raise ValueError("linked kernel PT_LOAD physical field outside linked image")
        else:
            if len(load) != 1 or load[0]["linked_virtual_half_open"] != [0, expected["_end"] + 0x1000]:
                raise ValueError("wrapper segment does not contain the exact reserved stack")
            segment = load[0]
            offset, length = segment["file_offset"], segment["file_size"]
            if data[name][offset:offset + length] != data["zImage"]:
                raise ValueError("wrapper ELF load bytes differ from zImage")


def linked(directory, files, attestation):
    data = {name: (directory / name).read_bytes() for name in BUILD_FILES}
    metadata = dict(row.split("=", 1) for row in data["manifest.txt"].decode("ascii").splitlines())
    if (metadata.get("source_revision") != "31626ef92ff11f9d3dee01926720572666fcc65a"
            or metadata.get("source_tree") != "607884f247b13d53e06d949b32a32afccd4a4c49"
            or metadata.get("gcc") != "13.4.0" or metadata.get("gcc_target") != "arm-amd-linux-gnueabi"
            or not re.fullmatch(r"[a-f0-9]{64}", attestation or "")
            or metadata.get("owner_attestation_sha256") != attestation
            or metadata.get("kernelrelease") != "6.12.40-xilinx-g31626ef92ff1"
            or data["config.resolved"] != data["embedded.config"]
            or review.sha256(data["config.resolved"]) != CONFIG_SHA
            or metadata.get("vmlinux_sha256") != review.sha256(data["vmlinux"])
            or metadata.get("System.map_sha256") != review.sha256(data["System.map"])
            or data["reference-one-job.dtb"] != files["reference-one-job.dtb"]):
        raise ValueError("private relink provenance, independent header or resolved config differs")
    elf_pair(data)
    symbols(data["System.map"], "w0_boot_init", "misc_register", "asr_matrix_w0_linux_owner_submit")
    reference = review.verified_bytes(REFERENCE / "zImage", review.PINNED["fit-review/kernel.payload"])
    envelope = geometry(data["zImage"], data["Image"], data["zImage-wrapper.symbols"], data["System.map"],
                        len(files["reference-one-job.dtb"]), len(files["initrd.cpio.gz"]), reference)
    files = {**files, "zImage": data["zImage"]}
    return {"build": {name: review.sha256(value) for name, value in data.items()},
            "attestation_sha256": attestation, "intervals": envelope,
            "payloads": {name: [f"{addr:08x}", len(files[name]), review.sha256(files[name])]
                         for name, addr in PAYLOADS.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tar", default="tar.exe")
    parser.add_argument("--link", type=Path)
    parser.add_argument("--attestation-sha256")
    args = parser.parse_args()
    try:
        files = userspace(args.tar)
        if args.link:
            result = linked(args.link, files, args.attestation_sha256)
        else:
            elf_pair({n: (REFERENCE / n).read_bytes() for n in
                      ("vmlinux", "System.map", "zImage-wrapper.elf", "zImage-wrapper.symbols", "zImage")})
            envelope = geometry(*[(REFERENCE / n).read_bytes() for n in
                                  ("zImage", "Image", "zImage-wrapper.symbols", "System.map")],
                                len(files["reference-one-job.dtb"]), len(files["initrd.cpio.gz"]),
                                (REFERENCE / "zImage").read_bytes())
            result = {"status": "REFERENCE_ONLY_NO_OWNER_LINK", "intervals": envelope,
                      "pool": REGION, "expected_handles": [0xffc0000, 0xffc5000, 0xffe3000],
                      "golden_words": 6144, "live_virq": None}
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, subprocess.SubprocessError, zlib.error, struct.error) as error:
        parser.exit(2, f"BLOCKED: {error}\n")


if __name__ == "__main__":
    main()
