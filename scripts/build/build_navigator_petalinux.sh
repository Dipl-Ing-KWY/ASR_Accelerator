#!/usr/bin/env bash
set -eo pipefail

if [[ $# -lt 3 || $# -gt 4 ]]; then
    printf 'Usage: %s <PetaLinux settings.sh> <Navigator XSA> <new output directory> [existing PetaLinux project]\n' "$0" >&2
    exit 2
fi
settings=$(realpath -e "$1")
xsa=$(realpath -e "$2")
out=$(realpath -m "$3")
if [[ $# -eq 4 ]]; then
    project=$(realpath -e "$4")
    test -f "$project/project-spec/configs/config"
else
    project="$out/navigator-linux"
fi
mkdir "$out"

source "$settings" "$(dirname "$settings")"
if [[ $# -eq 3 ]]; then
    cd "$out"
    petalinux-create project --template zynq --name navigator-linux
fi
cd "$project"
petalinux-config --get-hw-description "$xsa" --silentconfig

# A complete RAM rootfs allows the first boot to use the existing FAT32 SD.
python3 - <<'PYTHON'
from pathlib import Path
import re

path = Path("project-spec/configs/config")
config = path.read_text()
rootfs = r"^(?:# )?(CONFIG_SUBSYSTEM_ROOTFS_(?:INITRAMFS|INITRD|EXT4|NFS|JFFS2|UBIFS|OTHER))(?:=.*| is not set)$"

def select_initrd(match):
    name = match[1]
    return f"{name}=y" if name == "CONFIG_SUBSYSTEM_ROOTFS_INITRD" else f"# {name} is not set"

config, count = re.subn(rootfs, select_initrd, config, flags=re.MULTILINE)
if not count or "CONFIG_SUBSYSTEM_ROOTFS_INITRD=y\n" not in config:
    raise SystemExit("Cannot configure INITRD in this PetaLinux project")
setting = 'CONFIG_SUBSYSTEM_INITRAMFS_IMAGE_NAME="petalinux-image-minimal"'
config, count = re.subn(r'^CONFIG_SUBSYSTEM_INITRAMFS_IMAGE_NAME=.*$', setting, config, flags=re.MULTILINE)
if not count:
    config += f"\n{setting}\n"
config = re.sub(r'^CONFIG_SUBSYSTEM_COPY_TO_TFTPBOOT=y$',
                '# CONFIG_SUBSYSTEM_COPY_TO_TFTPBOOT is not set', config, flags=re.MULTILINE)
path.write_text(config)
PYTHON

petalinux-config --silentconfig
grep -Fxq 'CONFIG_SUBSYSTEM_ROOTFS_INITRD=y' project-spec/configs/config
grep -Fxq 'CONFIG_SUBSYSTEM_INITRAMFS_IMAGE_NAME="petalinux-image-minimal"' project-spec/configs/config
petalinux-build
mkdir "$out/sd"
petalinux-package boot --fsbl images/linux/zynq_fsbl.elf --fpga no --u-boot --boot-device sd \
    --output "$out/sd/BOOT.BIN"
test -s "$out/sd/BOOT.BIN"
for image in image.ub boot.scr; do
    test -s "images/linux/$image"
    cp "images/linux/$image" "$out/sd/"
done
fit="$out/sd/image.ub"
dumpimage -l "$fit" | tee "$out/image-fit.txt"
grep -Eiq 'Type:[[:space:]]*RAMDisk Image' "$out/image-fit.txt"
fit_config=$(fdtget -t s "$fit" /configurations default)
fit_ramdisk=$(fdtget -t s "$fit" "/configurations/$fit_config" ramdisk)
test "$(fdtget -t s "$fit" "/images/$fit_ramdisk" type)" = ramdisk

cd "$out/sd"
sha256sum BOOT.BIN image.ub boot.scr > SHA256SUMS
