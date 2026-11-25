#!/usr/bin/env bash
# Build the P3-002 staging module against an already configured ARM kernel.
set -euo pipefail

if [[ $# -lt 3 || $# -gt 4 || -z ${CROSS_COMPILE:-} ]]; then
    echo "usage: CROSS_COMPILE=<prefix> $0 <kernel-source> <kernel-output> <new-output-dir> [generated-kernel-table]" >&2
    exit 2
fi

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
kernel_source=$(realpath -- "$1")
kernel_output=$(realpath -- "$2")
out=$(realpath -m -- "$3")

for file in "$kernel_source/Makefile" "$kernel_output/.config" \
    "$kernel_output/Module.symvers" "$kernel_output/include/generated/autoconf.h"; do
    if [[ ! -s $file ]]; then
        echo "missing configured kernel build input: $file" >&2
        exit 2
    fi
done

mkdir -- "$out"
mkdir -- "$out/include"
cp -- "$repo"/ps/driver/{Makefile,asr_staging_internal.h,asr_buffer.c,asr_uapi.c,asr_dma_provider.c,asr_fixed_submit.c} "$out/"
cp -- "$repo/ps/include/asr_uapi.h" "$out/include/"
table="$out/include/asr_kernel_projection_tables.inc"
if [[ $# == 4 ]]; then
    cp -- "$4" "$table"
else
    python3 "$repo/scripts/model_preparation/generate_hal_projection_tables.py" --kernel --output "$table"
fi
make -C "$kernel_source" O="$kernel_output" ARCH=arm CROSS_COMPILE="$CROSS_COMPILE" \
    M="$out" ASR_INCLUDE_DIR="$out/include" ASR_TABLE_DIR="$out/include" W=1 modules
