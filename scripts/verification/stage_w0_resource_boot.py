#!/usr/bin/env python3
"""Stage only the audited non-submitting SMP resource observation bundle."""

import argparse
import gzip
import json
from pathlib import Path
import re
import stat
import subprocess
import tarfile

import stage_w0_resource_review as review
from stage_w0_smp_diag import build_pid1, diagnostic_archive
from stage_w0_ram_linux_fit import newc_entry
from w0_boot_worksheet import verified_bytes


MODULE = "w0_resource_observer.ko"
FILES = {MODULE, "kernel.before", "kernel.after", "kernel.interfaces", "compiler.txt",
         "modpost.log", "observer.readelf", "observer.crcs", "source-revision.txt", "COMPLETE", "SHA256SUMS"}
EXPECTED_REV = b"31626ef92ff11f9d3dee01926720572666fcc65a"
RESOURCE_SOURCE = review.ROOT / "tests/dma/board/w0_resource_observer/init_resources.c"
SHA_SOURCE = review.ROOT / "ps/driver/asr_w0_linux_sha256.c"


def observer(path):
    with tarfile.open(path, "r:gz") as archive:
        entries = [member for member in archive if member.name != "evidence"]
        expected = {f"evidence/{name}" for name in FILES}
        if len(entries) != len(expected) or {member.name for member in entries} != expected:
            raise ValueError("unexpected observer archive inventory")
        files = {}
        for member in entries:
            if not member.isfile() or not 0 < member.size <= 1 << 20:
                raise ValueError("unexpected observer archive file")
            with archive.extractfile(member) as content:
                files[Path(member.name).name] = content.read()
    lines = files["SHA256SUMS"].decode("ascii").splitlines()
    if len(lines) != len(FILES - {"SHA256SUMS"}) or sorted(lines) != sorted(
            f"{review.sha256(data)}  {name}" for name, data in files.items() if name != "SHA256SUMS"):
        raise ValueError("observer archive checksums differ")
    if (files["COMPLETE"].strip() != b"COMPLETE" or files["source-revision.txt"].strip() != EXPECTED_REV
            or files["kernel.before"] != files["kernel.after"]):
        raise ValueError("observer build identity evidence differs")
    before = files["kernel.before"].splitlines()
    if [line.rsplit(b"/", 1)[-1] for line in before] != [b".config: OK", b"vmlinux: OK", b"zImage: OK"]:
        raise ValueError("kernel file verification evidence differs")
    if any(token not in files["observer.readelf"] for token in (
            b"ELF32", b"little endian", b"REL (Relocatable file)", b"ARM", b"modversions", b"ARMv7")):
        raise ValueError("observer ELF identity evidence differs")
    if not re.search(rb"^\s*MODPOST ", files["modpost.log"], re.M) or re.search(
            rb"\b(?:warning|error):", files["modpost.log"], re.I):
        raise ValueError("clean observer MODPOST evidence is required")
    if any(symbol not in files["observer.crcs"].split() for symbol in (
            b"module_layout", b"irq_of_parse_and_map", b"of_reserved_mem_lookup", b"clk_get_rate")):
        raise ValueError("observer ABI CRC evidence is incomplete")
    return files[MODULE]


def archive_with_module(init, module):
    base = gzip.decompress(diagnostic_archive(init))
    trailer = newc_entry(6, "TRAILER!!!", 0, b"", (0, 0))
    if not base.endswith(trailer):
        raise ValueError("unexpected base initramfs trailer")
    extra = newc_entry(6, MODULE, stat.S_IFREG | 0o400, module, (0, 0))
    return gzip.compress(base[:-len(trailer)] + extra + newc_entry(7, "TRAILER!!!", 0, b"", (0, 0)), mtime=0)


def stage(evidence, out, *, prefix, dtc, tar):
    module = observer(evidence)
    data = {path: verified_bytes(path, digest) for path, digest in review.INPUTS.items()}
    review.route_ranges(data[review.BOARD / "identity/run26-navigator_ps.hwh"])
    base = data[review.SMP / "direct-smp-diag.dtb"]
    out.mkdir()
    init = build_pid1(prefix, out, sources=(RESOURCE_SOURCE, SHA_SOURCE),
                      options=("-ffunction-sections", "-Wl,--gc-sections", f"-I{SHA_SOURCE.parent}"))
    archive = archive_with_module(init, module)
    ramdisk = out / "initrd.cpio.gz"
    ramdisk.write_bytes(archive)
    names = subprocess.check_output([tar, "-tf", str(ramdisk)]).decode("ascii").splitlines()
    if [name.rstrip("/") for name in names] != ["dev", "proc", "sys", "dev/console", "init", MODULE]:
        raise ValueError("independent initramfs inventory differs")
    for name, expected in (("init", init), (MODULE, module)):
        if subprocess.check_output([tar, "-xOf", str(ramdisk), name]) != expected:
            raise ValueError(f"independent archive extraction differs for {name}")
    (out / "archive.list.txt").write_bytes(subprocess.check_output([tar, "-tvf", str(ramdisk)]))
    source = out / "resource-observe.dts"
    tree = review.review_tree(base, len(archive))
    source.write_bytes(("/dts-v1/;\n" + "\n".join(review.dts_lines(tree, apply_policy=False)) + "\n").encode("ascii"))
    fdt = out / "resource-observe.dtb"
    with (out / "dtc.log").open("wb") as log:
        subprocess.run([dtc, "-I", "dts", "-O", "dtb", "-o", str(fdt), str(source)],
                       stdout=log, stderr=subprocess.STDOUT, check=True)
    layout = review.verify(base, fdt.read_bytes(), len(archive))
    (out / "zImage").write_bytes(data[review.SMP / "zImage"])
    files = {path.name: {"bytes": path.stat().st_size, "sha256": review.sha256(path.read_bytes())}
             for path in (fdt, ramdisk, out / "init.arm", out / "zImage")}
    files[MODULE] = {"bytes": len(module), "sha256": review.sha256(module)}
    result = {"profile": "W0_SMP_RESOURCE_OBSERVATION_V1", "positive_attestation": False,
              "observer_evidence_sha256": review.sha256(evidence.read_bytes()), "artifacts": files,
              "layout": layout, "observation_pool": review.POOL}
    (out / "manifest.json").write_bytes((json.dumps(result, indent=2) + "\n").encode("ascii"))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cross-prefix", required=True)
    parser.add_argument("--dtc", default="dtc")
    parser.add_argument("--tar", default="tar.exe")
    args = parser.parse_args()
    try:
        out = args.output.resolve()
        if not out.is_relative_to(review.ROOT / "build"):
            raise ValueError("output must be a fresh directory within build")
        print(json.dumps(stage(args.evidence, out, prefix=args.cross_prefix, dtc=args.dtc, tar=args.tar), indent=2))
    except (OSError, ValueError, tarfile.TarError, subprocess.SubprocessError) as error:
        parser.exit(2, f"BLOCKED: {error}\n")


if __name__ == "__main__":
    main()
