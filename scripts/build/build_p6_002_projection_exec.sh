#!/usr/bin/env bash
# Build the bounded ARM32 /dev/asr-projection-exec kernel module.
set -euo pipefail
if [[ $# != 6 || -z ${CROSS_COMPILE:-} ]]; then
    echo "usage: CROSS_COMPILE=<prefix> $0 <kernel-source> <kernel-output> <m6-generated-dir> <board-generated-dir> <vectors-dir> <new-output-dir>" >&2
    exit 2
fi
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
src=$(realpath -- "$1")
obj=$(realpath -- "$2")
m6=$(realpath -- "$3")
board=$(realpath -- "$4")
vectors=$(realpath -- "$5")
out=$(realpath -m -- "$6")
for file in "$src/Makefile" "$src/drivers/dma/xilinx/xilinx_dma.c" \
            "$obj/.config" "$obj/Module.symvers" "$obj/include/generated/autoconf.h" \
            "$m6/asr_m6_control_generated.h" "$board/asr_m6_joint_board_generated.h" \
            "$vectors/asr_projection_full_replay_vectors_generated.h" \
            "$vectors/control_profile.json"; do
    [[ -s $file ]] || { echo "missing input: $file" >&2; exit 2; }
done
expected=62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b
actual=$(sha256sum "$src/drivers/dma/xilinx/xilinx_dma.c" | cut -d' ' -f1)
[[ $actual == "$expected" ]] || { echo "unexpected xilinx_dma.c SHA-256: $actual" >&2; exit 2; }
control_sha=$(sha256sum "$vectors/control_profile.json" | cut -d' ' -f1)
grep -Fq "#define ASR_P4_FULL_REPLAY_CONTROL_PROFILE_SHA256 \"$control_sha\"" \
    "$vectors/asr_projection_full_replay_vectors_generated.h" || {
        echo "vector table is not bound to supplied M6 control profile" >&2; exit 2;
    }
grep -Fq "ASR_M6_PROFILE_SHA256 \"$control_sha\"" "$m6/asr_m6_control_generated.h" || {
    echo "M6 generated header is not bound to supplied control profile" >&2; exit 2;
}
if [[ -e $out ]]; then
    echo "output directory must be new: $out" >&2
    exit 2
fi
mkdir -p "$out"
cp -- "$repo/ps/driver/asr_projection_exec.c" \
       "$repo/ps/driver/asr_m6_joint_probe.c" \
       "$repo/ps/include/asr_projection_exec_uapi.h" \
       "$m6/asr_m6_control_generated.h" \
       "$board/asr_m6_joint_board_generated.h" \
       "$vectors/asr_projection_full_replay_vectors_generated.h" \
       "$out/"
printf 'obj-m := asr_projection_exec.o\nccflags-y += -I$(src)\n' > "$out/Makefile"
{
    printf 'command: make -C %q O=%q ARCH=arm CROSS_COMPILE=%q M=%q W=1 modules\n' "$src" "$obj" "$CROSS_COMPILE" "$out"
    make -C "$src" O="$obj" ARCH=arm CROSS_COMPILE="$CROSS_COMPILE" M="$out" W=1 modules
} 2>&1 | tee "$out/kbuild.log"
sha256sum "$out/asr_projection_exec.ko" | tee "$out/build_hashes.sha256"
printf 'kernel_source=%s\nkernel_output=%s\nprovider_sha256=%s\ncontrol_profile_sha256=%s\n' \
    "$src" "$obj" "$actual" "$control_sha" > "$out/build_identity.txt"
