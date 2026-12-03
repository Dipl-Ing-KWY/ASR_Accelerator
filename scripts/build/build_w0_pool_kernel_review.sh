#!/usr/bin/env bash
# Offline, private zImage build and ELF evidence export. No boot image assembly.
set -euo pipefail

usage() {
    printf 'Usage: %s [--preflight] PINNED_LINUX_SOURCE NEW_PERSISTENT_OUTPUT\n' "$0" >&2
    exit 2
}

die() {
    printf 'BLOCKED: %s\n' "$*" >&2
    exit 1
}

preflight=0
if [[ ${1:-} == --preflight ]]; then
    preflight=1
    shift
fi
[[ $# == 2 ]] || usage

root=$(cd "$(dirname "$0")/../.." && pwd -P)
rev=31626ef92ff11f9d3dee01926720572666fcc65a
expected_seed=452d1b0dcd7a7006973ac562b408534dbb8fc955671cfc715c5b51045ef17bd4
archive="$root/reports/P7-001/20261202-v05-03-kbuild/raw/navigator-kernel.config.gz"
config_tool="$root/scripts/build/prepare_w0_pool_config.py"
kit="$root/tests/dma/board/w0_static_audit"
cross=${CROSS_COMPILE:-}
jobs=${JOBS:-4}
src=$(realpath -e -- "$1") || die "Linux source is unavailable"
out=$(realpath -m -- "$2") || die "cannot resolve output path"
[[ ! -e $2 && ! -L $2 && ! -e $out ]] || die "output must be new"
[[ -d $(dirname "$out") ]] || die "output parent must already exist"
for temporary in /tmp /var/tmp /dev/shm /run; do
    temporary=$(realpath -m -- "$temporary")
    [[ $out != "$temporary" && $out != "$temporary/"* ]] ||
        die "use a persistent output path outside temporary directories"
done
[[ $out != "$src" && $out != "$src/"* ]] || die "output must be outside the Linux input tree"
[[ $jobs =~ ^[1-9][0-9]*$ ]] || die "JOBS must be a positive integer"
[[ -n $cross ]] || die "source the original ARM SDK and set CROSS_COMPILE"
[[ -d $src && $(git -C "$src" rev-parse HEAD 2>/dev/null) == "$rev" ]] ||
    die "Linux source HEAD must be $rev"
[[ $(git -C "$src" rev-parse --show-prefix) == "" ]] ||
    die "Linux source must be a checkout root"
[[ -r $archive && -r $config_tool ]] || die "config recipe inputs are missing"
for tool in git python3 make tar tee sha256sum date find sort xargs \
            "${cross}gcc" "${cross}ld" "${cross}readelf" "${cross}nm" "${cross}objdump"; do
    command -v "$tool" >/dev/null || die "required tool not found: $tool"
done
[[ $("${cross}gcc" -dumpfullversion) == 13.4.0 ]] || die "expected ARM GCC 13.4.0"
[[ $("${cross}gcc" -dumpmachine) == arm-amd-linux-gnueabi ]] ||
    die "expected GCC target arm-amd-linux-gnueabi"

printf 'Linux %s, ARCH=arm, GCC 13.4.0 (arm-amd-linux-gnueabi)\nOutput %s\n' "$rev" "$out"
if ((preflight)); then
    printf 'PASS preflight, no files created and no build run\n'
    exit 0
fi

mkdir -- "$out"
mkdir -- "$out/src" "$out/obj" "$out/evidence"
tree="$out/src"
obj="$out/obj"
evidence="$out/evidence"
# Archive the commit rather than copying the input working tree.
git -C "$src" archive "$rev" | tar -xf - -C "$tree"
cp -- "$kit/owner.c" "$tree/drivers/misc/w0_static_audit.c"
cp -- "$kit/clock_witness.c" "$tree/drivers/misc/w0_static_clock.c"
cp -- "$root/ps/driver/asr_w0_clock.h" "$root/ps/driver/asr_w0_clock_linux.h" "$tree/drivers/misc/"
printf '%s\n' 'obj-y += w0_static_audit.o' 'obj-y += w0_static_clock.o' >> "$tree/drivers/misc/Makefile"
(
    cd "$root"
    sha256sum scripts/build/build_w0_pool_kernel_review.sh scripts/build/prepare_w0_pool_config.py \
        reports/P7-001/20261202-v05-03-kbuild/raw/navigator-kernel.config.gz \
        tests/dma/board/w0_static_audit/{owner,clock_witness}.c \
        ps/driver/asr_w0_clock{,_linux}.h
) > "$evidence/recipe-inputs.sha256"
sha256sum "$tree/drivers/misc/Makefile" "$tree"/drivers/misc/{w0_static_audit.c,w0_static_clock.c,asr_w0_clock.h,asr_w0_clock_linux.h} \
    > "$evidence/staged-audit-sources.sha256"

# Keep caller output/config selectors out of the private build.
unset MAKEFLAGS MFLAGS GNUMAKEFLAGS KBUILD_OUTPUT KBUILD_KCONFIG KCONFIG_CONFIG KCONFIG_ALLCONFIG
export LC_ALL=C TZ=UTC
epoch=$(git -C "$src" show -s --format=%ct "$rev")
tree_id=$(git -C "$src" rev-parse "$rev^{tree}")
export SOURCE_DATE_EPOCH="$epoch"
export KBUILD_BUILD_TIMESTAMP="$(date -u -d "@$epoch" '+%a %b %d %T UTC %Y')"
export KBUILD_BUILD_USER=w0-review KBUILD_BUILD_HOST=offline KBUILD_BUILD_VERSION=1
{
    printf 'linux_revision=%s\nlinux_tree=%s\narch=arm\nsource_date_epoch=%s\nkbuild_timestamp=%s\njobs=%s\n' \
        "$rev" "$tree_id" "$epoch" "$KBUILD_BUILD_TIMESTAMP" "$jobs"
    for tool in gcc ld readelf nm objdump; do
        printf '\n%s\n' "$(command -v "${cross}$tool")"
        "${cross}$tool" --version
    done
    make --version
    python3 --version
} > "$evidence/toolchain.txt" 2>&1

seed="$evidence/maintenance.config.seed"
python3 "$config_tool" seed "$archive" "$seed" | tee "$evidence/config-seed.digest"
printf '%s  %s\n' "$expected_seed" "$seed" | sha256sum -c -
cp -- "$seed" "$obj/.config"
# Preserve the pinned seed separately from the explicit RAM-only overrides.
bash "$tree/scripts/config" --file "$obj/.config" --disable MMC --disable MTD
cp -- "$obj/.config" "$evidence/maintenance.config.no-media-input"
make_args=(-C "$tree" "O=$obj" ARCH=arm "CROSS_COMPILE=$cross" "KCONFIG_CONFIG=$obj/.config")
make "${make_args[@]}" olddefconfig 2>&1 | tee "$evidence/olddefconfig.log"
python3 "$config_tool" check "$obj/.config" | tee "$evidence/resolved-config.digest"
if grep -Eq '^CONFIG_(MMC|MTD)=[ym]$' "$obj/.config"; then
    die "MMC and MTD must remain disabled in the RAM-only config"
fi
for setting in 'CONFIG_BLK_DEV_INITRD=y' 'CONFIG_INITRAMFS_SOURCE=""' 'CONFIG_EXTRA_FIRMWARE=""'; do
    grep -Fxq "$setting" "$obj/.config" || die "expected $setting in the RAM-only config"
done
cp -- "$obj/.config" "$evidence/maintenance.config.resolved"
make "${make_args[@]}" V=1 -j"$jobs" zImage 2>&1 | tee "$evidence/build.log"
cmp -- "$obj/.config" "$evidence/maintenance.config.resolved" ||
    die "Kbuild changed the validated config"

boot="$obj/arch/arm/boot"
compressed="$boot/compressed"
cp -- "$obj/vmlinux" "$obj/System.map" "$boot/Image" "$boot/zImage" "$evidence/"
cp -- "$obj/arch/arm/kernel/vmlinux.lds" "$evidence/vmlinux.lds"
cp -- "$compressed/vmlinux" "$evidence/zImage-wrapper.elf"
cp -- "$compressed/vmlinux.lds" "$evidence/zImage-wrapper.lds"
for elf in vmlinux zImage-wrapper.elf; do
    "${cross}readelf" -W -h -l -S -s -r "$evidence/$elf" > "$evidence/$elf.readelf.txt"
    grep -Eq '^[[:space:]]*Machine:[[:space:]]*ARM[[:space:]]*$' "$evidence/$elf.readelf.txt" ||
        die "$elf is not an ARM ELF"
    "${cross}nm" -n -S "$evidence/$elf" > "$evidence/$elf.nm.txt"
done
grep -Eq ' [tT] w0_static_audit$' "$evidence/vmlinux.nm.txt"
grep -Eq ' [tT] w0_static_clock_audit$' "$evidence/vmlinux.nm.txt"
"${cross}objdump" -d -r -w "$evidence/zImage-wrapper.elf" > "$evidence/zImage-wrapper.disassembly.txt"
wc -c "$evidence/Image" "$evidence/zImage" "$evidence/zImage-wrapper.elf" > "$evidence/image-sizes.txt"
(
    cd "$tree"
    sha256sum arch/arm/boot/compressed/{Makefile,head.S,misc.c,vmlinux.lds.S} \
        arch/arm/kernel/{head.S,vmlinux.lds.S} arch/arm/boot/Makefile arch/arm/Makefile \
        scripts/{config,link-vmlinux.sh}
) > "$evidence/layout-sources.sha256"
cat > "$evidence/SCOPE.txt" <<'EOF'
REVIEW_ONLY
Kernel and wrapper evidence from an offline private build.
U-Boot, FIT, XSA/HWH, effective DT and runtime placement are separate inputs.
No replacement boot has been witnessed. No allocator admission or DDR placement.
EOF
(
    cd "$evidence"
    find . -maxdepth 1 -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS
    sha256sum -c SHA256SUMS
)
printf 'REVIEW_ONLY evidence verified\n' > "$out/COMPLETE"
printf 'Offline evidence saved in %s\n' "$evidence"
