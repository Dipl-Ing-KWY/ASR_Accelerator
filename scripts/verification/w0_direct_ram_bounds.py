#!/usr/bin/env python3
"""Check arithmetic only for the run-28 direct zImage no-self-copy branch."""

import argparse
import json
from itertools import combinations


DDR = (0x00100000, 0x40000000)
ZIMAGE_SIZE = 0x4D5CD0
WRAPPER_SP = 0x4D6CE8
WRAPPER_GUARD = WRAPPER_SP + 0x10000 + 0x4000
IMAGE_SIZE = 0xC35D60
KERNEL_EXTENT = IMAGE_SIZE + 0x269B0
INITRD_SIZE = 0x238


def interval(base, length):
    if not 0 <= base < (1 << 32) or length <= 0 or base + length > (1 << 32):
        raise ValueError("empty or wrapping ARM32 extent")
    return base, base + length


def bounds(zimage, fdt, fdt_bytes, initrd, occupied=(), *, initrd_size=INITRD_SIZE,
           image_size=IMAGE_SIZE, kernel_extent=KERNEL_EXTENT,
           zimage_size=ZIMAGE_SIZE, wrapper_guard=WRAPPER_GUARD):
    """Use the reviewed single memory bank [0,1 GiB); prove only arithmetic."""
    if zimage % 4096 or fdt % 8 or initrd % 4096:
        raise ValueError("unaligned zImage, FDT or initrd")
    if not 40 <= fdt_bytes <= (2 << 20):
        raise ValueError("invalid effective FDT length")

    # ARM PC at wrapper 0xa0 reads B+0xa8. The linked fdt_check_mem_start
    # keeps that masked base when it falls inside the exact single DT bank.
    pc, _ = interval(zimage + 0xA8, 1)
    bank_base = pc & 0xF8000000
    d = bank_base + 0x8000
    # Restrict to the branch where the inflated Image ends no later than
    # PC-relative wont_overwrite, and then separately prove full BSS disjoint.
    if d + image_size > zimage + 0x1B4:
        raise ValueError("outside the reviewed no-self-copy branch")
    table = (d - 0x4000) & ~0x3FFF
    ranges = {
        "kernel_tables": interval(table, 0x4000),
        "kernel_output_and_bss": interval(d, kernel_extent),
        "zimage_stack_workspace_guard": interval(zimage, wrapper_guard),
        "effective_fdt": interval(fdt, fdt_bytes),
        "initrd": interval(initrd, initrd_size),
    }
    for name, (start, end) in ranges.items():
        if not DDR[0] <= start < end <= DDR[1]:
            raise ValueError(f"{name} extends outside DDR-only decode")
    for i, (start, end) in enumerate(occupied):
        ranges[f"occupied_{i}"] = interval(start, end - start)
    for (name, a), (other, b) in combinations(ranges.items(), 2):
        if name.startswith("occupied_") and other.startswith("occupied_"):
            continue
        if max(a[0], b[0]) < min(a[1], b[1]):
            raise ValueError(f"overlap: {name} and {other}")
    return {"status": "ARITHMETIC_ONLY_PLACEMENT_UNQUALIFIED", "intervals": ranges,
            "zimage_file_bytes": zimage_size, "computed_output": d}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("zimage", "fdt", "fdt-bytes", "initrd"):
        parser.add_argument(f"--{name}", type=lambda value: int(value, 0), required=True)
    parser.add_argument("--occupied", action="append", default=[], nargs=2,
                        type=lambda value: int(value, 0), metavar=("START", "END"))
    args = parser.parse_args()
    try:
        result = bounds(args.zimage, args.fdt, args.fdt_bytes, args.initrd, args.occupied)
    except ValueError as error:
        parser.exit(2, f"BLOCKED: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
