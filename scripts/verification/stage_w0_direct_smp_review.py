#!/usr/bin/env python3
"""Stage exact W0 SMP review inputs and check static DDR/OCM intervals."""

import argparse
import json
from pathlib import Path
import struct
import subprocess

from stage_w0_ram_preflight import dts_lines
from validate_w0_pool_dt import parse_fdt, sha256
from w0_boot_worksheet import child, verified_bytes
from w0_direct_ram_bounds import INITRD_SIZE, bounds
from w0_ram_maintenance_policy import _inventory


PINNED = {
    "fit-review/kernel.payload": "8c32ac1a8d4fea42bcff0e81152853803222ee8bb3a04e9918d480b1eb3bec59",
    "fit-review/fdt.payload": "cf909cc3e8f153fd7750df76b3f6e9158ae28260d638b6fa28d87a903fa0511a",
    "fit-review/ramdisk.payload": "ab42831ba0f4c736b220cb507e00dcd1471deb6402be1eb67293e5bd9d2e6f7f",
    "evidence/config.resolved": "a2cdfe0daec6e61832838f328c70ea1e4ece276c0bf61347b98e50b98f804bd8",
    "evidence/System.map": "b63d1f2b1a32216d9c330d4ccef60c6cccc6ca5a8b89ca8750bf9d9ce9f0d68b",
    "evidence/vmlinux": "cb728f7ed5889b3abdd99822c5085e7562219f556d0b195f9fe4529885f02779",
}
FSBL_SHA256 = "a507af4e2ee974594cac4dfa940ce522c18c2180867d4eadfe02cfc3dced1e1f"
BOOTARGS = b"console=ttyPS0,115200 earlycon rdinit=/init ip=off\0"
RAM = (0x08000000, 0x10000000)
ZIMAGE = 0x0A100000
FDT = 0x0B000000
INITRD = 0x0B010000
RESET_VECTOR = (0, 12)
FSBL_LOAD = ((0, 0x105AC), (0x14000, 0x1C4E0), (0xFFFF0000, 0xFFFFD400))
BOOTROM_RESERVED = (0xFFFFFE00, 0xFFFFFFF4)
LINK_PAGE_OFFSET = 0xC0000000


def cells(*values):
    return struct.pack(f">{len(values)}I", *values)


def smp_tree(base, initrd_size=INITRD_SIZE):
    root, reserved = parse_fdt(base)
    if reserved or root.props.get("#address-cells") != cells(1) or root.props.get("#size-cells") != cells(1):
        raise ValueError("unexpected base DT memory encoding or reservations")
    memory = child(root, "memory@0")
    if memory.props.get("reg") != cells(0, 0x40000000):
        raise ValueError("unexpected input RAM bank")
    cpus = child(root, "cpus")
    if sorted(cpu.name for cpu in cpus.children) != ["cpu@0", "cpu@1"]:
        raise ValueError("expected exactly two CPU nodes")
    for index in (0, 1):
        props = child(cpus, f"cpu@{index}").props
        if (props.get("device_type") != b"cpu\0" or props.get("compatible") != b"arm,cortex-a9\0"
                or props.get("reg") != cells(index) or props.get("status") not in (None, b"okay\0", b"ok\0")):
            raise ValueError(f"unavailable or unexpected Cortex-A9 CPU{index}")
    chosen = child(root, "chosen").props
    if chosen.get("bootargs") != BOOTARGS or any(key.startswith("linux,initrd-") for key in chosen):
        raise ValueError("unexpected bootargs or inherited initrd")
    memory.name = f"memory@{RAM[0]:x}"
    memory.props["reg"] = cells(RAM[0], RAM[1] - RAM[0])
    chosen["linux,initrd-start"] = cells(INITRD)
    if not 0 < initrd_size <= 0x10000:
        raise ValueError("SMP review initrd size is outside its bounded staging slot")
    chosen["linux,initrd-end"] = cells(INITRD + initrd_size)
    return root


def secondary_entry(config, symbols):
    settings = set(config.decode("ascii").splitlines())
    required = {'CONFIG_SMP=y', 'CONFIG_ARCH_ZYNQ=y', 'CONFIG_NR_CPUS=4', 'CONFIG_HAVE_ARM_SCU=y',
                'CONFIG_ARM_PATCH_PHYS_VIRT=y', 'CONFIG_VMSPLIT_3G=y', 'CONFIG_CMDLINE=""'}
    if not required <= settings or settings & {"CONFIG_CMDLINE_FORCE=y", "CONFIG_CMDLINE_EXTEND=y"}:
        raise ValueError("unexpected resolved ARM SMP/cmdline configuration")
    linked = {}
    for row in symbols.decode("ascii").splitlines():
        address, _, name = row.split(maxsplit=2)
        if name in {"secondary_startup", "zynq_secondary_trampoline", "zynq_secondary_trampoline_jump",
                    "zynq_secondary_trampoline_end", "zynq_boot_secondary"}:
            linked[name] = int(address, 16)
    if linked != {"secondary_startup": 0xC0101280, "zynq_secondary_trampoline": 0xC0115EE8,
                  "zynq_secondary_trampoline_jump": 0xC0115EF0, "zynq_secondary_trampoline_end": 0xC0115EF4,
                  "zynq_boot_secondary": 0xC01160B0}:
        raise ValueError("unexpected linked Zynq SMP entry or trampoline")
    return RAM[0] + linked["secondary_startup"] - LINK_PAGE_OFFSET


