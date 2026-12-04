#!/usr/bin/env python3
"""Build only the inert ARM PID1 and stage its bounded SMP RAM review inputs."""

import argparse
import gzip
import json
from pathlib import Path
import stat
import subprocess

from stage_w0_direct_smp_review import (FSBL_SHA256, PINNED, secondary_entry, smp_tree, verify_layout)
from stage_w0_ram_linux_fit import newc_entry
from stage_w0_ram_preflight import dts_lines
from validate_w0_pool_dt import sha256
from w0_boot_worksheet import verified_bytes


ROOT = Path(__file__).resolve().parents[2]
INIT_SOURCE = ROOT / "tests/dma/board/w0_smp_diag/init.c"


def build_pid1(prefix, out, *, sources=(INIT_SOURCE,), options=()):
    dest = out / "init.arm"
    subprocess.run([prefix + "gcc", "-marm", "-mcpu=cortex-a9", "-Os", "-Wall", "-Wextra", "-Werror",
                    "-ffreestanding", "-fno-builtin", "-fno-stack-protector", "-fno-unwind-tables",
                    "-fno-asynchronous-unwind-tables", "-nostdlib", "-static", "-no-pie",
                    "-Wl,--build-id=none,-e,_start,-z,noexecstack", *options, "-o", str(dest), *map(str, sources)],
                   check=True)
    evidence = subprocess.check_output([prefix + "readelf", "-hlWd", str(dest)], text=True)
    (out / "init.readelf.txt").write_text(evidence, encoding="ascii")
    if not all(token in evidence for token in ("ELF32", "little endian", "EXEC (Executable file)",
                                                "ARM", "Version5 EABI", "There is no dynamic section")):
        raise ValueError("PID1 is not the expected static ARM EABI5 executable")
    headers = [line.split() for line in evidence.splitlines()]
    loads = [fields for fields in headers if fields and fields[0] == "LOAD"]
    stacks = [fields for fields in headers if fields and fields[0] == "GNU_STACK"]
    if (not loads or not any("E" in fields[6:-1] for fields in loads)
            or any("W" in "".join(fields[6:-1]) and "E" in "".join(fields[6:-1]) for fields in loads)
            or not stacks or any("E" in "".join(fields[6:-1]) for fields in stacks)
            or any(fields and fields[0] in {"INTERP", "DYNAMIC"} for fields in headers)):
        raise ValueError("PID1 has unexpected interpreter, LOAD or stack permissions")
    disassembly = subprocess.check_output([prefix + "objdump", "-d", str(dest)], text=True)
    (out / "init.disassembly.txt").write_text(disassembly, encoding="ascii")
    return dest.read_bytes()


def diagnostic_archive(init):
    members = [(name, stat.S_IFDIR | 0o755, b"", (0, 0)) for name in ("dev", "proc", "sys")]
    members.extend((("dev/console", stat.S_IFCHR | 0o600, b"", (5, 1)),
                    ("init", stat.S_IFREG | 0o755, init, (0, 0)),
                    ("TRAILER!!!", 0, b"", (0, 0))))
    return gzip.compress(b"".join(newc_entry(i, *entry) for i, entry in enumerate(members, 1)), mtime=0)


def verify_archive(tar, archive, init, out):
    def run(option, *names):
        return subprocess.check_output([tar, option, str(archive), *names])

    names = run("-tf").decode("ascii").splitlines()
    if [name.rstrip("/") for name in names] != ["dev", "proc", "sys", "dev/console", "init"]:
        raise ValueError("independent archive inventory differs")
    if run("-xOf", "init") != init:
        raise ValueError("independent archive extraction differs")
    listing = run("-tvf").decode("ascii", errors="replace")
    if not any(line.startswith("crw-------") and "5,1" in line.replace(" ", "")
               and line.endswith("dev/console") for line in listing.splitlines()):
        raise ValueError("independent archive console metadata differs")
    (out / "archive.list.txt").write_text(listing, encoding="utf-8")


def stage(source, fsbl, out, prefix, dtc, tar):
    config = verified_bytes(source / "evidence/config.resolved", PINNED["evidence/config.resolved"])
    symbols = verified_bytes(source / "evidence/System.map", PINNED["evidence/System.map"])
    verified_bytes(source / "evidence/vmlinux", PINNED["evidence/vmlinux"])
    verified_bytes(fsbl, FSBL_SHA256)
    kernel = verified_bytes(source / "fit-review/kernel.payload", PINNED["fit-review/kernel.payload"])
    base = verified_bytes(source / "fit-review/fdt.payload", PINNED["fit-review/fdt.payload"])
    if not {b"CONFIG_PROC_FS=y", b"CONFIG_SYSFS=y", b"CONFIG_BLK_DEV_INITRD=y",
            b"CONFIG_RD_GZIP=y"} <= set(config.splitlines()):
        raise ValueError("pinned kernel lacks diagnostic PID1 prerequisites")
    cpu1_entry = secondary_entry(config, symbols)
    out.mkdir()
    init = build_pid1(prefix, out)
    archive = diagnostic_archive(init)
    (out / "initrd.cpio.gz").write_bytes(archive)
    verify_archive(tar, out / "initrd.cpio.gz", init, out)
    tree = smp_tree(base, len(archive))
    dts = "/dts-v1/;\n" + "\n".join(dts_lines(tree, apply_policy=False)) + "\n"
    (out / "direct-smp-diag.dts").write_bytes(dts.encode("ascii"))
    with (out / "dtc.log").open("wb") as log:
        subprocess.run([dtc, "-I", "dts", "-O", "dtb", "-o", "direct-smp-diag.dtb", "direct-smp-diag.dts"],
                       cwd=out, stdout=log, stderr=subprocess.STDOUT, check=True)
    dtb = (out / "direct-smp-diag.dtb").read_bytes()
    layout = verify_layout(base, dtb, cpu1_entry, initrd_size=len(archive))
    (out / "zImage").write_bytes(kernel)
    result = {
        "status": "SMP_DIAGNOSTIC_REVIEW_ONLY_DO_NOT_LOAD",
        "inputs_sha256": {**{name: value for name, value in PINNED.items()
                             if name != "fit-review/ramdisk.payload"}, "fsbl": FSBL_SHA256,
                          "pid1_source": sha256(INIT_SOURCE.read_bytes())},
        "payloads_sha256": {"zImage": sha256(kernel), "initrd.cpio.gz": sha256(archive),
                            "direct-smp-diag.dtb": sha256(dtb), "init.arm": sha256(init)},
        "layout": layout,
        "clock_observation": "post-init PS register snapshot only, separate from CCF",
    }
    (out / "manifest.json").write_bytes((json.dumps(result, indent=2) + "\n").encode("ascii"))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "fsbl", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--cross-prefix", required=True)
    parser.add_argument("--dtc", default="dtc")
    parser.add_argument("--tar", default="tar.exe")
    args = parser.parse_args()
    try:
        print(json.dumps(stage(args.source, args.fsbl, args.output, args.cross_prefix, args.dtc, args.tar),
                         indent=2))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, f"BLOCKED: {error}\n")


if __name__ == "__main__":
    main()
