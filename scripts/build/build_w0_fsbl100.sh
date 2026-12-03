#!/usr/bin/env bash
# Run in a PetaLinux 2025.2 environment. New project and boot files only.
set -euo pipefail
[[ $# == 5 ]]
root=$(cd "$(dirname "$0")/../.." && pwd)
xsa=$(realpath -e "$1"); ub=$(realpath -e "$3"); out=$(realpath -m "$5")
echo "$2  $xsa" | sha256sum -c -
echo "$4  $ub" | sha256sum -c -
audit="$root/scripts/verification/check_w0_fsbl_clock.py"
python3 "$audit" xsa "$xsa"
mkdir "$out"; cd "$out"
petalinux-create project --template zynq --name w0-boot
cd w0-boot
petalinux-config --get-hw-description "$xsa" --silentconfig
petalinux-build -c bootloader
cp images/linux/zynq_fsbl.elf ../fsbl.elf
cd ..
python3 "$audit" elf fsbl.elf
cp "$ub" u-boot.elf
printf 'the_ROM_image: { [bootloader] fsbl.elf u-boot.elf }\n' > boot.bif
bootgen -arch zynq -image boot.bif -o BOOT.BIN
python3 "$audit" boot BOOT.BIN
sha256sum "$xsa" fsbl.elf u-boot.elf BOOT.BIN > boot.sha256
