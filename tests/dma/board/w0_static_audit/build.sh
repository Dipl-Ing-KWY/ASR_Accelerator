#!/usr/bin/env bash
# No programming, installation, SD access or edits to source inputs.
set -euo pipefail
kit=$(cd "$(dirname "$0")" && pwd)
assemble() {
    local fit=$1
    cfg=$(fdtget "$fit" /configurations default)
    rd=$(fdtget "$fit" "/configurations/$cfg" ramdisk)
    test "$(fdtget "$fit" "/images/$rd" type)" = ramdisk
    test "$(fdtget "$fit" "/images/$rd" compression)" = none
    mapfile -t images < <(fdtget -l "$fit" /images)
    for i in "${!images[@]}"; do [[ ${images[i]} != "$rd" ]] || break; done
    [[ ${images[i]} == "$rd" ]]
    dumpimage -T flat_dt -p "$i" -o ramdisk "$fit"
    cp "$kit/audit.its" .
    mkimage -f audit.its audit.ub
    for pair in '0 zImage kernel' '1 audit.dtb fdt' '2 ramdisk ramdisk'; do
        read -r i file role <<< "$pair"
        test "$(fdtget audit.ub /configurations default)" = audit
        test "$(fdtget audit.ub /configurations/audit "$role")" = "$role"
        dumpimage -T flat_dt -p "$i" -o "verify-$i" audit.ub
        cmp "$file" "verify-$i"
    done
    sha256sum audit.ub zImage audit.dtb ramdisk > fit.sha256
}
case "$1" in
kernel)
    src=$(realpath -e "$2"); config=$(realpath -e "$3"); out=$(realpath -m "$4")
    repo=$(realpath -e "$kit/../../../..")
    rev=31626ef92ff11f9d3dee01926720572666fcc65a
    test "$(git -C "$src" rev-parse HEAD)" = "$rev"
    echo "486ed2baa718eca6aa3ed18e50c7ec1fbe84956615f3b6592d55ad5429bd9486  $config" | sha256sum -c -
    : "${CROSS_COMPILE:?source original ARM SDK}"
    test "$("${CROSS_COMPILE}gcc" -dumpfullversion)" = 13.4.0
    [[ $("${CROSS_COMPILE}gcc" -dumpmachine) == arm-amd-linux-gnueabi* ]]
    mkdir "$out"; cd "$out"; mkdir src obj
    git -C "$src" archive "$rev" | tar -x -C src
    cp "$kit/owner.c" src/drivers/misc/w0_static_audit.c
    cp "$kit/clock_witness.c" src/drivers/misc/w0_static_clock.c
    cp "$repo/ps/driver/asr_w0_clock.h" src/drivers/misc/asr_w0_clock.h
    cp "$repo/ps/driver/asr_w0_clock_linux.h" src/drivers/misc/asr_w0_clock_linux.h
    printf '%s\n' 'obj-y += w0_static_audit.o' 'obj-y += w0_static_clock.o' >> src/drivers/misc/Makefile
    cp "$config" obj/.config
    for k in MODULES OF_OVERLAY FPGA_MGR_ZYNQ_FPGA DEVMEM KEXEC; do
        src/scripts/config --file obj/.config -d "$k"
    done
    makeargs=(-C src O="$PWD/obj" ARCH=arm CROSS_COMPILE="$CROSS_COMPILE")
    make "${makeargs[@]}" olddefconfig
    make "${makeargs[@]}" -j"${JOBS:-4}" zImage
    "${CROSS_COMPILE}nm" obj/vmlinux > vmlinux.nm
    grep -Eq ' [tT] w0_static_audit$' vmlinux.nm
    grep -Eq ' [tT] w0_static_clock_audit$' vmlinux.nm
    sha256sum obj/.config obj/vmlinux obj/arch/arm/boot/zImage > kernel.sha256
    ;;
fit)
    kernel=$(realpath -e "$2"); base=$(realpath -e "$3"); fit=$(realpath -e "$4")
    digest=$5; out=$(realpath -m "$6")
    echo "d57a6e4324b7855b431cfc431ff3dd4c15be83819893bcd167eda7145c6b7c8e  $base" | sha256sum -c -
    echo "$digest  $fit" | sha256sum -c -
    mkdir "$out"; cd "$out"; cp "$kernel" zImage
    overlay="$kit/navigator-w0-review.dtso"; [[ -f $overlay ]] || overlay="$kit/../../../../ps/driver/dts/navigator-w0-review.dtso"
    dtc -@ -I dts -O dtb -o review.dtbo "${overlay}"
    fdtoverlay -i "$base" -o audit.dtb review.dtbo
    echo '464e60a0a169f22c28b32b4929050de2456044b10d018c0f030da4d889e92707  audit.dtb' | sha256sum -c -
    test "$(fdtget audit.dtb /matrix@43c40000 status)" = disabled
    assemble "$fit"
    ;;
*) echo 'kernel SOURCE ARCHIVED_CONFIG NEW_DIR | fit ZIMAGE INITIAL_FDT ORIGINAL_FIT TRUSTED_FIT_SHA NEW_DIR' >&2; exit 2 ;;
esac
