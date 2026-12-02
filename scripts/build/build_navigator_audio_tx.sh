#!/usr/bin/env bash
# Build the fixed WAV TX driver and deployable=false Navigator overlay.
set -euo pipefail
if [[ $# != 3 || -z ${CROSS_COMPILE:-} ]]; then
    echo "usage: CROSS_COMPILE=<arm-prefix> DTC=<dtc> $0 <kernel-source> <kernel-output> <new-output-dir>" >&2
    exit 2
fi
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
kernel=$(realpath -- "$1")
kernel_out=$(realpath -- "$2")
out=$(realpath -m -- "$3")
[[ -f "$kernel/Makefile" && -f "$kernel_out/.config" && -f "$kernel_out/Module.symvers" ]] || {
    echo 'kernel source/output is not a prepared target build tree' >&2
    exit 2
}
driver="$kernel/drivers/dma/xilinx/xilinx_dma.c"
printf '%s  %s\n' 62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b "$driver" | sha256sum -c
[[ ! -e "$out" ]] || { echo "output already exists: $out" >&2; exit 2; }
mkdir -p "$out/module-src"
cp -- "$repo/ps/driver/asr_audio_tx.c" "$repo/ps/include/asr_audio_tx_uapi.h" "$out/module-src/"
cp -- "$repo/ps/driver/dts/navigator-audio-tx-wav.dtso" "$out/"
printf 'obj-m := asr_audio_tx.o\nccflags-y += -I$(src)\n' > "$out/module-src/Makefile"
make -C "$kernel" O="$kernel_out" ARCH=arm CROSS_COMPILE="$CROSS_COMPILE" M="$out/module-src" W=1 modules
cp -- "$out/module-src/asr_audio_tx.ko" "$out/"
"${DTC:-dtc}" -@ -I dts -O dtb -o "$out/navigator-audio-tx-wav.dtbo" "$out/navigator-audio-tx-wav.dtso"
file "$out/asr_audio_tx.ko" "$out/navigator-audio-tx-wav.dtbo"
sha256sum "$out/asr_audio_tx.ko" "$out/navigator-audio-tx-wav.dtbo"
