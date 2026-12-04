#!/usr/bin/env python3
"""Build the offline-only W0 direct UP payload and arithmetic manifest."""

import argparse
import json
from pathlib import Path
import struct
import subprocess

from stage_w0_ram_preflight import dts_lines
from validate_w0_pool_dt import parse_fdt, sha256
from w0_boot_worksheet import child, verified_bytes
from w0_direct_ram_bounds import bounds, INITRD_SIZE
from w0_ram_maintenance_policy import _inventory


SOURCE_SHA = {
    "kernel.payload": "8c32ac1a8d4fea42bcff0e81152853803222ee8bb3a04e9918d480b1eb3bec59",
    "fdt.payload": "cf909cc3e8f153fd7750df76b3f6e9158ae28260d638b6fa28d87a903fa0511a",
    "ramdisk.payload": "ab42831ba0f4c736b220cb507e00dcd1471deb6402be1eb67293e5bd9d2e6f7f",
}
RAM = (0x08000000, 0x10000000)
ZIMAGE = 0x0A100000
FDT = 0x0B000000
INITRD = 0x0B010000


def direct_tree(base):
    root, reserved = parse_fdt(base)
    if reserved or root.props.get("#address-cells") != struct.pack(">I", 1) or root.props.get("#size-cells") != struct.pack(">I", 1):
        raise ValueError("unexpected input DT memory representation")
    memory = child(root, "memory@0")
    if memory.props.get("reg") != struct.pack(">2I", 0, 0x40000000):
        raise ValueError("unexpected input memory bank")
    memory.name = "memory@8000000"
    memory.props["reg"] = struct.pack(">2I", RAM[0], RAM[1] - RAM[0])
    chosen = child(root, "chosen").props
    chosen["bootargs"] = chosen["bootargs"].rstrip(b"\0") + b" nosmp nr_cpus=1\0"
    chosen["linux,initrd-start"] = struct.pack(">I", INITRD)
    chosen["linux,initrd-end"] = struct.pack(">I", INITRD + INITRD_SIZE)
    child(child(root, "cpus"), "cpu@1").props["status"] = b"disabled\0"
    return root


def verify_direct_tree(base, actual):
    candidate, reserved = parse_fdt(actual)
    if reserved or _inventory(candidate) != _inventory(direct_tree(base)):
        raise ValueError("direct DT contains an unexpected property, device or reservation")
    result = bounds(ZIMAGE, FDT, len(actual), INITRD)
    if result["computed_output"] != RAM[0] + 0x8000 or any(
        not RAM[0] <= start < end <= RAM[1] for start, end in result["intervals"].values()
    ):
        raise ValueError("direct layout falls outside its declared single memory bank")
    return result


def stage(source, out, dtc):
    files = {name: verified_bytes(source / name, digest) for name, digest in SOURCE_SHA.items()}
    base = files["fdt.payload"]
    dts = "/dts-v1/;\n" + "\n".join(dts_lines(direct_tree(base), apply_policy=False)) + "\n"
    out.mkdir()
    (out / "direct-up.dts").write_bytes(dts.encode("ascii"))
    with (out / "dtc.log").open("wb") as log:
        subprocess.run([dtc, "-I", "dts", "-O", "dtb", "-o", "direct-up.dtb", "direct-up.dts"],
                       cwd=out, stdout=log, stderr=subprocess.STDOUT, check=True)
    result = verify_direct_tree(base, (out / "direct-up.dtb").read_bytes())
    (out / "zImage").write_bytes(files["kernel.payload"])
    (out / "initrd.cpio.gz").write_bytes(files["ramdisk.payload"])
    manifest = {
        "status": "OFFLINE_LAYOUT_ONLY_NOT_AUTHORIZED_FOR_LOAD",
        "arch_review_registers": {"r0": 0, "r1": 0xFFFFFFFF, "r2": FDT},
        "planned_ram": RAM,
        "layout": result,
        "payload_sha256": {name: sha256((out / name).read_bytes())
                           for name in ("zImage", "initrd.cpio.gz", "direct-up.dtb")},
        "unresolved": ["durable CPU1 containment", "CPU0 entry transition", "runtime DDR ownership",
                       "PS watchdog and DMA quiescence", "boot witness"],
    }
    (out / "manifest.json").write_bytes((json.dumps(manifest, indent=2) + "\n").encode("ascii"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--dtc", default="dtc")
    args = parser.parse_args()
    try:
        stage(args.source, args.output, args.dtc)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, f"BLOCKED: {error}\n")


if __name__ == "__main__":
    main()
