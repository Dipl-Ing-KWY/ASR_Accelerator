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
target=modules
artifact=asr_projection_exec.ko
kernel_outputs=("$obj/Module.symvers")
if [[ ${ASR_PROJECTION_EXEC_OBJECT_ONLY:-0} == 1 ]]; then
    target=asr_projection_exec.o
    artifact=$target
    kernel_outputs=()
fi
board_inputs=("$board/asr_m6_joint_board_generated.h")
kbuild_mode=
if [[ ${ASR_BTT19_GROUP_EXEC:-0} == 1 ]]; then
    board_inputs=("$board/asr_btt19_board_generated.h" "$board/asr_btt19_groups_generated.h")
    kbuild_mode="-DASR_BTT19_GROUP_EXEC"
fi
for file in "$src/Makefile" "$src/drivers/dma/xilinx/xilinx_dma.c" \
            "$obj/.config" "${kernel_outputs[@]}" "$obj/include/generated/autoconf.h" \
            "$m6/asr_m6_control_generated.h" "${board_inputs[@]}" \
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
if [[ -n $kbuild_mode ]]; then
    python3 - "$board" "$m6" <<'PY'
import hashlib
import json
from pathlib import Path
import sys

board, m6 = map(Path, sys.argv[1:])
manifest = json.loads((board / "manifest.json").read_bytes())
if manifest.get("deployable") is not False:
    raise SystemExit("BTT19 build requires a non-deployable candidate profile")
for path, digest in (
    (board / "asr_btt19_groups_generated.h", manifest["generated"]["asr_btt19_groups_generated.h"]),
    (board / "asr_btt19_board_generated.h",
     manifest["platform_selection"]["generated"]["asr_btt19_board_generated.h"]),
    (m6 / "asr_m6_control_generated.h", manifest["generated"]["asr_m6_control_generated.h"]),
):
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise SystemExit(f"BTT19 generated artifact differs from its manifest: {path}")
PY
    group_sha=$(sha256sum "$board/group_profile.json" | cut -d' ' -f1)
    m6_sha=$(sha256sum "$board/control_profile.json" | cut -d' ' -f1)
    grep -Fq "\"t5_profile_sha256\": \"$control_sha\"" "$board/group_profile.json"
    grep -Fq "\"group_profile_sha256\": \"$group_sha\"" "$board/control_profile.json"
    for header in "${board_inputs[@]}"; do
        grep -Fq "ASR_BTT19_GROUP_PROFILE_SHA256 \"$group_sha\"" "$header"
    done
else
    m6_sha=$control_sha
fi
grep -Fq "ASR_M6_PROFILE_SHA256 \"$m6_sha\"" "$m6/asr_m6_control_generated.h" || {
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
       "${board_inputs[@]}" \
       "$vectors/asr_projection_full_replay_vectors_generated.h" \
       "$out/"
printf 'obj-m := asr_projection_exec.o\nccflags-y += -I$(src)\n' > "$out/Makefile"
if [[ -n $kbuild_mode ]]; then
    printf 'ccflags-y += %s\n' "$kbuild_mode" >> "$out/Makefile"
fi
{
    printf 'command: make -C %q O=%q ARCH=arm CROSS_COMPILE=%q M=%q W=1 %q\n' "$src" "$obj" "$CROSS_COMPILE" "$out" "$target"
    make -C "$src" O="$obj" ARCH=arm CROSS_COMPILE="$CROSS_COMPILE" M="$out" W=1 "$target"
} 2>&1 | tee "$out/kbuild.log"
sha256sum "$out/$artifact" | tee "$out/build_hashes.sha256"
printf 'kernel_source=%s\nkernel_output=%s\nprovider_sha256=%s\ncontrol_profile_sha256=%s\n' \
    "$src" "$obj" "$actual" "$m6_sha" > "$out/build_identity.txt"
if [[ -n $kbuild_mode ]]; then
    printf 'source_t5_control_profile_sha256=%s\ngroup_profile_sha256=%s\n' \
        "$control_sha" "$group_sha" >> "$out/build_identity.txt"
fi
