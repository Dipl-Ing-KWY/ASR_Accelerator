#!/usr/bin/env bash
# Build the isolated mic fixture module, overlay and Linux userspace bridge.
set -euo pipefail
if [[ $# != 4 || -z ${CROSS_COMPILE:-} || -z ${ARM_CXX:-} ]]; then
    echo 'usage: CROSS_COMPILE=<prefix> ARM_CXX=<c++> DTC=<dtc> $0 <kernel-source> <kernel-output> <work-dir> <new-output-dir>' >&2
    exit 2
fi
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
kernel=$(realpath -- "$1")
kernel_out=$(realpath -- "$2")
work=$(realpath -m -- "$3")
out=$(realpath -m -- "$4")
driver="$kernel/drivers/dma/xilinx/xilinx_dma.c"
printf '%s  %s\n' 62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b "$driver" | sha256sum -c
mkdir -- "$work" "$out"
cp -- "$repo/ps/driver/asr_mic_live_probe.c" "$work/"
printf 'obj-m := asr_mic_live_probe.o\n' > "$work/Makefile"
make -C "$kernel" O="$kernel_out" ARCH=arm CROSS_COMPILE="$CROSS_COMPILE" M="$work" W=1 modules
cp -- "$work/asr_mic_live_probe.ko" "$out/"
"${DTC:-dtc}" -@ -I dts -O dtb -o "$out/navigator-mic-live-test.dtbo" "$repo/ps/driver/dts/navigator-mic-live-test.dtso"
audio="$repo/ps/app/audio"
third="$repo/third_party/src/sherpa_resample_5572246"
"$ARM_CXX" -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -O2 -DNDEBUG -std=c++17 \
    -Wall -Wextra -pthread -I "$repo/ps/include" -I "$audio" -I "$third" \
    "$audio/mic_live_cpu_only.cc" "$audio/pcm_normalizer.cc" "$audio/stream_resampler.cc" \
    "$third/sherpa-onnx/csrc/resample.cc" -o "$out/mic-live-cpu-only"
file "$out/"*
sha256sum "$out/"*
