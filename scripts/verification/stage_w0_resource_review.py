#!/usr/bin/env python3
"""Stage an offline DT for the non-submitting W0 SMP resource observer."""

import argparse
import json
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

from stage_w0_direct_smp_review import FDT, FSBL_LOAD, INITRD, PINNED, RAM, ZIMAGE, cells
from stage_w0_ram_preflight import dts_lines
from validate_w0_pool_dt import Node, parse_fdt, sha256
from w0_boot_worksheet import child, verified_bytes
from w0_direct_ram_bounds import DDR, bounds
from w0_ram_maintenance_policy import _inventory


ROOT = Path(__file__).resolve().parents[2]
BOARD = ROOT / "build/w0-ram-board-preflight"
SMP = ROOT / "build/w0-smp-diag-review-03"
KERNEL = ROOT / "build/ffn3-builtin-ram-linux-02"
INPUTS = {
    BOARD / "identity/run26-navigator_ps.hwh": "a4561bcb410613bf541ebf95cb0f6693535b87a8a120b9d02e01150fc2d8a090",
    BOARD / "cold-pl.ap0-identity-idle.20261204-232606071.log": "f604638cea9de4b33459bab71796e8ee4e8642fe1c7cfae0dd088c6c3c47358a",
    BOARD / "w0-ap0-identity-idle.tcl": "14c3f336712e441763d704dc7abba9087fffa1ad2c879593c251fac3b2ae219b",
    SMP / "zImage": PINNED["fit-review/kernel.payload"],
    SMP / "direct-smp-diag.dtb": "1867774484b19fe1b21a9a1a99130108c92b756beb196ee56fe4bab6117e3e74",
    SMP / "initrd.cpio.gz": "bb2b5d42ae6fab7e04bbaeb9428b3a79b28d164ea52e98e15784ce991177f344",
    **{KERNEL / name: digest for name, digest in PINNED.items() if name.startswith("evidence/")},
}
POOL = (0x0FFC0000, 0x10000000)
POOL_NAME = "ffn3@ffc0000"
HP0 = (0, 0x40000000)


def route_ranges(hwh):
    root = ET.fromstring(hwh)
    ps_bounds = {p.get("NAME"): int(p.attrib["VALUE"], 16) for p in root.iter("PARAMETER")
                 if p.get("NAME") in {"PCW_DDR_RAM_BASEADDR", "PCW_DDR_RAM_HIGHADDR"}}
    if ps_bounds != {"PCW_DDR_RAM_BASEADDR": DDR[0], "PCW_DDR_RAM_HIGHADDR": DDR[1] - 1}:
        raise ValueError("PS DDR bounds differ from the architectural allowlist")
    ranges = [item.attrib for item in root.iter("MEMRANGE")]
    for master in ("M_AXI_MM2S", "M_AXI_S2MM"):
        matches = [r for r in ranges if r.get("ADDRESSBLOCK") == "HP0_DDR_LOWOCM"
                   and r.get("SLAVEBUSINTERFACE") == "S_AXI_HP0" and r.get("MASTERBUSINTERFACE") == master]
        if len(matches) != 1 or (int(matches[0]["BASEVALUE"], 16),
                                 int(matches[0]["HIGHVALUE"], 16) + 1) != HP0:
            raise ValueError(f"routed HP0 interval differs for {master}")
    matches = [r for r in ranges if r.get("INSTANCE") == "M6_AXI"
               and r.get("MASTERBUSINTERFACE") == "M_AXI_GP0" and r.get("ADDRESSBLOCK") == "Reg"]
    if len(matches) != 1 or (int(matches[0]["BASEVALUE"], 16),
                             int(matches[0]["HIGHVALUE"], 16) + 1) != (0x43C40000, 0x43C50000):
        raise ValueError("routed W0 aperture differs")


def review_tree(base, initrd_size=None):
    tree, memreserve = parse_fdt(base)
    nodes = _inventory(tree)
    mmio = child(tree, "matrix@43c40000")
    gic = nodes["/axi/interrupt-controller@f8f01000"]
    if (memreserve or "/reserved-memory" in nodes or mmio.props != {
            "compatible": b"asr,matrix-job-v1\0", "reg": cells(0x43C40000, 0x10000),
            "status": b"disabled\0", "interrupts": cells(0, 31, 4), "interrupt-parent": cells(4)}
            or gic.get("phandle") != cells(4) or gic.get("compatible") != b"arm,cortex-a9-gic\0"
            or len([p for p in nodes if p.startswith("/memory@")]) != 1
            or nodes["/memory@8000000"].get("reg") != cells(RAM[0], RAM[1] - RAM[0])):
        raise ValueError("baseline SMP DT resource identity differs")
    for path, props in nodes.items():
        if {"memory-region", "iommus", "iommu-map", "dma-ranges"} & props.keys():
            raise ValueError(f"unexpected backing or translation at {path}")
        if path != mmio.path and props.get("interrupt-parent") == cells(4):
            irq = props.get("interrupts", b"")
            if any(irq[i:i + 8] == cells(0, 31) for i in range(0, len(irq), 12)):
                raise ValueError(f"competing SPI31 reference at {path}")
    used = {props[key] for props in nodes.values() for key in ("phandle", "linux,phandle") if key in props}
    handle = cells(0x100)
    if handle in used:
        raise ValueError("pool phandle already used")
    mmio.props.update(status=b"okay\0", **{"memory-region": handle, "memory-region-names": b"ffn3\0"})
    reserved = Node("reserved-memory", tree)
    reserved.props = {"compatible": b"reserved-memory\0", "#address-cells": cells(1),
                      "#size-cells": cells(1), "ranges": b""}
    pool = Node(POOL_NAME, reserved)
    pool.props = {"compatible": b"shared-dma-pool\0", "no-map": b"", "phandle": handle,
                  "reg": cells(POOL[0], POOL[1] - POOL[0])}
    reserved.children.append(pool)
    tree.children.append(reserved)
    if initrd_size is not None:
        child(tree, "chosen").props["linux,initrd-end"] = cells(INITRD + initrd_size)
    return tree


