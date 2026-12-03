#!/usr/bin/env bash
# Offline W0 review inputs. No boot packaging or device operations.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
kernel=6.12.40-xilinx-g31626ef92ff1
revision=31626ef92ff11f9d3dee01926720572666fcc65a
config=486ed2baa718eca6aa3ed18e50c7ec1fbe84956615f3b6592d55ad5429bd9486
symbols=5ecd00489905f2c56a59cfa9ed4ee1b97ee5928b157de9a6d3b9be1e45b4ee96
overlay=ps/driver/dts/navigator-w0-review.dtso
check_hash() { echo "$1  $2" | sha256sum -c -; }
case "${1:-}" in
pack)
    [[ $# == 2 ]]
    out=$(realpath -m "$2")
    cd "$root"
    list=(scripts/verification/check_w0_of_exports.sh scripts/verification/check_w0_linux_dt.py scripts/build/prepare_navigator_w0_linux.sh "$overlay" ps/driver/asr_matrix_w0_probe.c
          ps/driver/asr_matrix_w0_review.h ps/driver/asr_matrix_submit_v1.h ps/include/asr_matrix_job_v1.h
          ps/driver/asr_w0_clock.h ps/driver/asr_w0_clock_linux.h
          tests/dma/mock/w0_driver_retire.c tests/dma/mock/w0_driver_lifetime.cc reports/P3-002/20261124-linux-staging/manifest.json
          reports/P7-001/20261202-v05-03-kbuild/raw/navigator-kernel.config.gz)
    mkdir "$out"
    tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -cf - "${list[@]}" | gzip -n > "$out/w0-review.tar.gz"
    (cd "$out" && sha256sum w0-review.tar.gz > SHA256SUMS)
    ;;
fit)
    [[ $# == 4 ]]
    fit=$(realpath -e "$2")
    check_hash "$3" "$fit"
    cfg=$(fdtget -t s "$fit" /configurations default)
    name=$(fdtget -t s "$fit" "/configurations/$cfg" fdt)
    image="/images/$name"
    [[ $(fdtget -t s "$fit" "$image" type) == flat_dt ]]
    [[ $(fdtget -d none -t s "$fit" "$image" compression) == none ]]
    out=$(realpath -m "$4")
    mkdir "$out"
    # The archived Navigator FIT uses inline data. Missing/external data fails closed.
    fdtget -t bx "$fit" "$image" data | python3 -c 'import sys; sys.stdout.buffer.write(bytes(int(x,16) for x in sys.stdin.read().split()))' > "$out/base.dtb"
    hash=$(sha256sum "$out/base.dtb" | cut -d' ' -f1)
    printf '%s  %s  %s  %s\n' "$3" "$cfg" "$name" "$hash" > "$out/fit-selection.txt"
    "$0" dt "$out/base.dtb" "$hash" "$out/composed"
    ;;
dt)
    [[ $# == 4 ]]
    base=$(realpath -e "$2")
    check_hash "$3" "$base"
    python3 "$root/scripts/verification/check_w0_linux_dt.py" "$base"
    out=$(realpath -m "$4")
    mkdir "$out"
    dtc -@ -I dts -O dtb -o "$out/review.dtbo" "$root/$overlay"
    fdtoverlay -i "$base" -o "$out/review.dtb" "$out/review.dtbo"
    f="$out/review.dtb"
    node=/matrix@43c40000
    [[ $(fdtget -t s "$f" "$node" compatible) == asr,matrix-job-v1 ]]
    [[ $(fdtget -t s "$f" "$node" status) == disabled ]]
    [[ $(fdtget -t x "$f" "$node" reg) == '43c40000 10000' ]]
    [[ $(fdtget -t u "$f" "$node" interrupts) == '0 31 4' ]]
    intc=$(fdtget -t s "$base" /__symbols__ intc)
    [[ $(fdtget -t u "$f" "$node" interrupt-parent) == "$(fdtget -t u "$base" "$intc" phandle)" ]]
    # Reject an existing owner at this node instead of silently merging into it.
    if fdtget -p "$base" "$node" >/dev/null 2>&1; then echo "existing W0 node" >&2; exit 1; fi
    [[ $(fdtget -t u "$base" / '#address-cells') == 1 && $(fdtget -t u "$base" / '#size-cells') == 1 ]]
    (cd "$out" && sha256sum review.dtbo review.dtb > SHA256SUMS)
    ;;
module)
    [[ $# == 4 ]]
    src=$(realpath -e "$2")
    kbuild=$(realpath -e "$3")
    out=$(realpath -m "$4")
    [[ $(git -C "$src" rev-parse HEAD) == "$revision" ]]
    git -C "$src" diff --quiet HEAD --
    check_hash "$config" "$kbuild/.config"
    check_hash "$symbols" "$kbuild/Module.symvers"
    "$root/scripts/verification/check_w0_of_exports.sh" "$src" "$kbuild/Module.symvers"
    [[ $(cat "$kbuild/include/config/kernel.release") == "$kernel" ]]
    test -s "$kbuild/include/generated/autoconf.h"
    : "${CROSS_COMPILE:?source the target ARM SDK environment}"
    [[ $("${CROSS_COMPILE}gcc" -dumpfullversion) == 13.4.0 ]]
    [[ $("${CROSS_COMPILE}gcc" -dumpmachine) == arm-amd-linux-gnueabi* ]]
    mkdir "$out"
    mkdir -p "$out/ps/driver" "$out/ps/include"
    cp "$root"/ps/driver/asr_matrix_{w0_probe.c,w0_review.h,submit_v1.h} "$out/ps/driver/"
    cp "$root"/ps/driver/asr_w0_clock{,_linux}.h "$out/ps/driver/"
    cp "$root/ps/include/asr_matrix_job_v1.h" "$out/ps/include/"
    echo 'obj-m := asr_matrix_w0_probe.o' > "$out/ps/driver/Kbuild"
    make -C "$src" O="$kbuild" ARCH=arm CROSS_COMPILE="$CROSS_COMPILE" M="$out/ps/driver" W=1 modules
    ko="$out/ps/driver/asr_matrix_w0_probe.ko"
    "${CROSS_COMPILE}readelf" -h "$ko" | grep -Eq 'Machine:[[:space:]]+ARM$'
    [[ $(modinfo -F vermagic "$ko") == "$kernel "* ]]
    (cd "$out" && sha256sum ps/driver/*.ko > SHA256SUMS)
    ;;
*) echo "usage: $0 pack NEW_DIR | fit IMAGE_UB TRUSTED_SHA256 NEW_DIR | dt BASE_DTB TRUSTED_SHA256 NEW_DIR | module KERNEL_SRC KERNEL_OUT NEW_DIR" >&2; exit 2 ;;
esac
