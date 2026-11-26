#!/bin/sh
# Load the signed-off experiment bitstream and matching overlay into volatile board state.
set -eu
[ "$#" -eq 2 ] && [ "$(id -u)" -eq 0 ] && [ "$(uname -m)" = armv7l ]
image=$1
expected=$2
case "$expected" in *[!0123456789abcdef]*|'') exit 2 ;; esac
[ "${#expected}" = 64 ]
dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
test -r "$dir/navigator-mic-live-test.dtbo"
printf '%s  %s\n' "$expected" "$image" | sha256sum -c
mgr=/sys/class/fpga_manager/fpga0
ov=/sys/kernel/config/device-tree/overlays/asr-mic-live
fw=/lib/firmware/navigator_audio_mic_probe.bin
test ! -e "$fw" && test ! -e "$ov"
test ! -e /sys/bus/platform/devices/40410000.dma
test ! -e /sys/bus/platform/devices/40400000.dma
test ! -d /sys/module/asr_mic_live_probe
mkdir -p /lib/firmware
cp "$image" "$fw"
echo 0 > "$mgr/flags"
echo navigator_audio_mic_probe.bin > "$mgr/firmware"
grep -qx operating "$mgr/state"
mkdir "$ov"
cat "$dir/navigator-mic-live-test.dtbo" > "$ov/dtbo"
grep -qx applied "$ov/status"
test "$(basename "$(readlink /sys/bus/platform/devices/40410000.dma/driver)")" = xilinx-vdma
test -d /sys/bus/platform/devices/43c20000.asr-mic-live
echo PASS_MIC_AUDIO_SG_PROVIDER_BOUND
