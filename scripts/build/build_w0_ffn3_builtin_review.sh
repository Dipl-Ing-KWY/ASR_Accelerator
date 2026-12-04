#!/usr/bin/env bash
# Build the opt-in FFN3 owner as built-in code against the pinned Linux source
# and the unchanged board config. This is compile/link evidence only: it does
# not qualify platform identity, resources, boot, or runtime admission.
set -Eeuo pipefail
IFS=$'\n\t'
unset MAKEFLAGS MFLAGS GNUMAKEFLAGS KBUILD_OUTPUT KBUILD_KCONFIG KCONFIG_CONFIG KCONFIG_ALLCONFIG
export LC_ALL=C TZ=UTC KBUILD_BUILD_USER=asr-review KBUILD_BUILD_HOST=offline KBUILD_BUILD_VERSION=1

readonly PINNED_REV=31626ef92ff11f9d3dee01926720572666fcc65a
readonly PINNED_TREE=607884f247b13d53e06d949b32a32afccd4a4c49
readonly CONFIG_SHA256=486ed2baa718eca6aa3ed18e50c7ec1fbe84956615f3b6592d55ad5429bd9486
readonly SYMVERS_SHA256=5ecd00489905f2c56a59cfa9ed4ee1b97ee5928b157de9a6d3b9be1e45b4ee96

usage() {
    cat <<'EOF'
Usage: build_w0_ffn3_builtin_review.sh \
  --kernel-git DIR --config-gz FILE --repo-root DIR --output DIR \
  --cross-compile PREFIX [--jobs 1|2]

Builds only vmlinux in a fresh private output directory. The source is made
from the pinned git archive; the supplied compressed board config is verified
against its pinned uncompressed SHA-256, copied unchanged, and checked after
olddefconfig. No kernel image, module, DTB, FIT, or deployment is produced.
EOF
}

die() { printf 'ERROR: %s\n' "$*" >&2; exit 2; }
log() { printf '[ffn3-kbuild] %s\n' "$*"; }

