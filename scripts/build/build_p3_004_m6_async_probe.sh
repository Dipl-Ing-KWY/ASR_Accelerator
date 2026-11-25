#!/usr/bin/env bash
# P3-004 isolated asynchronous test module; not part of production Kbuild.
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
for file in "$src/Makefile" "$src/drivers/dma/xilinx/xilinx_dma.c" "$obj/.config" "$obj/Module.symvers" "$obj/include/generated/autoconf.h" "$generated/asr_m6_control_generated.h" "$generated/asr_m6_joint_board_generated.h"; do
    [[ -s $file ]] || { echo "missing input: $file" >&2; exit 2; }
done
expected=62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b
actual=$(sha256sum "$src/drivers/dma/xilinx/xilinx_dma.c" | cut -d' ' -f1)
[[ $actual == "$expected" ]] || { echo "unexpected xilinx_dma.c SHA-256: $actual" >&2; exit 2; }
mkdir -- "$out"
cp -- "$repo/ps/driver/asr_m6_async_probe.c" "$out/asr_m6_async_main.c"
cp -- "$repo/ps/driver/asr_m6_async_test.h" \
    "$repo/ps/driver/asr_completion.c" "$repo/ps/driver/asr_completion.h" \
    "$generated/asr_m6_control_generated.h" "$generated/asr_m6_joint_board_generated.h" "$out/"
printf 'obj-m := asr_m6_async_probe.o\nasr_m6_async_probe-y := asr_m6_async_main.o asr_completion.o\n' > "$out/Makefile"
make -C "$src" O="$obj" ARCH=arm CROSS_COMPILE="$CROSS_COMPILE" M="$out" W=1 modules
