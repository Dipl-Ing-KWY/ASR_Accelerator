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
  --cross-compile PREFIX [--jobs 1|2] [--ram-review --review-dtb FILE]

Builds in a fresh private output directory from the pinned source and stock
board config. The default mode links vmlinux only and requires an unchanged
resolved config. RAM review mode makes the CONFIG_OF_OVERLAY seed change,
accepts only the reviewed dependent removals, and exports the built-in ELF,
zImage, wrapper ELF/symbol map and hash-pinned disabled DTB. It creates no FIT
or deployment image. The default supplies no owner attestation.
A separately reviewed one-job link requires --owner-attestation FILE and
--owner-attestation-sha256 HASH with the exact one-job DTB.
EOF
}

die() { printf 'ERROR: %s\n' "$*" >&2; exit 2; }
log() { printf '[ffn3-kbuild] %s\n' "$*"; }

kernel_git= config_gz= repo_root= output= cross_compile= review_dtb= jobs=2
ram_review=0
attestation= approved_hash= private_attest_dir= owner_link=0
dtb_pin=cf909cc3e8f153fd7750df76b3f6e9158ae28260d638b6fa28d87a903fa0511a
while (($#)); do
    case "$1" in
        --kernel-git) (($# >= 2)) || die 'missing --kernel-git value'; kernel_git=$2; shift 2 ;;
        --config-gz) (($# >= 2)) || die 'missing --config-gz value'; config_gz=$2; shift 2 ;;
        --repo-root) (($# >= 2)) || die 'missing --repo-root value'; repo_root=$2; shift 2 ;;
        --output) (($# >= 2)) || die 'missing --output value'; output=$2; shift 2 ;;
        --cross-compile) (($# >= 2)) || die 'missing --cross-compile value'; cross_compile=$2; shift 2 ;;
        --ram-review) ram_review=1; shift ;;
        --owner-attestation) (($# >= 2)) || die 'missing attestation'; attestation=$2; shift 2 ;;
        --owner-attestation-sha256) (($# >= 2)) || die 'missing attestation hash'; approved_hash=$2; shift 2 ;;
        --review-dtb) (($# >= 2)) || die 'missing --review-dtb value'; review_dtb=$2; shift 2 ;;
        --jobs) (($# >= 2)) || die 'missing --jobs value'; jobs=$2; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) die "unknown argument: $1" ;;
    esac
done

[[ -n $kernel_git && -n $config_gz && -n $repo_root && -n $output && -n $cross_compile ]] || { usage >&2; exit 2; }
if [[ -n $attestation || -n $approved_hash ]]; then
    ((ram_review)) && [[ -f $attestation && $approved_hash =~ ^[0-9a-f]{64}$ ]] ||
        die 'owner link requires RAM review, an independent header and its approved hash'
    [[ $(sha256sum "$attestation" | awk '{print $1}') == "$approved_hash" ]] ||
        die 'owner attestation hash mismatch'
    owner_link=1
    dtb_pin=3635087ccd9447e08e8ed7ee7356ead5a9fc7cb470b812149ca3ffc59e853fd5
fi
if ((ram_review)); then
    [[ -n $review_dtb && -f $review_dtb ]] || die 'RAM review requires the exact review DTB'
    actual_dtb=$(sha256sum "$review_dtb" | awk '{print $1}')
    [[ $actual_dtb == "$dtb_pin" ]] ||
        die "review DTB hash mismatch: $actual_dtb"
elif [[ -n $review_dtb ]]; then
    die '--review-dtb requires --ram-review'
fi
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
if ((ram_review)); then
    review_dtb=$(cd "$(dirname "$review_dtb")" && printf '%s/%s\n' "$PWD" "$(basename "$review_dtb")")
fi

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
if ((ram_review)); then
    [[ $(grep -c '^CONFIG_OF_OVERLAY=y$' "$evidence_dir/board.config") == 1 ]] ||
        die 'stock board config must contain exactly one CONFIG_OF_OVERLAY=y'
    sed 's/^CONFIG_OF_OVERLAY=y$/# CONFIG_OF_OVERLAY is not set/' \
        "$evidence_dir/board.config" > "$evidence_dir/private-overlay-off.config.seed"
    seed_hash=$(sha256sum "$evidence_dir/private-overlay-off.config.seed" | awk '{print $1}')
    [[ $seed_hash == a15fb8cf514dc28258cf47017121768a8fed1b053abaed28f104a230dbdf4386 ]] ||
        die "private overlay-off seed hash mismatch: $seed_hash"
    cp "$evidence_dir/private-overlay-off.config.seed" "$build_dir/.config"
    printf 'CONFIG_OF_OVERLAY=y\n' > "$evidence_dir/config.delta.requested"
    printf '# CONFIG_OF_OVERLAY is not set\n' >> "$evidence_dir/config.delta.requested"
else
    cp "$evidence_dir/board.config" "$build_dir/.config"
fi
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
    LOCALVERSION="-g${PINNED_REV:0:12}" ASR_W0_LINUX=1 ASR_W0_REVIEW= ASR_W0_ATTEST_DIR= \
    olddefconfig 2>&1 | tee "$evidence_dir/olddefconfig.log"

# Compare active settings and explicit unset settings, ignoring comments and
# ordering. This intentionally rejects olddefconfig drift, including new
# defaults, rather than silently accepting a different board kernel.
normalize_config() {
    sed -n -E '/^CONFIG_[A-Za-z0-9_]+=/{p}; /^# CONFIG_[A-Za-z0-9_]+ is not set$/{p}' "$1" | LC_ALL=C sort
}
normalize_config "$evidence_dir/config.before" > "$evidence_dir/config.before.semantic"
normalize_config "$build_dir/.config" > "$evidence_dir/config.after.semantic"
if ((ram_review)); then
    normalize_config "$evidence_dir/board.config" > "$evidence_dir/config.stock.semantic"
    diff -u "$evidence_dir/config.stock.semantic" "$evidence_dir/config.after.semantic" \
        > "$evidence_dir/config.semantic.diff" || [[ $? == 1 ]]
    comm -23 "$evidence_dir/config.stock.semantic" "$evidence_dir/config.after.semantic" \
        > "$evidence_dir/config.removed.semantic"
    comm -13 "$evidence_dir/config.stock.semantic" "$evidence_dir/config.after.semantic" \
        > "$evidence_dir/config.added.semantic"
    expected_removed=$(printf '%s\n' CONFIG_OF_CONFIGFS=y CONFIG_OF_DYNAMIC=y \
        CONFIG_OF_OVERLAY=y CONFIG_OF_RESOLVE=y CONFIG_SPI_DYNAMIC=y)
    [[ $(cat "$evidence_dir/config.removed.semantic") == "$expected_removed" &&
       $(cat "$evidence_dir/config.added.semantic") == '# CONFIG_OF_OVERLAY is not set' ]] ||
        die "olddefconfig differed from the reviewed overlay dependency delta; inspect $evidence_dir/config.semantic.diff"
    grep -A 9 -E '^config (OF_CONFIGFS|OF_DYNAMIC|OF_OVERLAY|OF_RESOLVE|SPI_DYNAMIC)$' \
        "$source_dir/drivers/of/Kconfig" "$source_dir/drivers/spi/Kconfig" \
        > "$evidence_dir/overlay-dependencies.kconfig"
    grep -qx '# CONFIG_OF_OVERLAY is not set' "$build_dir/.config" ||
        die 'RAM review resolved config did not disable CONFIG_OF_OVERLAY'
else
    if ! diff -u "$evidence_dir/config.before.semantic" "$evidence_dir/config.after.semantic" > "$evidence_dir/config.semantic.diff"; then
        die "olddefconfig changed board config semantics; see $evidence_dir/config.semantic.diff"
    fi
fi
cp "$build_dir/.config" "$evidence_dir/config.resolved"
resolved_hash=$(sha256sum "$build_dir/.config" | awk '{print $1}')
if ((owner_link)); then
    [[ $resolved_hash == a2cdfe0daec6e61832838f328c70ea1e4ece276c0bf61347b98e50b98f804bd8 ]] ||
        die 'one-job resolved config differs from the prior review link'
    private_attest_dir="$output/private-attestation"
    mkdir "$private_attest_dir"
    cp "$attestation" "$private_attest_dir/asr_w0_boot_attestation.h"
    [[ $(sha256sum "$private_attest_dir/asr_w0_boot_attestation.h" | awk '{print $1}') == "$approved_hash" ]] ||
        die 'private header changed while staging'
    for name in kernel/dma/coherent.c kernel/dma/mapping.c drivers/of/of_reserved_mem.c include/linux/dma-direct.h; do
        cp "$source_dir/$name" "$evidence_dir/pinned-${name//\//-}"
    done
fi
grep -E '^(CONFIG_(MODULES|OF_OVERLAY|OF_RESERVED_MEM|DMA_DECLARE_COHERENT|IOMMU_SUPPORT|OF_IRQ|OF_ADDRESS)=|# CONFIG_(MODULES|OF_OVERLAY|OF_RESERVED_MEM|DMA_DECLARE_COHERENT|IOMMU_SUPPORT|OF_IRQ|OF_ADDRESS) is not set$)' \
    "$build_dir/.config" | LC_ALL=C sort > "$evidence_dir/baseline-guards.config"
grep -qx 'CONFIG_MODULES=y' "$evidence_dir/baseline-guards.config" || die 'board baseline must retain CONFIG_MODULES=y'
if ((ram_review)); then
    grep -qx '# CONFIG_OF_OVERLAY is not set' "$evidence_dir/baseline-guards.config" ||
        die 'RAM review must retain its explicit overlay-off delta'
else
    grep -qx 'CONFIG_OF_OVERLAY=y' "$evidence_dir/baseline-guards.config" || die 'board baseline must retain CONFIG_OF_OVERLAY=y'
fi

# Fail if the board config or this source has already opted into the owner.
# This task produces compile/link evidence only; admission must stay disabled.
if grep -Eq '^CONFIG_ASR_W0_FFN3(=y|=m)$' "$build_dir/.config"; then
    die 'board config unexpectedly enables ASR_W0_FFN3'
fi
if ! grep -Eq '^# CONFIG_ASR_W0_FFN3 is not set$|^CONFIG_ASR_W0_FFN3=n$' "$build_dir/.config"; then
    log 'CONFIG_ASR_W0_FFN3 is absent; source-level opt-in guard must remain default-off'
fi

release=$(make -s -C "$source_dir" O="$build_dir" ARCH=arm CROSS_COMPILE="$cross_compile" \
    LOCALVERSION="-g${PINNED_REV:0:12}" ASR_W0_LINUX=1 ASR_W0_REVIEW= ASR_W0_ATTEST_DIR= kernelrelease)
printf '%s\n' "$release" > "$evidence_dir/kernelrelease.txt"
[[ $release == 6.12.40-xilinx-g31626ef92ff1 ]] || die "unexpected kernelrelease: $release"

sed -n '/^static int gic_irq_get_irqchip_state(/,/^}/p' "$source_dir/drivers/irqchip/irq-gic.c" \
    > "$evidence_dir/pinned-gic-state.c.txt"
driver=drivers/misc/asr_w0_ffn3_review/ps/driver
make -C "$source_dir" O="$build_dir" ARCH=arm CROSS_COMPILE="$cross_compile" \
    LOCALVERSION="-g${PINNED_REV:0:12}" ASR_W0_LINUX=1 ASR_W0_REVIEW= ASR_W0_ATTEST_DIR="$private_attest_dir" -j"$jobs" \
    "$driver/asr_matrix_w0_linux_owner.o" "$driver/asr_w0_ffn3_linux.o" \
    2>&1 | tee "$evidence_dir/owner-compile.log"

log "building vmlinux, jobs=$jobs, ram_review=$ram_review"
make -C "$source_dir" O="$build_dir" ARCH=arm CROSS_COMPILE="$cross_compile" \
    LOCALVERSION="-g${PINNED_REV:0:12}" ASR_W0_LINUX=1 ASR_W0_REVIEW= ASR_W0_ATTEST_DIR="$private_attest_dir" \
    -j"$jobs" vmlinux 2>&1 | tee "$evidence_dir/vmlinux.log"

[[ -s $build_dir/vmlinux ]] || die 'vmlinux was not produced'
cmp "$build_dir/.config" "$evidence_dir/config.resolved" || die 'config changed during the link'
if ((ram_review)); then
    cp "$build_dir/vmlinux" "$evidence_dir/vmlinux"
    cp "$build_dir/System.map" "$evidence_dir/System.map"
fi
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

if ((ram_review)); then
    dtb_name=disabled-review.dtb
    if ((owner_link)); then dtb_name=reference-one-job.dtb; fi
    cp "$review_dtb" "$evidence_dir/$dtb_name"
    [[ $(sha256sum "$evidence_dir/$dtb_name" | awk '{print $1}') == \
        "$dtb_pin" ]] ||
        die 'staged review DTB changed'

    log "building zImage for RAM review, jobs=$jobs"
    make -C "$source_dir" O="$build_dir" ARCH=arm CROSS_COMPILE="$cross_compile" \
        LOCALVERSION="-g${PINNED_REV:0:12}" ASR_W0_LINUX=1 ASR_W0_REVIEW= ASR_W0_ATTEST_DIR="$private_attest_dir" \
        -j"$jobs" zImage 2>&1 | tee "$evidence_dir/zimage.log"
    compressed="$build_dir/arch/arm/boot/compressed/vmlinux"
    zimage="$build_dir/arch/arm/boot/zImage"
    [[ -s $zimage && -s $compressed ]] || die 'zImage wrapper outputs are missing'
    cp "$zimage" "$evidence_dir/zImage"
    cp "$build_dir/arch/arm/boot/Image" "$evidence_dir/Image"
    cp "$compressed" "$evidence_dir/zImage-wrapper.elf"
    "$readelf_tool" -hW "$compressed" > "$evidence_dir/zImage-wrapper.header"
    "$readelf_tool" -lW "$compressed" > "$evidence_dir/zImage-wrapper.program-headers"
    "$nm_tool" -n "$compressed" > "$evidence_dir/zImage-wrapper.symbols"
    "$objdump_tool" -d "$compressed" > "$evidence_dir/zImage-wrapper.disassembly"
    if [[ -s $build_dir/arch/arm/boot/compressed/vmlinux.map ]]; then
        cp "$build_dir/arch/arm/boot/compressed/vmlinux.map" \
            "$evidence_dir/zImage-wrapper.link-map"
        wrapper_map_kind=linker
    else
        cp "$evidence_dir/zImage-wrapper.symbols" "$evidence_dir/zImage-wrapper.link-map"
        wrapper_map_kind=nm-symbol-table
        log 'compressed wrapper linker map unavailable; exported exact ELF and nm symbol table'
    fi
    {
        printf 'zImage_sha256=%s\n' "$(sha256sum "$evidence_dir/zImage" | awk '{print $1}')"
        printf 'zImage_wrapper_sha256=%s\n' "$(sha256sum "$evidence_dir/zImage-wrapper.elf" | awk '{print $1}')"
        printf 'zImage_wrapper_map_kind=%s\n' "$wrapper_map_kind"
        printf 'zImage_wrapper_map_sha256=%s\n' "$(sha256sum "$evidence_dir/zImage-wrapper.link-map" | awk '{print $1}')"
        if ((owner_link)); then
            printf 'review_dtb_sha256=%s\n' "$dtb_pin"
        else
            printf 'disabled_dtb_sha256=%s\n' "$dtb_pin"
        fi
        printf 'fit_assembled=0\n'
        if ((owner_link)); then
            printf 'owner_attestation_sha256=%s\nowner_admission=unobserved\n' "$approved_hash"
        else
            printf 'owner_attestation=absent\nowner_admission=disabled\n'
        fi
    } > "$evidence_dir/ram-review-artifacts.txt"
fi

{
    printf 'source_revision=%s\nsource_tree=%s\n' "$actual_rev" "$actual_tree"
    printf 'board_config_sha256=%s\nresolved_config_sha256=%s\n' "$config_hash" "$resolved_hash"
    printf 'kernelrelease=%s\n' "$release"
    if ((ram_review)); then build_target=vmlinux+zImage; else build_target=vmlinux; fi
    printf 'build_target=%s\njobs=%s\n' "$build_target" "$jobs"
    printf 'prepared_input=%s\n' "$prepared"
    printf 'gcc=%s\ngcc_target=%s\n' "$gcc_version" "$gcc_target"
    if ((owner_link)); then
        printf 'owner_attestation_sha256=%s\n' "$approved_hash"
    else
        printf 'ASR_W0_ATTEST_DIR=\n'
    fi
    printf 'repo_inputs_manifest_sha256=%s\n' "$(awk '{print $1}' "$evidence_dir/repo-inputs.manifest.sha256")"
    printf 'resolved_config_sha256=%s\n' "$resolved_hash"
    printf 'baseline_guards_sha256=%s\n' "$(sha256sum "$evidence_dir/baseline-guards.config" | awk '{print $1}')"
    printf 'vmlinux_sha256=%s\n' "$(sha256sum "$build_dir/vmlinux" | awk '{print $1}')"
    printf 'System.map_sha256=%s\n' "$(sha256sum "$evidence_dir/System.map" | awk '{print $1}')"
    printf 'owner_symbols_sha256=%s\n' "$(sha256sum "$evidence_dir/owner.symbols" | awk '{print $1}')"
    printf 'owner_symbols=%s\n' "$(wc -l < "$evidence_dir/owner.symbols" | tr -d ' ')"
    if ((owner_link)); then
        printf 'owner_runtime=unobserved\nboot_or_runtime=not_performed\n'
    else
        printf 'admission=not_enabled_by_runner\nboot_or_runtime=not_performed\n'
    fi
} > "$evidence_dir/manifest.txt"

if ((ram_review && !owner_link)); then
    {
        printf 'mode=non_admitting_ram_review\n'
        printf 'private_seed_sha256=%s\n' \
            "$(sha256sum "$evidence_dir/private-overlay-off.config.seed" | awk '{print $1}')"
        printf 'resolved_config_delta=CONFIG_OF_OVERLAY:y->n\n'
        printf 'resolved_config_sha256=%s\n' "$resolved_hash"
        printf 'admission=disabled\nattestation=absent\nfit_assembled=0\nboot_or_runtime=not_performed\n'
    } > "$evidence_dir/ram-review-manifest.txt"
fi

log "PASS: built-in owner symbols linked; evidence=$evidence_dir"
log "vmlinux remains at $build_dir/vmlinux"
