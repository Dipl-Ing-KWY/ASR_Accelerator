#!/usr/bin/env python3
"""Build the inert-until-confirmed FFN3 job RAM initrd, without an owner image."""

import argparse
import gzip
import json
from pathlib import Path
import stat
import struct
import subprocess

import stage_w0_resource_review as review
from stage_w0_ram_linux_fit import newc_entry
from stage_w0_smp_diag import build_pid1, diagnostic_archive
from w0_direct_ram_bounds import bounds


ROOT = review.ROOT
INIT = ROOT / "tests/dma/board/w0_fixed_smoke/one_job_init.c"
BASE_FDT = review.SMP / "direct-smp-diag.dtb"
FIX = ROOT / "reports/P7-001/20261201-u2-t5-byte-02"
PAYLOADS = {
    "w0-ffn3-one": (ROOT / "build/ffn3-board-one-static/w0-ffn3-one",
                   "869842fe3f52a397d318ca2a2d160f49e25560be9e323c19de0faaf51b710352", 0o500),
    "p2.a.bin": (FIX / "p2.a.bin", "0bf74a4774196a8363057e8e89e73da4f7582cf82a2aa1ebf35b906b993c8a0c", 0o400),
    "p2.b.bin": (FIX / "p2.b.bin", "3666fad16d5093df478272dabbde67d0745824bea90d5e17b090327bc1c8b8e3", 0o400),
    "p2.c.i32le": (ROOT / "build/ffn3-real-fixed-smoke/p2.c.i32le",
                  "7a43e98330d44143f1725f88043c0c5b6a7670f2d8865105b8aefef1bf81ddcb", 0o400),
}


def verify_oracle(a, b, golden):
    if (len(a), len(b), len(golden)) != (20480, 122880, 24576):
        raise ValueError("FFN3 fixture length differs")
    signed_b = memoryview(b).cast("b")
    columns = [list(signed_b[j::192]) for j in range(192)]
    actual = []
    for i in range(0, len(a), 640):
        row = [x - 1 for x in a[i:i+640]]
        actual.extend(sum(x * y for x, y in zip(row, col)) for col in columns)
    if struct.pack("<6144i", *actual) != golden:
        raise ValueError("independent signed INT32 Golden comparison differs")


def stage(out, prefix, tar, dtc):
    files = {name: review.verified_bytes(path, digest) for name, (path, digest, _) in PAYLOADS.items()}
    verify_oracle(files["p2.a.bin"], files["p2.b.bin"], files["p2.c.i32le"])
    out.mkdir()
    init = build_pid1(prefix, out, sources=(INIT,), options=("-ffunction-sections", "-Wl,--gc-sections"))
    contents = gzip.decompress(diagnostic_archive(init))
    trailer = newc_entry(6, "TRAILER!!!", 0, b"", (0, 0))
    if not contents.endswith(trailer):
        raise ValueError("unexpected reviewed base initramfs")
    contents = contents[:-len(trailer)] + b"".join(
        newc_entry(i, name, stat.S_IFREG | PAYLOADS[name][2], data, (0, 0))
        for i, (name, data) in enumerate(files.items(), 6))
    ramdisk = gzip.compress(contents + newc_entry(6 + len(files), "TRAILER!!!", 0, b"", (0, 0)), mtime=0)
    path = out / "initrd.cpio.gz"
    path.write_bytes(ramdisk)
    names = subprocess.check_output([tar, "-tf", str(path)]).decode("ascii").splitlines()
    if [name.rstrip("/") for name in names] != ["dev", "proc", "sys", "dev/console", "init", *files]:
        raise ValueError("independent archive inventory differs")
    for name, expected in {"init": init, **files}.items():
        if subprocess.check_output([tar, "-xOf", str(path), name]) != expected:
            raise ValueError(f"independent archive extraction differs for {name}")
    (out / "archive.list.txt").write_bytes(subprocess.check_output([tar, "-tvf", str(path)]))
    base = review.verified_bytes(BASE_FDT, review.INPUTS[BASE_FDT])
    tree = review.review_tree(base, len(ramdisk))
    dts = out / "reference-one-job.dts"
    dts.write_bytes(("/dts-v1/;\n" + "\n".join(review.dts_lines(tree, apply_policy=False)) + "\n").encode("ascii"))
    dtb = out / "reference-one-job.dtb"
    with (out / "dtc.log").open("wb") as log:
        subprocess.run([dtc, "-I", "dts", "-O", "dtb", "-o", str(dtb), str(dts)],
                       stdout=log, stderr=subprocess.STDOUT, check=True)
    candidate = dtb.read_bytes()
    parsed, memreserve = review.parse_fdt(candidate)
    if memreserve or review._inventory(tree) != review._inventory(parsed):
        raise ValueError("reference DT round-trip differs")
    reference = bounds(review.ZIMAGE, review.FDT, len(candidate), review.INITRD,
                       (*review.FSBL_LOAD, review.POOL), initrd_size=len(ramdisk))
    result = {"status": "USERSPACE_ONLY_NO_OWNER_IMAGE", "positive_attestation": False,
              "golden_exact_words": 6144, "za": 1,
              "files": {name: {"bytes": len(data), "sha256": review.sha256(data)}
                        for name, data in {"initrd.cpio.gz": ramdisk, "init.arm": init, dtb.name: candidate,
                                           **files}.items()},
              "reference_kernel_intervals_only": reference["intervals"], "final_owner_fdt": None}
    (out / "manifest.json").write_bytes((json.dumps(result, indent=2) + "\n").encode("ascii"))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cross-prefix", required=True)
    parser.add_argument("--tar", default="tar.exe")
    parser.add_argument("--dtc", default="dtc")
    args = parser.parse_args()
    try:
        out = args.output.resolve()
        if not out.is_relative_to(ROOT / "build"):
            raise ValueError("output must be a fresh directory within build")
        print(json.dumps(stage(out, args.cross_prefix, args.tar, args.dtc), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, f"BLOCKED: {error}\n")


if __name__ == "__main__":
    main()
