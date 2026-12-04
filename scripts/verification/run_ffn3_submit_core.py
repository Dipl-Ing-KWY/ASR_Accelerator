"""Run the W0 FFN3 submit core with injected HOST operations."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
CORE = "ps/driver/asr_matrix_w0_submit_core.c"
TEST = "tests/dma/board/w0_fixed_smoke/submit_core_test.c"
FLAGS = ["-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror", "-Ips/driver"]


def run(*args, capture=False):
    result = subprocess.run(args, cwd=ROOT, timeout=60, check=True, text=True,
                            stdout=subprocess.PIPE if capture else None)
    return result.stdout.strip() if capture else None


def host_headers(out):
    if os.name != "nt":
        return []
    linux = out / "host-uapi/linux"
    linux.mkdir(parents=True)
    (linux / "types.h").write_text(
        "#pragma once\n#include <stddef.h>\n#include <stdint.h>\n"
        "typedef uint32_t __u32;\ntypedef uint64_t __u64;\n")
    (linux / "ioctl.h").write_text(
        "#pragma once\n#define _IOW(type,nr,arg) (0x40000000u | ((unsigned)sizeof(arg)<<16)"
        " | ((unsigned)(type)<<8) | (unsigned)(nr))\n")
    (linux / "errno.h").write_text("#pragma once\n#include <errno.h>\n")
    return ["-I" + str(linux.parent)]


def arm_compile(cc, out):
    target = run(cc, "-dumpmachine", capture=True)
    if target not in ("arm-amd-linux-gnueabi", "arm-linux-gnueabihf"):
        raise ValueError(f"unexpected ARM compiler target: {target}")
    readelf = cc.with_name(cc.name.replace("gcc", "readelf"))
    if readelf == cc or not readelf.is_file():
        raise ValueError("the ARM toolchain must have its matching readelf")
    obj = out / "w0-submit-core.arm.o"
    run(cc, *FLAGS, "-mcpu=cortex-a9", "-mfloat-abi=soft", "-ffreestanding",
        "-fno-builtin", "-fno-pic", "-fno-pie", "-c", CORE, "-o", obj)
    attrs = run(readelf, "-h", "-A", obj, capture=True)
    if (not all(x in attrs for x in ("ELF32", "Version5 EABI", "Tag_CPU_arch: v7"))
            or "Tag_ABI_VFP_args: VFP registers" in attrs):
        raise ValueError("unexpected core ELF ABI")
    (out / "arm-elf.txt").write_text(attrs + "\n", encoding="utf-8")
    print(f"PASS {target}: core compiled as Cortex-A9 ARMv7 EABI soft-float object")
    return {
        "compiler": run(cc, "--version", capture=True).splitlines()[0],
        "sha256": hashlib.sha256(obj.read_bytes()).hexdigest(),
        "scope": "freestanding C with installed Linux UAPI headers, no configured kernel build",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("cc", "out", "arm-cc"):
        parser.add_argument("--" + arg, type=lambda s: Path(s).resolve(), required=arg != "arm-cc")
    args = parser.parse_args()
    out = args.out
    if ROOT / "build" not in out.parents or out.exists():
        parser.error("--out must be a fresh directory beneath checkout build/")
    out.mkdir(parents=True)
    host = out / ("w0-submit-core.exe" if os.name == "nt" else "w0-submit-core")
    run(args.cc, *FLAGS, *host_headers(out), CORE, TEST, "-o", host)
    log = run(host, capture=True)
    (out / "host.log").write_text(log + "\n", encoding="utf-8")
    print(log, flush=True)
    evidence = {
        "scope": "same C core with injected HOST backend, no Linux device or hardware",
        "host_compiler": run(args.cc, "--version", capture=True).splitlines()[0],
        "arm_core": arm_compile(args.arm_cc, out) if args.arm_cc else "not requested",
    }
    (out / "inputs.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