def verify_layout(base, actual, cpu1_entry, occupied=(), *, initrd_size=INITRD_SIZE):
    tree, reserved = parse_fdt(actual)
    if reserved or _inventory(tree) != _inventory(smp_tree(base, initrd_size)):
        raise ValueError("unexpected effective SMP DT property, device or reservation")
    layout = bounds(ZIMAGE, FDT, len(actual), INITRD, (*FSBL_LOAD, BOOTROM_RESERVED, *occupied),
                    initrd_size=initrd_size)
    payloads = {name: extent for name, extent in layout["intervals"].items()
                if not name.startswith("occupied_")}
    if layout["computed_output"] != RAM[0] + 0x8000 or any(
        not RAM[0] <= start < end <= RAM[1] for start, end in payloads.values()
    ):
        raise ValueError("direct placement outside the proposed memory bank")
    if any(max(start, RAM[0]) < min(end, RAM[1]) for start, end in occupied):
        raise ValueError("external occupied range intersects Linux-allocatable DDR")
    if any(max(start, RESET_VECTOR[0]) < min(end, RESET_VECTOR[1]) for start, end in occupied):
        raise ValueError("external occupied range intersects Linux's low OCM reset vector")
    start, end = payloads["kernel_output_and_bss"]
    if not start <= cpu1_entry < end or cpu1_entry & 3:
        raise ValueError("invalid physical secondary entry")
    return {
        "ddr": list(RAM),
        "intervals": payloads,
        "linux_smp_low_ocm_write": RESET_VECTOR,
        "fsbl_pt_load": FSBL_LOAD,
        "intentional_retired_fsbl_vector_overlap": RESET_VECTOR,
        "bootrom_reserved_through_mailbox_word": BOOTROM_RESERVED,
        "cpu1_target_physical": cpu1_entry,
    }


def stage(source, fsbl, out, dtc):
    config = verified_bytes(source / "evidence/config.resolved", PINNED["evidence/config.resolved"])
    symbols = verified_bytes(source / "evidence/System.map", PINNED["evidence/System.map"])
    verified_bytes(source / "evidence/vmlinux", PINNED["evidence/vmlinux"])
    verified_bytes(fsbl, FSBL_SHA256)
    files = {name: verified_bytes(source / f"fit-review/{name}.payload", PINNED[f"fit-review/{name}.payload"])
             for name in ("kernel", "fdt", "ramdisk")}
    entry = secondary_entry(config, symbols)
    dts = "/dts-v1/;\n" + "\n".join(dts_lines(smp_tree(files["fdt"]), apply_policy=False)) + "\n"
    out.mkdir()
    (out / "direct-smp.dts").write_bytes(dts.encode("ascii"))
    with (out / "dtc.log").open("wb") as log:
        subprocess.run([dtc, "-I", "dts", "-O", "dtb", "-o", "direct-smp.dtb", "direct-smp.dts"],
                       cwd=out, stdout=log, stderr=subprocess.STDOUT, check=True)
    dtb = (out / "direct-smp.dtb").read_bytes()
    layout = verify_layout(files["fdt"], dtb, entry)
    (out / "zImage").write_bytes(files["kernel"])
    (out / "initrd.cpio.gz").write_bytes(files["ramdisk"])
    manifest = {
        "status": "SMP_REVIEW_ONLY_DO_NOT_LOAD",
        "source_sha256": {**PINNED, "clock-only-fsbl.elf": FSBL_SHA256},
        "payload_sha256": {"zImage": sha256(files["kernel"]), "initrd.cpio.gz": sha256(files["ramdisk"]),
                           "direct-smp.dtb": sha256(dtb)},
        "bootargs": BOOTARGS[:-1].decode("ascii"),
        "layout": layout,
        "launch_blockers": ["live SCU/OCM low reset fetch and continuous cold JTAG custody",
                            "CPU0 ARM boot handoff without an external CPU1 hold",
                            "full advertised DDR exclusivity and watchdog/DMA quiescence",
                            "observation of sustained online CPUs and Linux CCF FCLK0"],
    }
    (out / "manifest.json").write_bytes((json.dumps(manifest, indent=2) + "\n").encode("ascii"))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "fsbl", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--dtc", default="dtc")
    args = parser.parse_args()
    try:
        result = stage(args.source, args.fsbl, args.output, args.dtc)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, f"BLOCKED: {error}\n")


if __name__ == "__main__":
    main()
