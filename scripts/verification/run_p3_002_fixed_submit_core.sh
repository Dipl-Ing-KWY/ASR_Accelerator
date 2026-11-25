#!/usr/bin/env bash
# Compile the unchanged fixed-submit core against test-local service stubs.
set -euo pipefail

if [[ $# != 2 ]]; then
    echo "usage: $0 <generated-kernel-table-directory> <new-output-dir>" >&2
    exit 2
fi

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
table_dir=$(realpath -- "$1")
out=$(realpath -m -- "$2")
test -s "$table_dir/asr_kernel_projection_tables.inc"
mkdir -- "$out"
mkdir -p -- "$out/stubs/linux"

# The test translation unit supplies the kernel APIs and state it exercises.
for header in dma-mapping limits mm slab uaccess; do
    : > "$out/stubs/linux/$header.h"
done

flags=(-std=c11 -Wall -Wextra -Werror -pedantic)
if [[ ${ASR_SANITIZE:-0} == 1 ]]; then
    flags+=(-fsanitize=address,undefined -fno-omit-frame-pointer -g)
fi

"${CC:-cc}" "${flags[@]}" -I "$out/stubs" -I "$table_dir" -I "$repo/ps/include" \
    "$repo/tests/dma/mock/test_fixed_submit_core.c" -o "$out/test_fixed_submit_core"
"$out/test_fixed_submit_core"
