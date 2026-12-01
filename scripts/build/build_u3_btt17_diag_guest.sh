#!/usr/bin/env bash
# ARM32 QEMU-guest build. Inputs are staged by build_u3_btt17_diag.ps1.
set -euo pipefail
if [[ $# != 1 || ! $1 =~ ^[a-z0-9-]+$ ]]; then
    echo "usage: $0 <run-id>" >&2
    exit 2
fi
run_id=$1
base="$HOME/navigator-sd-firstboot-r2/navigator-linux/build/tmp"
src="$base/work-shared/zynq-generic-7z020/kernel-source"
kernel="$base/work/zynq_generic_7z020-amd-linux-gnueabi/linux-xlnx/6.12.40+git+v2025.2"
obj="$kernel/linux-zynq_generic_7z020-standard-build"
cross="$kernel/recipe-sysroot-native/usr/bin/arm-amd-linux-gnueabi/arm-amd-linux-gnueabi-"
root="$HOME/p3-002-work/u3-btt17-$run_id"
in="$root/input"
out="$root/output"

for file in Makefile asr_u3_btt17_diag.c asr_m6_control_generated.h \
            asr_u3_btt17_board.h asr_projection_replay_vectors_generated.h \
            u3_btt17_group_v1.bin; do
    test -s "$in/$file" || { echo "missing staged input: $file" >&2; exit 2; }
done
test ! -e "$out" || { echo "output already exists: $out" >&2; exit 2; }
test "$(sha256sum "$src/drivers/dma/xilinx/xilinx_dma.c" | cut -d' ' -f1)" = \
     62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b
test "$(sha256sum "$src/lib/crypto/sha256.c" | cut -d' ' -f1)" = \
     09ad1c8a9821eb3f620867c350765943e5b3f97d34f5e1c073dea7e9e2e0ad9c
mkdir -p "$out/firmware/lib/firmware/asr"
cp -- "$in/"* "$out/"
cp -- "$in/u3_btt17_group_v1.bin" "$out/firmware/lib/firmware/asr/"
python3 - "$src/lib/crypto/sha256.c" "$out/asr_u3_replay_sha256.c" <<'PY'
from pathlib import Path
import re
import sys

source = Path(sys.argv[1]).read_text(encoding="utf-8")
for old, new in (
    ("sha256_update", "asr_p4_replay_sha256_update"),
    ("sha256_final", "asr_p4_replay_sha256_final"),
    ("sha224_final", "asr_p4_replay_sha224_final"),
    ("sha256", "asr_p4_replay_sha256"),
):
    source = re.sub(r"\b" + old + r"\b", new, source)
source = re.sub(r"^EXPORT_SYMBOL\(asr_p4_replay_[^\n]+\n", "", source, flags=re.M)
source = source.replace("#include <linux/module.h>\n", "")
source = re.sub(r"^MODULE_DESCRIPTION\([^\n]+\n", "", source, flags=re.M)
source = re.sub(r"^MODULE_LICENSE\([^\n]+\n", "", source, flags=re.M)
prototypes = (
    "void asr_p4_replay_sha256(const u8 *, unsigned int, u8 *);\n"
    "void asr_p4_replay_sha256_update(struct sha256_state *, const u8 *, unsigned int);\n"
    "void asr_p4_replay_sha256_final(struct sha256_state *, u8 *);\n"
    "void asr_p4_replay_sha224_final(struct sha256_state *, u8 *);\n"
)
source = source.replace("#include <crypto/sha256_base.h>\n", "#include <crypto/sha256_base.h>\n" + prototypes)
Path(sys.argv[2]).write_text(source, encoding="utf-8", newline="\n")
PY
cat > "$out/Makefile" <<'MK'
obj-m += asr_u3_btt17_diag_test.o
asr_u3_btt17_diag_test-y := asr_u3_btt17_diag.o asr_u3_replay_sha256.o
ccflags-y += -DASR_PROJECTION_REPLAY -DASR_U3_BTT17 -I$(src)
MK
cd "$out"
printf 'kernel_source=%s\nkernel_output=%s\ncross_compile=%s\n' "$src" "$obj" "$cross" > build_identity.txt
sha256sum asr_u3_btt17_diag.c asr_m6_control_generated.h asr_u3_btt17_board.h \
    asr_projection_replay_vectors_generated.h u3_btt17_group_v1.bin > input_hashes.sha256
make -C "$src" O="$obj" ARCH=arm CROSS_COMPILE="$cross" M="$out" W=1 modules 2>&1 | tee kbuild.log
sha256sum asr_u3_btt17_diag_test.ko firmware/lib/firmware/asr/u3_btt17_group_v1.bin | tee build_hashes.sha256
