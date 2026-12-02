#!/usr/bin/env bash
# Build a bounded ARM32 full-projection replay diagnostic; no production UAPI.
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
firmware=$(sed -n 's/^#define ASR_P4_FULL_REPLAY_FW_NAME "asr\/\([^"]*\)"$/\1/p' \
    "$vectors/asr_projection_full_replay_vectors_generated.h")
case "$firmware" in
    p4_005_projection_full_replay_v1.bin)
        validation=("$vectors/p1_006_validation.json" "$vectors/p1_006_validation.log") ;;
    navigator_16x16_projection_full_replay_v1.bin)
        validation=("$vectors/software_result.json")
        validation_sha=$(sha256sum "${validation[0]}" | cut -d' ' -f1)
        grep -Fq "#define ASR_P4_FULL_REPLAY_VALIDATION_SHA256 \"$validation_sha\"" \
            "$vectors/asr_projection_full_replay_vectors_generated.h" || {
            echo "vector table is not bound to the supplied P4-006 validation" >&2; exit 2;
        } ;;
    navigator_t5_projection_full_replay_v1.bin)
        validation=("$vectors/t5-oracle-ledger.json")
        validation_sha=$(sha256sum "${validation[0]}" | cut -d' ' -f1)
        grep -Fq "#define ASR_P4_FULL_REPLAY_VALIDATION_SHA256 \"$validation_sha\"" \
            "$vectors/asr_projection_full_replay_vectors_generated.h" || {
            echo "T5 work rows do not match the frozen independent ledger" >&2; exit 2;
        }
        firmware_sha=$(sha256sum "$vectors/$firmware" | cut -d' ' -f1)
        grep -Fq "#define ASR_P4_FULL_REPLAY_FW_SHA256 \"$firmware_sha\"" \
            "$vectors/asr_projection_full_replay_vectors_generated.h" || {
            echo "T5 firmware differs from the generated rows" >&2; exit 2;
        } ;;
    *) echo "unexpected generated firmware name: $firmware" >&2; exit 2 ;;
esac
for file in "$src/Makefile" "$src/drivers/dma/xilinx/xilinx_dma.c" \
            "$obj/.config" "$obj/Module.symvers" "$obj/include/generated/autoconf.h" \
            "$m6/asr_m6_control_generated.h" "$board/asr_m6_joint_board_generated.h" \
            "$vectors/asr_projection_full_replay_vectors_generated.h" \
            "$vectors/$firmware" \
            "$vectors/out_aggregate_expected.bin" "$vectors/ffn3_aggregate_expected.bin" \
            "$vectors/projection_full_replay_vectors.json" \
            "${validation[@]}" "$vectors/control_profile.json"; do
    [[ -s $file ]] || { echo "missing input: $file" >&2; exit 2; }
done
expected=62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b
actual=$(sha256sum "$src/drivers/dma/xilinx/xilinx_dma.c" | cut -d' ' -f1)
[[ $actual == "$expected" ]] || { echo "unexpected xilinx_dma.c SHA-256: $actual" >&2; exit 2; }
sha_source="$src/lib/crypto/sha256.c"
expected_sha=09ad1c8a9821eb3f620867c350765943e5b3f97d34f5e1c073dea7e9e2e0ad9c
actual_sha=$(sha256sum "$sha_source" | cut -d' ' -f1)
[[ $actual_sha == "$expected_sha" ]] || { echo "unexpected kernel sha256.c SHA-256: $actual_sha" >&2; exit 2; }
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
mkdir -p "$out/firmware/lib/firmware/asr"
cp -- "$repo/ps/driver/asr_projection_full_replay.c" \
       "$repo/ps/driver/asr_m6_joint_probe.c" \
       "$m6/asr_m6_control_generated.h" \
       "$board/asr_m6_joint_board_generated.h" \
       "$vectors/asr_projection_full_replay_vectors_generated.h" \
       "$vectors/control_profile.json" \
       "$out/"
cp -- "$vectors/$firmware" "$out/firmware/lib/firmware/asr/$firmware"
cp -- "$vectors/out_aggregate_expected.bin" "$vectors/ffn3_aggregate_expected.bin" \
       "$vectors/projection_full_replay_vectors.json" \
       "${validation[@]}" "$out/"
python3 - "$sha_source" "$out/asr_projection_full_replay_sha256.c" <<'PY'
from pathlib import Path
import re
import sys

source = Path(sys.argv[1]).read_text(encoding="utf-8")
for old, new in (
    ("sha256_update", "asr_p4_full_replay_sha256_update"),
    ("sha256_final", "asr_p4_full_replay_sha256_final"),
    ("sha224_final", "asr_p4_full_replay_sha224_final"),
    ("sha256", "asr_p4_full_replay_sha256"),
):
    source = re.sub(r"\b" + old + r"\b", new, source)
source = re.sub(r"^EXPORT_SYMBOL\(asr_p4_full_replay_[^\n]+\n", "", source, flags=re.M)
source = source.replace("#include <linux/module.h>\n", "")
source = re.sub(r"^MODULE_DESCRIPTION\([^\n]+\n", "", source, flags=re.M)
source = re.sub(r"^MODULE_LICENSE\([^\n]+\n", "", source, flags=re.M)
prototypes = (
    "void asr_p4_full_replay_sha256_update(struct sha256_state *, const u8 *, unsigned int);\n"
    "void asr_p4_full_replay_sha256_final(struct sha256_state *, u8 *);\n"
    "void asr_p4_full_replay_sha224_final(struct sha256_state *, u8 *);\n"
)
source = source.replace("#include <crypto/sha256_base.h>\n", "#include <crypto/sha256_base.h>\n" + prototypes)
source = "/* Private SHA-256 derived from pinned kernel lib/crypto/sha256.c. */\n" + source
Path(sys.argv[2]).write_text(source, encoding="utf-8", newline="\n")
PY
generated_sha=$(sha256sum "$out/asr_projection_full_replay_sha256.c" | cut -d' ' -f1)
printf 'source=lib/crypto/sha256.c\nsource_sha256=%s\ntransformed_source_sha256=%s\ntransformation=prefix_sha_symbols_remove_EXPORT_SYMBOL_and_module_metadata\n' \
    "$actual_sha" "$generated_sha" > "$out/sha256_impl_identity.txt"
printf 'private_sha256_source=%s\n' "$generated_sha"
printf 'obj-m := asr_projection_full_replay.o\n' > "$out/Makefile"
{
    printf 'command: make -C %q O=%q ARCH=arm CROSS_COMPILE=%q M=%q W=1 modules\n' "$src" "$obj" "$CROSS_COMPILE" "$out"
    make -C "$src" O="$obj" ARCH=arm CROSS_COMPILE="$CROSS_COMPILE" M="$out" W=1 modules
} 2>&1 | tee "$out/kbuild.log"
sha256sum "$out/asr_projection_full_replay.ko" \
    "$out/firmware/lib/firmware/asr/$firmware" \
    "$out/out_aggregate_expected.bin" "$out/ffn3_aggregate_expected.bin" \
    | tee "$out/build_hashes.sha256"
printf 'kernel_source=%s\nkernel_output=%s\nprovider_sha256=%s\ncontrol_profile_sha256=%s\n' \
    "$src" "$obj" "$actual" "$control_sha" > "$out/build_identity.txt"
