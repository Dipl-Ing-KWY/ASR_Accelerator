"""Build a ttyPS0-only autologin FIT and a small, verified SD-card installer."""
import argparse
import gzip
import hashlib
import subprocess
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def tool(*argv, **kwargs):
    return subprocess.run(argv, check=True, **kwargs).stdout


def extract(fit, index, output):
    tool("dumpimage", "-T", "flat_dt", "-p", str(index), "-o", str(output), str(fit))
    return output.read_bytes()


def literal_command(data):
    escaped = "".join(f"\\0{byte:03o}" for byte in data)
    return f"printf '%b' '{escaped}'"


def copy_commands(offset, length):
    # The target's BusyBox lacks head -c and byte-count flags on dd.
    block = 4096
    prefix = min(length, (-offset) % block)
    if prefix:
        yield f'dd if="$image" bs=1 skip={offset} count={prefix} 2>/dev/null'
        offset += prefix
        length -= prefix
    blocks, suffix = divmod(length, block)
    if blocks:
        yield f'dd if="$image" bs={block} skip={offset // block} count={blocks} 2>/dev/null'
        offset += blocks * block
    if suffix:
        yield f'dd if="$image" bs=1 skip={offset} count={suffix} 2>/dev/null'


def delta_commands(original, final, components):
    cursor = 0
    for component in sorted(components, key=final.index):
        start = final.index(component)
        if start < cursor:
            raise ValueError("overlapping reused FIT components")
        if start > cursor:
            yield literal_command(final[cursor:start])
        yield from copy_commands(original.index(component), len(component))
        cursor = start + len(component)
    if cursor < len(final):
        yield literal_command(final[cursor:])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--expected-sha256", required=True)
    args = parser.parse_args()
    image, out = args.image.resolve(), args.output.resolve()
    original = image.read_bytes()
    if digest(original) != args.expected_sha256:
        raise ValueError("unchanged Navigator source FIT required")
    out.mkdir()

    kernel = extract(image, 0, out / "kernel.bin")
    fdt = extract(image, 1, out / "system.dtb")
    ramdisk = extract(image, 2, out / "ramdisk-original.gz")
    inittab = tool("cpio", "-i", "--to-stdout", "etc/inittab", input=gzip.decompress(ramdisk),
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    old = b"PS0:12345:respawn:/usr/sbin/ttyrun ttyPS0 /bin/start_getty 115200 ttyPS0 vt102"
    new = b"PS0:12345:respawn:/usr/sbin/ttyrun ttyPS0 /sbin/agetty --autologin root 115200 ttyPS0 vt102"
    if inittab.count(old) != 1:
        raise ValueError("unexpected ttyPS0 init entry")
    patch = out / "rootfs-patch"
    (patch / "etc").mkdir(parents=True)
    (patch / "etc/inittab").write_bytes(inittab.replace(old, new))
    (patch / "etc/inittab").chmod(0o644)
    archive = tool("cpio", "-o", "-H", "newc", "--owner", "0:0", "--reproducible",
                   cwd=patch, input=b"etc/inittab\n", stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    merged = ramdisk + gzip.compress(archive, mtime=0)
    (out / "ramdisk-autologin.gz").write_bytes(merged)

    (out / "autologin.its").write_text("""/dts-v1/;
/ {
    description = "Navigator PetaLinux 6.12.40 ttyPS0 autologin";
    #address-cells = <1>;
    images {
        kernel-1 {
            description = "Linux kernel";
            data = /incbin/("kernel.bin");
            type = "kernel"; arch = "arm"; os = "linux"; compression = "none";
            load = <0x00200000>; entry = <0x00200000>;
            hash-1 { algo = "sha256"; };
        };
        fdt-system-top.dtb {
            description = "Flattened Device Tree blob";
            data = /incbin/("system.dtb");
            type = "flat_dt"; arch = "arm"; compression = "none";
            hash-1 { algo = "sha256"; };
        };
        ramdisk-1 {
            description = "petalinux-image-minimal with ttyPS0 autologin";
            data = /incbin/("ramdisk-autologin.gz");
            type = "ramdisk"; arch = "arm"; os = "linux"; compression = "none";
            hash-1 { algo = "sha256"; };
        };
    };
    configurations {
        default = "conf-system-top.dtb";
        conf-system-top.dtb {
            description = "Linux kernel, FDT blob, ramdisk";
            kernel = "kernel-1"; fdt = "fdt-system-top.dtb"; ramdisk = "ramdisk-1";
        };
    };
};
""", encoding="ascii")
    tool("mkimage", "-f", "autologin.its", "image.ub", cwd=out)
    final = (out / "image.ub").read_bytes()
    expected = [kernel, fdt, merged]
    for index, component in enumerate(expected):
        if extract(out / "image.ub", index, out / f"verified-{index}.bin") != component:
            raise ValueError(f"FIT component {index} changed")

    commands = "\n".join("    " + command for command in delta_commands(original, final, [kernel, fdt, ramdisk]))
    installer = f"""#!/bin/sh
set -eu
sd=${{1:?provide mounted Navigator boot partition}}
image="$sd/image.ub"
backup="$sd/image.ub.pre-serial-autologin"
next="$sd/image.ub.serial-autologin.new"
old_sha={digest(original)}
new_sha={digest(final)}
test "$(id -u)" = 0
test -f "$sd/BOOT.BIN" && test -f "$sd/boot.scr"
echo "$old_sha  $image" | sha256sum -c -
test ! -e "$backup" && test ! -e "$next"
trap 'rm -f "$next"' EXIT HUP INT TERM
(
{commands}
) > "$next"
echo "$new_sha  $next" | sha256sum -c -
cp "$image" "$backup"
echo "$old_sha  $backup" | sha256sum -c -
sync
mv -f "$next" "$image"
sync
echo "$new_sha  $image" | sha256sum -c -
printf '%s\\n' 'PASS Navigator serial autologin image installed'
"""
    (out / "install.sh").write_text(installer, encoding="ascii")
    (out / "SHA256SUMS").write_text(f"{digest(final)}  image.ub\n", encoding="ascii")


if __name__ == "__main__":
    main()
