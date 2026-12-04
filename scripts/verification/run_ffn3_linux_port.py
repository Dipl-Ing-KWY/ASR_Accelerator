"""Build and run the FFN3 Linux MatrixPort contract with an injected HOST session."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "reports/P7-001/20261201-u2-t5-byte-02"
FIXTURE_HASHES = {
    "p2.a.bin": "0bf74a4774196a8363057e8e89e73da4f7582cf82a2aa1ebf35b906b993c8a0c",
    "p2.b.bin": "3666fad16d5093df478272dabbde67d0745824bea90d5e17b090327bc1c8b8e3",
}
SOURCES = (
    "ps/pl_hal/linux_ffn3_matrix_port.cc",
    "ps/pl_hal/matrix_job_backend.cc",
    "tests/ps_only/runtime/custom_op/test_linux_ffn3_matrix_port.cc",
)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def command(*args, capture=False, timeout=60):
    result = subprocess.run(args, cwd=ROOT, check=True, timeout=timeout,
                            text=True, stdout=subprocess.PIPE if capture else None)
    return result.stdout.strip() if capture else None


def mingw_uapi(out):
    linux = out / "host-uapi/linux"
    linux.mkdir(parents=True)
    (linux / "types.h").write_text(
        "#pragma once\n#include <stdint.h>\ntypedef uint32_t __u32;\ntypedef uint64_t __u64;\n")
    (linux / "ioctl.h").write_text(
        "#pragma once\n#define _IOW(type,nr,arg) (0x40000000u | ((unsigned)sizeof(arg)<<16)"
        " | ((unsigned)(type)<<8) | (unsigned)(nr))\n")
    return ["-I" + str(linux.parent)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("cxx", "out", "arm-cxx"):
        parser.add_argument("--" + option, type=lambda s: Path(s).resolve(),
                            required=option != "arm-cxx")
    parser.add_argument("--linux-one", action="store_true",
                        help="cross-link the real fd transport and one-job Linux entry point")
    parser.add_argument("--static-one", action="store_true",
                        help="link the one-job CLI without a target dynamic loader")
    args = parser.parse_args()
    if args.linux_one and not args.arm_cxx:
        parser.error("--linux-one requires --arm-cxx")
    if args.static_one and not args.linux_one:
        parser.error("--static-one requires --linux-one")
    out = args.out
    if ROOT / "build" not in out.parents or out.exists():
        parser.error("--out must be a fresh directory beneath checkout build/")
    for name, expected in FIXTURE_HASHES.items():
        if sha256(FIX / name) != expected:
            raise ValueError(f"fixture hash mismatch: {name}")
    out.mkdir(parents=True)
    command(sys.executable, "-B", ROOT / "scripts/model_preparation/render_matrix_job_v1.py",
            out / "matrix_job_nodes.inc")
    flags = ["-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror", "-pthread",
             "-I" + str(out), "-Ips/include", "-Ips/driver", "-Ips/pl_hal",
             "-Ips/ort_custom_op"]
    win = os.name == "nt"
    host = out / ("ffn3_linux_port_host.exe" if win else "ffn3_linux_port_host")
    command(args.cxx, *flags, *(["-static", *mingw_uapi(out)] if win else []),
            *SOURCES, "-o", host)
    log = command(host, *(FIX / name for name in FIXTURE_HASHES), capture=True)
    (out / "host.log").write_text(log + "\n", encoding="utf-8")
    print(log, flush=True)
    evidence = {
        "scope": "injected HOST session; no real ioctl, kernel open or DMA",
        "fixtures": FIXTURE_HASHES,
        "host_compiler": command(args.cxx, "--version", capture=True).splitlines()[0],
        "arm_linux_user_objects": "not requested",
    }
    if args.arm_cxx:
        target = command(args.arm_cxx, "-dumpmachine", capture=True)
        if target not in ("arm-linux-gnueabihf", "arm-amd-linux-gnueabi"):
            raise ValueError(f"expected ARM Linux hard-float compiler, got {target}")
        readelf = args.arm_cxx.with_name(args.arm_cxx.name.replace("g++", "readelf"))
        if readelf == args.arm_cxx or not readelf.is_file():
            raise ValueError("the ARM toolchain must have its matching readelf")
        objects = {}
        for source in SOURCES:
            obj = out / (Path(source).stem + ".arm.o")
            command(args.arm_cxx, *flags, "-mcpu=cortex-a9", "-mfpu=neon", "-mfloat-abi=hard",
                    "-c", source, "-o", obj)
            attributes = command(readelf, "-h", "-A", obj, capture=True)
            if not all(item in attributes for item in
                       ("ELF32", "Version5 EABI", "Tag_CPU_arch: v7", "Tag_ABI_VFP_args: VFP registers")):
                raise ValueError(f"unexpected ARM ELF ABI: {obj}")
            obj.with_suffix(".elf.txt").write_text(attributes + "\n", encoding="utf-8")
            objects[obj.name] = sha256(obj)
        evidence["arm_linux_user_objects"] = {
            "target": target,
            "compiler": command(args.arm_cxx, "--version", capture=True).splitlines()[0],
            "sha256": objects,
        }
        print(f"PASS {target}: 3 Cortex-A9 hard-float userspace objects compiled; execution deferred")
        if args.linux_one:
            program = out / "w0-ffn3-one"
            command(args.arm_cxx, *flags, "-mcpu=cortex-a9", "-mfpu=neon", "-mfloat-abi=hard",
                    *(["-static"] if args.static_one else []),
                    *SOURCES[:2], "ps/pl_hal/linux_ffn3_fd.cc",
                    "tests/dma/board/w0_fixed_smoke/linux_one_job.cc", "-o", program)
            attributes = command(readelf, "-h", "-A", "-lW", "-d", program, capture=True)
            if not all(item in attributes for item in
                       ("ELF32", "Version5 EABI", "Tag_CPU_arch: v7", "Tag_ABI_VFP_args: VFP registers")):
                raise ValueError("unexpected Linux one-job ELF ABI")
            interpreter = any(line.strip().startswith("INTERP ") for line in attributes.splitlines())
            if args.static_one and (interpreter or "There is no dynamic section" not in attributes):
                raise ValueError("static one-job CLI depends on the target dynamic loader")
            (out / "w0-ffn3-one.elf.txt").write_text(attributes + "\n", encoding="utf-8")
            evidence["arm_linux_one_job"] = {"sha256": sha256(program), "execution": "deferred",
                                             "interpreter": interpreter}
            print("PASS Cortex-A9 link: real Linux fd, MatrixPort, and one-job CLI; execution deferred")
    (out / "inputs.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
