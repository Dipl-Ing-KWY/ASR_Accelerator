#!/usr/bin/env python3
"""Package the non-admitting W0 Linux review FIT, with load and entry unset."""

import argparse
import gzip
import json
from pathlib import Path
import stat
import struct
import subprocess

from validate_w0_pool_dt import parse_fdt
from verify_uboot_nomedia_check import _archive_members, verify_archive
from w0_boot_worksheet import child, digest, fit_payloads, string_prop, verified_bytes
from w0_ram_maintenance_policy import REFERENCE_SHA256, review_policy


PID1_SHA256 = "200f1c1412bd4508bfc9ec858b25c5bd841e73045895d15635d9ef9302716b46"
DTB_SHA256 = "cf909cc3e8f153fd7750df76b3f6e9158ae28260d638b6fa28d87a903fa0511a"
KINDS = {"kernel": "kernel", "ramdisk": "ramdisk", "fdt": "flat_dt"}


def newc_entry(inode, name, mode=0, data=b"", rdev=(0, 0)):
    name = name.encode("ascii") + b"\0"
    fields = (inode, mode, 0, 0, 2 if stat.S_ISDIR(mode) else 1, 0,
              len(data), 0, 0, *rdev, len(name), 0)
    header = b"070701" + "".join(f"{field:08x}" for field in fields).encode("ascii") + name
    return header + b"\0" * (-len(header) % 4) + data + b"\0" * (-len(data) % 4)


def initramfs(init):
    return gzip.compress(b"".join((
        newc_entry(1, "dev", stat.S_IFDIR | 0o755),
        newc_entry(2, "dev/console", stat.S_IFCHR | 0o600, rdev=(5, 1)),
        newc_entry(3, "init", stat.S_IFREG | 0o755, init),
        newc_entry(4, "TRAILER!!!"),
    )), mtime=0)


def verify_fit(blob, payloads):
    root, reservations = parse_fdt(blob)
    if reservations or set(root.props) != {"description", "#address-cells", "timestamp"}:
        raise ValueError("unexpected FIT root metadata")
    if sorted(node.name for node in root.children) != ["configurations", "images"]:
        raise ValueError("unexpected FIT top-level nodes")
    configs = child(root, "configurations")
    if configs.props != {"default": b"review\0"} or [n.name for n in configs.children] != ["review"]:
        raise ValueError("FIT requires one review configuration")
    selected = child(configs, "review")
    if selected.children or selected.props != {name: name.encode() + b"\0" for name in KINDS}:
        raise ValueError("unexpected FIT references")
    images = child(root, "images")
    if images.props or sorted(node.name for node in images.children) != sorted(KINDS):
        raise ValueError("unexpected FIT payload nodes")
    result = fit_payloads(blob)
    for role, kind in KINDS.items():
        node = child(images, role)
        expected = {"description", "type", "arch", "compression", "data"}
        if role != "fdt":
            expected.add("os")
        if (set(node.props) != expected or string_prop(node, "type") != kind or
                string_prop(node, "arch") != "arm" or string_prop(node, "compression") != "none" or
                (role != "fdt" and string_prop(node, "os") != "linux") or
                [n.name for n in node.children] != ["hash-1"] or
                node.children[0].children or set(node.children[0].props) != {"algo", "value"} or
                node.props["data"] != payloads[role]):
            raise ValueError(f"{role}: unexpected FIT metadata or bytes")
    return result


def stage(args):
    uboot = verify_archive(args.uboot, args.uboot_inputs / "baseline.config",
                           args.uboot_inputs / "seed.config")
    boot_files = _archive_members(args.uboot)
    dtb = verified_bytes(args.dtb, DTB_SHA256)
    reference, _ = parse_fdt(verified_bytes(args.reference, REFERENCE_SHA256))
    review_policy(reference, *parse_fdt(dtb))
    kernel = verified_bytes(args.kernel, args.kernel_sha256)
    if len(kernel) < 0x30 or struct.unpack_from("<I", kernel, 0x24)[0] != 0x016F2818:
        raise ValueError("kernel input has no ARM zImage magic")
    init = verified_bytes(args.init, PID1_SHA256)
    payloads = {"kernel": kernel, "ramdisk": initramfs(init), "fdt": dtb}
    args.output.mkdir()
    images = []
    for role, kind in KINDS.items():
        leaf = f"{role}.payload"
        data = payloads[role]
        (args.output / leaf).write_bytes(data)
        os_prop = 'os = "linux";' if role != "fdt" else ""
        images.append(f'''        {role} {{
            description = "W0 review {role}";
            type = "{kind}"; arch = "arm"; compression = "none"; {os_prop}
            data = /incbin/("{leaf}");
            hash-1 {{ algo = "sha256"; value = [{bytes.fromhex(digest(data)).hex(' ')}]; }};
        }};''')
    source = '''/dts-v1/;
/ {
    description = "W0 RAM Linux review only, load and entry unset";
    #address-cells = <1>;
    timestamp = <0>;
    images {
''' + "\n".join(images) + '''
    };
    configurations {
        default = "review";
        review { kernel = "kernel"; ramdisk = "ramdisk"; fdt = "fdt"; };
    };
};
'''
    (args.output / "review.its").write_bytes(source.encode("ascii"))
    with (args.output / "dtc.log").open("wb") as log:
        subprocess.run([args.dtc, "-I", "dts", "-O", "dtb", "-o", "review.itb", "review.its"],
                       cwd=args.output, stdout=log, stderr=subprocess.STDOUT, check=True)
    blob = (args.output / "review.itb").read_bytes()
    results = verify_fit(blob, payloads)
    for name in ("u-boot", "u-boot.map", "navigator-uboot-review-only.bin", "control.dtb"):
        (args.output / name).write_bytes(boot_files[f"artifacts/{name}"])
    return {"status": "NOT_READY_FOR_LOADING", "fit_sha256": digest(blob), "payloads": results,
            "init_elf_sha256": PID1_SHA256, "uboot": uboot["flat_candidate"],
            "uboot_archive": uboot["archive"], "fit_load": None, "kernel_entry": None,
            "uboot_runtime_relocation": None, "effective_linux_fdt": None,
            "positive_attestation": False, "w0_enabled": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("kernel", "dtb", "reference", "init", "uboot", "uboot-inputs", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--kernel-sha256", required=True)
    parser.add_argument("--dtc", default="dtc")
    args = parser.parse_args()
    manifest = json.dumps(stage(args), indent=2, sort_keys=True) + "\n"
    (args.output / "manifest.json").write_bytes(manifest.encode("ascii"))
    print(manifest, end="")


if __name__ == "__main__":
    main()
