#!/usr/bin/env python3
"""Generate or check the intended private W0 pool configuration offline."""

import argparse
import gzip
import hashlib
import re
import shlex
import zlib
from pathlib import Path


PRODUCTION_CONFIG_SHA256 = "486ed2baa718eca6aa3ed18e50c7ec1fbe84956615f3b6592d55ad5429bd9486"
SEED_MARKER = "# W0 maintenance review seed. Kconfig resolution required."

REQUIRED = {
    "ARM": "y",
    "ARCH_ZYNQ": "y",
    "CPU_V7": "y",
    "MMU": "y",
    "PAGE_SHIFT": "12",
    "OF": "y",
    "OF_RESERVED_MEM": "y",
    "ARCH_HAS_DMA_ALLOC": "y",
    "ARCH_HAS_SYNC_DMA_FOR_CPU": "y",
    "ARCH_HAS_SYNC_DMA_FOR_DEVICE": "y",
    "CMA": "y",
    "DMA_CMA": "y",
    "CMA_SIZE_SEL_MBYTES": "y",
    "CMA_SIZE_MBYTES": "0",
}

DISABLED = (
    "64BIT", "ARM_LPAE", "ARCH_HAS_PHYS_TO_DMA", "ARM_DMA_USE_IOMMU",
    "IOMMU_SUPPORT", "SWIOTLB", "DMA_GLOBAL_POOL", "DMA_RESTRICTED_POOL",
    "XEN", "CMA_SIZE_SEL_PERCENTAGE", "CMA_SIZE_SEL_MIN", "CMA_SIZE_SEL_MAX",
    "OF_DYNAMIC", "OF_OVERLAY", "OF_CONFIGFS", "FPGA", "FPGA_MGR_ZYNQ_FPGA",
    "FPGA_MGR_ZYNQ_AFI_FPGA", "MODULES", "DEVMEM", "KEXEC", "KEXEC_FILE",
    "DEBUG_TEST_DRIVER_REMOVE", "DEBUG_SHIRQ", "CMDLINE_FORCE", "CMDLINE_EXTEND",
)

ASSIGNMENT = re.compile(r"CONFIG_([A-Za-z0-9_]+)=(.+)")
UNSET = re.compile(r"# CONFIG_([A-Za-z0-9_]+) is not set")


def parse_config(text):
    settings = {}
    for index, line in enumerate(text.splitlines()):
        if match := ASSIGNMENT.fullmatch(line):
            name, value = match.groups()
        elif match := UNSET.fullmatch(line):
            name, value = match[1], "n"
        elif line.startswith(("CONFIG_", "# CONFIG_")):
            raise ValueError(f"invalid Kconfig line {index + 1}")
        else:
            continue
        if name in settings:
            raise ValueError(f"duplicate CONFIG_{name}")
        settings[name] = (index, value)
    return settings


def check_policy(settings):
    for name, expected in REQUIRED.items():
        if settings.get(name, (None, None))[1] != expected:
            raise ValueError(f"expected CONFIG_{name}={expected}")
    for name in DISABLED:
        if settings.get(name, (None, "n"))[1] != "n":
            raise ValueError(f"CONFIG_{name} must be disabled")
    cmdline = settings.get("CMDLINE", (None, '""'))[1]
    parts = shlex.split(cmdline)
    if len(parts) != 1 or any(part.startswith("cma=") for part in shlex.split(parts[0])):
        raise ValueError("CONFIG_CMDLINE must not override CMA")


def seed_config(archive):
    raw = gzip.decompress(archive.read_bytes())
    if hashlib.sha256(raw).hexdigest() != PRODUCTION_CONFIG_SHA256:
        raise ValueError("archived production configuration digest mismatch")
    text = raw.decode("utf-8")
    settings = parse_config(text)
    lines = text.splitlines()
    changes = {name: "n" for name in DISABLED}
    changes["CMA_SIZE_MBYTES"] = "0"
    for name, value in changes.items():
        index, _ = settings.get(name, (None, None))
        line = f"# CONFIG_{name} is not set" if value == "n" else f"CONFIG_{name}={value}"
        if index is None:
            lines.append(line)
        else:
            lines[index] = line
    result = SEED_MARKER + "\n" + "\n".join(lines) + "\n"
    check_policy(parse_config(result))
    return result.encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    seed = commands.add_parser("seed", help="write a new non-resolved config seed")
    seed.add_argument("archive", type=Path)
    seed.add_argument("output", type=Path)
    check = commands.add_parser("check", help="test config values and print their digest")
    check.add_argument("config", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "seed":
            raw = seed_config(args.archive)
            with args.output.open("xb") as output:
                output.write(raw)
        else:
            raw = args.config.read_bytes()
            text = raw.decode("utf-8")
            if SEED_MARKER in text.splitlines():
                raise ValueError("a generated seed is not a resolved config")
            check_policy(parse_config(text))
    except (OSError, EOFError, ValueError, zlib.error) as error:
        parser.exit(1, f"{error}\n")
    print(hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