kernel_git= config_gz= repo_root= output= cross_compile= jobs=2
while (($#)); do
    case "$1" in
        --kernel-git) (($# >= 2)) || die 'missing --kernel-git value'; kernel_git=$2; shift 2 ;;
        --config-gz) (($# >= 2)) || die 'missing --config-gz value'; config_gz=$2; shift 2 ;;
        --repo-root) (($# >= 2)) || die 'missing --repo-root value'; repo_root=$2; shift 2 ;;
        --output) (($# >= 2)) || die 'missing --output value'; output=$2; shift 2 ;;
        --cross-compile) (($# >= 2)) || die 'missing --cross-compile value'; cross_compile=$2; shift 2 ;;
        --jobs) (($# >= 2)) || die 'missing --jobs value'; jobs=$2; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) die "unknown argument: $1" ;;
    esac
done

[[ -n $kernel_git && -n $config_gz && -n $repo_root && -n $output && -n $cross_compile ]] || { usage >&2; exit 2; }
[[ $jobs =~ ^[12]$ ]] || die "jobs must be 1 or 2 (requested: $jobs)"
[[ -d $kernel_git/.git ]] || die "kernel source must be a git checkout: $kernel_git"
[[ -f $config_gz ]] || die "missing board config archive: $config_gz"
[[ -d $repo_root/ps/driver ]] || die "missing repository ps/driver: $repo_root"
[[ -d $repo_root/ps/include ]] || die "missing repository ps/include: $repo_root"
[[ ! -e $output ]] || die "output already exists; use a fresh private path: $output"

actual_rev=$(git -C "$kernel_git" rev-parse HEAD)
actual_tree=$(git -C "$kernel_git" rev-parse 'HEAD^{tree}')
[[ $actual_rev == "$PINNED_REV" ]] || die "kernel revision mismatch: $actual_rev"
[[ $actual_tree == "$PINNED_TREE" ]] || die "kernel tree mismatch: $actual_tree"
export SOURCE_DATE_EPOCH=$(git -C "$kernel_git" show -s --format=%ct "$PINNED_REV")
export KBUILD_BUILD_TIMESTAMP="$(date -u -d "@$SOURCE_DATE_EPOCH" '+%a %b %d %T UTC %Y')"
gcc_tool="${cross_compile}gcc"
command -v "$gcc_tool" >/dev/null 2>&1 || die "missing ARM compiler: $gcc_tool"
gcc_version=$("$gcc_tool" -dumpfullversion -dumpversion)
gcc_target=$("$gcc_tool" -dumpmachine)
[[ $gcc_version == 13.4.0 ]] || die "expected ARM GCC 13.4.0, found $gcc_version"
[[ $gcc_target == arm-amd-linux-gnueabi ]] || die "unexpected ARM GCC target: $gcc_target"

mkdir -p "$(dirname "$output")"
mkdir "$output"
output=$(cd "$output" && pwd -P)
repo_root=$(cd "$repo_root" && pwd -P)
kernel_git=$(cd "$kernel_git" && pwd -P)
config_gz=$(cd "$(dirname "$config_gz")" && printf '%s/%s\n' "$PWD" "$(basename "$config_gz")")

readonly source_dir="$output/linux"
readonly build_dir="$output/out"
readonly evidence_dir="$output/evidence"
mkdir -p "$source_dir" "$build_dir" "$evidence_dir"

prepared=${ASR_W0_PREPARED:-}
if [[ -n $prepared ]]; then
    test -f "$prepared/include/generated/autoconf.h" &&
        test -f "$prepared/.config" && test -f "$prepared/Module.symvers" ||
        die 'prepared directory lacks generated config or target symbol table'
    printf '%s  %s\n' "$CONFIG_SHA256" "$prepared/.config" \
        "$SYMVERS_SHA256" "$prepared/Module.symvers" | sha256sum -c -
    # Do not let Kbuild write through links into the source build.
    if [[ -n $(find "$prepared" -mindepth 1 -type l ! -path "$prepared/source" -print -quit) ]]; then
        die 'prepared directory has additional symlinks; use a clean private output'
    fi
    tar -C "$prepared" --exclude=./source --exclude=./Makefile --exclude=./vmlinux \
        --exclude=./System.map --exclude=./arch/arm/boot -cf - . |
        tar -C "$build_dir" -xf -
fi

log "exporting pinned source $PINNED_REV"
git -C "$kernel_git" archive "$PINNED_REV" | tar -x -C "$source_dir"

log 'verifying and installing unchanged board config'
gzip -cd "$config_gz" > "$evidence_dir/board.config"
config_hash=$(sha256sum "$evidence_dir/board.config" | awk '{print $1}')
[[ $config_hash == "$CONFIG_SHA256" ]] || die "board config SHA-256 mismatch: $config_hash"
cp "$evidence_dir/board.config" "$build_dir/.config"
cp "$build_dir/.config" "$evidence_dir/config.before"

log 'staging the actual repository owner sources, without changing defaults'
readonly stage_dir="$source_dir/drivers/misc/asr_w0_ffn3_review"
mkdir -p "$stage_dir"
cp -a "$repo_root/ps" "$stage_dir/ps"
[[ -f $stage_dir/ps/driver/Makefile ]] || die 'staged driver Makefile missing'
(
    cd "$stage_dir/ps"
    find driver include -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum
) > "$evidence_dir/repo-inputs.sha256"
sha256sum "$evidence_dir/repo-inputs.sha256" > "$evidence_dir/repo-inputs.manifest.sha256"

# Include the real driver Kbuild fragment as a subdirectory. Any obj-m entries
# in it remain inert for vmlinux. The Makefile is not rewritten: review code
# must keep its own built-in-only and default-off guards.
printf '\n# Local FFN3 built-in compile review (private source copy)\nobj-y += asr_w0_ffn3_review/ps/driver/\n' \
    >> "$source_dir/drivers/misc/Makefile"
printf '\n# Local FFN3 source headers (private source copy)\nccflags-y += -I$(srctree)/drivers/misc/asr_w0_ffn3_review/ps/include\n' \
    >> "$stage_dir/ps/driver/Makefile"

log 'resolving board config with olddefconfig'
make -C "$source_dir" O="$build_dir" ARCH=arm CROSS_COMPILE="$cross_compile" \
    LOCALVERSION="-g${PINNED_REV:0:12}" ASR_W0_LINUX=1 ASR_W0_ATTEST_DIR= \
    olddefconfig 2>&1 | tee "$evidence_dir/olddefconfig.log"

# Compare active settings and explicit unset settings, ignoring comments and
# ordering. This intentionally rejects olddefconfig drift, including new
# defaults, rather than silently accepting a different board kernel.
normalize_config() {
    sed -n -E '/^CONFIG_[A-Za-z0-9_]+=/{p}; /^# CONFIG_[A-Za-z0-9_]+ is not set$/{p}' "$1" | LC_ALL=C sort
}
normalize_config "$evidence_dir/config.before" > "$evidence_dir/config.before.semantic"
normalize_config "$build_dir/.config" > "$evidence_dir/config.after.semantic"
if ! diff -u "$evidence_dir/config.before.semantic" "$evidence_dir/config.after.semantic" > "$evidence_dir/config.semantic.diff"; then
    die "olddefconfig changed board config semantics; see $evidence_dir/config.semantic.diff"
fi
cp "$build_dir/.config" "$evidence_dir/config.resolved"
resolved_hash=$(sha256sum "$build_dir/.config" | awk '{print $1}')
grep -E '^(CONFIG_(MODULES|OF_OVERLAY|OF_RESERVED_MEM|DMA_DECLARE_COHERENT|IOMMU_SUPPORT|OF_IRQ|OF_ADDRESS)=|# CONFIG_(MODULES|OF_OVERLAY|OF_RESERVED_MEM|DMA_DECLARE_COHERENT|IOMMU_SUPPORT|OF_IRQ|OF_ADDRESS) is not set$)' \
    "$build_dir/.config" | LC_ALL=C sort > "$evidence_dir/baseline-guards.config"
grep -qx 'CONFIG_MODULES=y' "$evidence_dir/baseline-guards.config" || die 'board baseline must retain CONFIG_MODULES=y'
grep -qx 'CONFIG_OF_OVERLAY=y' "$evidence_dir/baseline-guards.config" || die 'board baseline must retain CONFIG_OF_OVERLAY=y'

# Fail if the board config or this source has already opted into the owner.
# This task produces compile/link evidence only; admission must stay disabled.
if grep -Eq '^CONFIG_ASR_W0_FFN3(=y|=m)$' "$build_dir/.config"; then
    die 'board config unexpectedly enables ASR_W0_FFN3'
fi
if ! grep -Eq '^# CONFIG_ASR_W0_FFN3 is not set$|^CONFIG_ASR_W0_FFN3=n$' "$build_dir/.config"; then
    log 'CONFIG_ASR_W0_FFN3 is absent; source-level opt-in guard must remain default-off'
fi

release=$(make -s -C "$source_dir" O="$build_dir" ARCH=arm CROSS_COMPILE="$cross_compile" \
    LOCALVERSION="-g${PINNED_REV:0:12}" ASR_W0_LINUX=1 ASR_W0_ATTEST_DIR= kernelrelease)
printf '%s\n' "$release" > "$evidence_dir/kernelrelease.txt"
[[ $release == 6.12.40-xilinx-g31626ef92ff1 ]] || die "unexpected kernelrelease: $release"

sed -n '/^static int gic_irq_get_irqchip_state(/,/^}/p' "$source_dir/drivers/irqchip/irq-gic.c" \
    > "$evidence_dir/pinned-gic-state.c.txt"
driver=drivers/misc/asr_w0_ffn3_review/ps/driver
make -C "$source_dir" O="$build_dir" ARCH=arm CROSS_COMPILE="$cross_compile" \
    LOCALVERSION="-g${PINNED_REV:0:12}" ASR_W0_LINUX=1 ASR_W0_ATTEST_DIR= -j"$jobs" \
    "$driver/asr_matrix_w0_linux_owner.o" "$driver/asr_w0_ffn3_linux.o" \
    2>&1 | tee "$evidence_dir/owner-compile.log"

log "building vmlinux only, jobs=$jobs"
make -C "$source_dir" O="$build_dir" ARCH=arm CROSS_COMPILE="$cross_compile" \
    LOCALVERSION="-g${PINNED_REV:0:12}" ASR_W0_LINUX=1 ASR_W0_ATTEST_DIR= \
    -j"$jobs" vmlinux 2>&1 | tee "$evidence_dir/vmlinux.log"

[[ -s $build_dir/vmlinux ]] || die 'vmlinux was not produced'
cmp "$build_dir/.config" "$evidence_dir/config.resolved" || die 'config changed during the link'
readelf_tool="${cross_compile}readelf"
"$readelf_tool" -hW "$build_dir/vmlinux" > "$evidence_dir/vmlinux.header"
grep -Eq 'Machine:[[:space:]]+ARM[[:space:]]*$' "$evidence_dir/vmlinux.header" ||
    die 'linked vmlinux is not ARM'
bash "$source_dir/scripts/extract-ikconfig" "$build_dir/vmlinux" > "$evidence_dir/embedded.config"
cmp "$evidence_dir/embedded.config" "$build_dir/.config" || die 'embedded config differs from Kbuild input'
cp "$build_dir/include/generated/autoconf.h" "$evidence_dir/autoconf.h"
nm_tool="${cross_compile}nm"
command -v "$nm_tool" >/dev/null 2>&1 || die "missing target nm: $nm_tool"
"$nm_tool" -n "$build_dir/vmlinux" > "$evidence_dir/vmlinux.nm"
readonly required_symbols=(
    w0_boot_init
    w0_fops
    w0_ioctl
    asr_matrix_w0_linux_owner_init
    asr_matrix_w0_linux_owner_submit
    asr_matrix_w0_dispatch
    asr_matrix_w0_backing_provision
    asr_matrix_w0_regs_start_if_live
)
: > "$evidence_dir/owner.symbols"
[[ -s $build_dir/System.map ]] || die 'System.map missing; link/map evidence is required'
for symbol in "${required_symbols[@]}"; do
    if ! awk -v sym="$symbol" '$NF == sym { found=1 } END { exit !found }' "$evidence_dir/vmlinux.nm"; then
        die "required owner/frontend/core symbol was not linked: $symbol"
    fi
    awk -v sym="$symbol" '$NF == sym { found=1 } END { exit !found }' "$build_dir/System.map" ||
        die "required owner symbol absent from System.map: $symbol"
    awk -v sym="$symbol" '$NF == sym { print }' "$evidence_dir/vmlinux.nm" >> "$evidence_dir/owner.symbols"
done
cp "$build_dir/System.map" "$evidence_dir/System.map"
objdump_tool="${cross_compile}objdump"
"$objdump_tool" -d --disassemble=w0_boot_init "$build_dir/vmlinux" > "$evidence_dir/owner-init.dis"
"$objdump_tool" -d --disassemble=asr_matrix_w0_linux_overlays_enabled "$build_dir/vmlinux" \
    > "$evidence_dir/owner-overlay-guard.dis"

{
    printf 'source_revision=%s\nsource_tree=%s\n' "$actual_rev" "$actual_tree"
    printf 'board_config_sha256=%s\nresolved_config_sha256=%s\n' "$config_hash" "$resolved_hash"
    printf 'kernelrelease=%s\n' "$release"
    printf 'build_target=vmlinux\njobs=%s\n' "$jobs"
    printf 'prepared_input=%s\n' "$prepared"
    printf 'gcc=%s\ngcc_target=%s\n' "$gcc_version" "$gcc_target"
    printf 'ASR_W0_ATTEST_DIR=\n'
    printf 'repo_inputs_manifest_sha256=%s\n' "$(awk '{print $1}' "$evidence_dir/repo-inputs.manifest.sha256")"
    printf 'resolved_config_sha256=%s\n' "$resolved_hash"
    printf 'baseline_guards_sha256=%s\n' "$(sha256sum "$evidence_dir/baseline-guards.config" | awk '{print $1}')"
    printf 'vmlinux_sha256=%s\n' "$(sha256sum "$build_dir/vmlinux" | awk '{print $1}')"
    printf 'System.map_sha256=%s\n' "$(sha256sum "$evidence_dir/System.map" | awk '{print $1}')"
    printf 'owner_symbols_sha256=%s\n' "$(sha256sum "$evidence_dir/owner.symbols" | awk '{print $1}')"
    printf 'owner_symbols=%s\n' "$(wc -l < "$evidence_dir/owner.symbols" | tr -d ' ')"
    printf 'admission=not_enabled_by_runner\nboot_or_runtime=not_performed\n'
} > "$evidence_dir/manifest.txt"

log "PASS: built-in owner symbols linked; evidence=$evidence_dir"
log "vmlinux remains at $build_dir/vmlinux (not copied into evidence bundle)"
