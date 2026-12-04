#!/usr/bin/env bash
# External module only against the existing private pinned Linux build.
set -euo pipefail
unset MAKEFLAGS MFLAGS GNUMAKEFLAGS KBUILD_OUTPUT KBUILD_KCONFIG KCONFIG_CONFIG KCONFIG_ALLCONFIG
scratch=$(pwd -P)
private=/home/ubuntu/asr-ffn3-builtin-ram-linux-02/review
src=$private/linux
out=$private/out
project=/home/ubuntu/navigator-sd-firstboot-r2/navigator-linux
sdk=$project/build/tmp/work/zynq_generic_7z020-amd-linux-gnueabi/linux-xlnx/6.12.40+git+v2025.2/recipe-sysroot-native/usr/bin/arm-amd-linux-gnueabi/arm-amd-linux-gnueabi-
mod=$scratch/tests/dma/board/w0_resource_observer
mkdir evidence
verify_pinned() {
    sha256sum -c <<EOF
a2cdfe0daec6e61832838f328c70ea1e4ece276c0bf61347b98e50b98f804bd8  $out/.config
cb728f7ed5889b3abdd99822c5085e7562219f556d0b195f9fe4529885f02779  $out/vmlinux
8c32ac1a8d4fea42bcff0e81152853803222ee8bb3a04e9918d480b1eb3bec59  $out/arch/arm/boot/zImage
EOF
}
verify_pinned | tee evidence/kernel.before
revision=31626ef92ff11f9d3dee01926720572666fcc65a
repo=$project/build/tmp/work-shared/zynq-generic-7z020/kernel-source
test "$(git -C "$repo" rev-parse "$revision^{tree}")" = 607884f247b13d53e06d949b32a32afccd4a4c49
test "$src" -ef "$out/source"
for path in Makefile scripts/Makefile.modpost include/linux/irq.h drivers/of/of_reserved_mem.c; do
    git -C "$repo" show "$revision:$path" | cmp - "$src/$path"
done
printf '%s\n' "$revision" > evidence/source-revision.txt
test "$(cat "$out/include/config/kernel.release")" = 6.12.40-xilinx-g31626ef92ff1
test -s "$out/include/generated/autoconf.h"
test -s "$out/vmlinux.symvers"
test -s "$out/Module.symvers"
test -x "${sdk}gcc"
sha256sum "$out/include/generated/autoconf.h" "$out/vmlinux.symvers" "$out/Module.symvers" > evidence/kernel.interfaces
"${sdk}gcc" --version | sed -n '1p' | tee evidence/compiler.txt
# The prepared output inherited a stock Module.symvers. Stage only the external
# module interface and supply the exact linked vmlinux export table in scratch.
kbuild=$scratch/kbuild
mkdir -p "$kbuild/arch/arm/include"
cp -a "$out/.config" "$out/include" "$out/scripts" "$kbuild/"
cp -a "$out/arch/arm/include/generated" "$kbuild/arch/arm/include/"
cp "$out/vmlinux.symvers" "$kbuild/Module.symvers"
cmp "$out/vmlinux.symvers" "$kbuild/Module.symvers"
timeout 90s make -C "$src" O="$kbuild" ARCH=arm CROSS_COMPILE="$sdk" M="$mod" \
    W=1 -j2 modules 2>&1 | tee evidence/modpost.log
cmp "$out/vmlinux.symvers" "$kbuild/Module.symvers"
if grep -Eiq '(^|[[:space:]])(warning|error):' evidence/modpost.log; then
    echo 'BLOCKED: compiler or MODPOST diagnostics' >&2
    exit 1
fi
verify_pinned | tee evidence/kernel.after
sha256sum -c evidence/kernel.interfaces
cp "$mod/w0_resource_observer.ko" evidence/
"${sdk}readelf" -hSWp .modinfo evidence/w0_resource_observer.ko > evidence/observer.readelf
"${sdk}objcopy" --dump-section "__versions=$scratch/versions.bin" evidence/w0_resource_observer.ko "$scratch/observer-copy.ko"
python3 - "$out/vmlinux.symvers" <<'PY' > evidence/observer.crcs
from pathlib import Path
import struct
import sys

raw = Path('versions.bin').read_bytes()
exports = {row[1]: int(row[0], 16) for line in Path(sys.argv[1]).read_text().splitlines() if (row := line.split())}
if not raw or len(raw) % 64:
    raise SystemExit('invalid ARM32 module __versions section')
names = set()
for crc, raw_name in struct.iter_unpack('<I60s', raw):
    name = raw_name.split(b'\0', 1)[0].decode('ascii')
    if name in names or exports.get(name) != crc:
        raise SystemExit(f'CRC does not match the private linked vmlinux export: {name}')
    names.add(name)
    print(f'{crc:08x} {name}')
if not {'module_layout', 'irq_of_parse_and_map', 'of_reserved_mem_lookup', 'clk_get_rate'} <= names:
    raise SystemExit('expected observer dependencies missing')
PY
grep -q '6.12.40-xilinx-g31626ef92ff1.*SMP.*modversions.*ARMv7' evidence/observer.readelf
printf '%s\n' COMPLETE > evidence/COMPLETE
(cd evidence && sha256sum -- * > SHA256SUMS)
