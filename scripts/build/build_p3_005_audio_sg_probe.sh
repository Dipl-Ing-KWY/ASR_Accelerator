#!/usr/bin/env bash
# Test-only audio SG probe; production Kbuild and UAPI are unchanged.
set -euo pipefail
if [[ $# != 4 || -z ${CROSS_COMPILE:-} ]]; then
    echo "usage: CROSS_COMPILE=<prefix> $0 <kernel-source> <kernel-output> <generated-header-dir> <new-output-dir>" >&2
    exit 2
fi
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
src=$(realpath -- "$1")
obj=$(realpath -- "$2")
generated=$(realpath -- "$3")
out=$(realpath -m -- "$4")
for file in "$src/Makefile" "$src/drivers/dma/xilinx/xilinx_dma.c" "$obj/.config" "$obj/Module.symvers" "$obj/include/generated/autoconf.h" "$generated/asr_audio_sg_board_generated.h"; do
    [[ -s $file ]] || { echo "missing input: $file" >&2; exit 2; }
done
expected=62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b
actual=$(sha256sum "$src/drivers/dma/xilinx/xilinx_dma.c" | cut -d' ' -f1)
[[ $actual == "$expected" ]] || { echo "unexpected xilinx_dma.c SHA-256: $actual" >&2; exit 2; }
mkdir -- "$out"
cp -- "$repo/ps/driver/asr_audio_sg_probe.c" "$out/asr_audio_sg_main.c"
cp -- "$repo/ps/driver/asr_audio_period.c" "$repo/ps/driver/asr_audio_period.h" "$generated/asr_audio_sg_board_generated.h" "$out/"
printf 'obj-m := asr_audio_sg_probe.o\nasr_audio_sg_probe-y := asr_audio_sg_main.o asr_audio_period.o\n' > "$out/Makefile"
make -C "$src" O="$obj" ARCH=arm CROSS_COMPILE="$CROSS_COMPILE" M="$out" W=1 modules