def verify(base, actual, initrd_size, pool=POOL):
    tree, memreserve = parse_fdt(actual)
    if memreserve or _inventory(tree) != _inventory(review_tree(base, initrd_size)):
        raise ValueError("unexpected observation DT delta")
    if (pool[1] - pool[0] != 0x40000 or pool[0] % 0x40000 or
            any(not start <= pool[0] < pool[1] <= end for start, end in (DDR, RAM, HP0))):
        raise ValueError("pool outside aligned DDR and HP0 interval")
    if len(actual) > INITRD - FDT or not 0 < initrd_size <= 0x10000:
        raise ValueError("FDT or initrd exceeds its staging slot")
    layout = bounds(ZIMAGE, FDT, len(actual), INITRD, (*FSBL_LOAD, pool), initrd_size=initrd_size)
    spans = {key: pair for key, pair in layout["intervals"].items() if not key.startswith("occupied_")}
    if any(not RAM[0] <= start < end <= RAM[1] for start, end in spans.values()):
        raise ValueError("payload outside the SMP bank")
    return spans


def stage(out, dtc):
    data = {path: verified_bytes(path, digest) for path, digest in INPUTS.items()}
    config = set(data[KERNEL / "evidence/config.resolved"].splitlines())
    symbols = {row.split()[-1] for row in data[KERNEL / "evidence/System.map"].splitlines() if row}
    if not {b"CONFIG_SMP=y", b"CONFIG_MODVERSIONS=y", b"CONFIG_OF_RESERVED_MEM=y", b"CONFIG_OF_KOBJ=y",
            b"# CONFIG_OF_OVERLAY is not set", b"# CONFIG_DEBUG_FS is not set"} <= config or not {
                b"w0_boot_init", b"of_fdt_raw_init", b"rmem_dma_setup", b"memblock_mark_nomap",
                b"__ksymtab_of_clk_get_from_provider", b"__ksymtab_irq_of_parse_and_map",
                b"__ksymtab_of_reserved_mem_lookup"} <= symbols:
        raise ValueError("pinned kernel lacks resource observation prerequisites")
    route_ranges(data[BOARD / "identity/run26-navigator_ps.hwh"])
    base = data[SMP / "direct-smp-diag.dtb"]
    out.mkdir()
    source = out / "resource-review.dts"
    binary = out / "resource-review.dtb"
    source.write_bytes(("/dts-v1/;\n" + "\n".join(dts_lines(review_tree(base), apply_policy=False)) + "\n").encode("ascii"))
    with (out / "dtc.log").open("wb") as log:
        subprocess.run([dtc, "-I", "dts", "-O", "dtb", "-o", str(binary), str(source)],
                       stdout=log, stderr=subprocess.STDOUT, check=True)
    actual = binary.read_bytes()
    result = {"status": "REVIEW_ONLY_OBSERVER_NOT_BUILT_DO_NOT_LOAD",
              "inputs_sha256": {path.relative_to(ROOT).as_posix(): digest for path, digest in INPUTS.items()},
              "dtb_sha256": sha256(actual), "dtb_bytes": len(actual),
              "observation_reservation": POOL, "hp0_decode": HP0,
              "intervals_with_existing_inert_initrd": verify(base, actual, len(data[SMP / "initrd.cpio.gz"])),
              "effective_boot_fdt_sha256": None, "linux_virq": None,
              "admission_pool": None, "attestation": None}
    (out / "review.json").write_bytes((json.dumps(result, indent=2) + "\n").encode("ascii"))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--dtc", default="dtc")
    args = parser.parse_args()
    try:
        out = args.output.resolve()
        if not out.is_relative_to(ROOT / "build"):
            raise ValueError("output must be a fresh directory under this checkout's build")
        print(json.dumps(stage(out, args.dtc), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError, ET.ParseError) as error:
        parser.exit(2, f"BLOCKED: {error}\n")


if __name__ == "__main__":
    main()
