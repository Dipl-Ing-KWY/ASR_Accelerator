#!/bin/sh
set -eu
[ "$#" -eq 1 ] && [ "$(id -u)" = 0 ] && [ "$(uname -m)" = armv7l ]
out=$1
bundle=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
cd "$bundle"
grep -qx operating /sys/class/fpga_manager/fpga0/state
grep -qx applied /sys/kernel/config/device-tree/overlays/asr-projection-joint/status
mkdir -- "$out"
sha256sum baseline.ko asr_projection_exec.ko projection_cma > "$out/inputs.sha256"
cat /proc/sys/kernel/random/boot_id > "$out/boot-id.txt"
uname -r
cat "$out/boot-id.txt" "$out/inputs.sha256"
read -r old_printk rest </proc/sys/kernel/printk
trap 'dmesg -n "$old_printk"' EXIT
dmesg -n 4

snapshot() {
    name=$1
    awk '/^CmaFree:/ {print $2}' /proc/meminfo > "$name.raw"
    cat /proc/sys/vm/stat_refresh
    awk '/^CmaFree:/ {print $2}' /proc/meminfo > "$name.fresh"
    grep 'dma-coherent' /proc/vmallocinfo > "$name.maps"
}

check_absent() {
    test ! -d /sys/module/asr_projection_exec
    test ! -e /dev/asr-projection-exec
}

for i in 1 2 3 4 5 6; do
    for version in baseline reuse; do
        check_absent
        dir="$out/$version-$i"
        mkdir -- "$dir"
        snapshot "$dir/before"
        if [ "$version" = baseline ]; then module=baseline.ko; else module=asr_projection_exec.ko; fi
        insmod "$module"
        test -c /dev/asr-projection-exec
        snapshot "$dir/loaded"
        cat /proc/interrupts > "$dir/irq-before.txt"
        status=0
        ./projection_cma > "$dir/jobs.log" 2>&1 || status=$?
        cat /proc/interrupts > "$dir/irq-after.txt"
        snapshot "$dir/closed"
        if ! rmmod asr_projection_exec; then
            cat "$dir/jobs.log"
            echo "FAIL regular DMA module unload $version $i" >&2
            exit 1
        fi
        check_absent
        snapshot "$dir/after"
        cmp "$dir/before.maps" "$dir/after.maps"
        printf 'CYCLE %s %s exit=%s raw=%s:%s fresh=%s:%s loaded_maps=%s after_maps=%s\n' \
            "$version" "$i" "$status" "$(cat "$dir/before.raw")" "$(cat "$dir/after.raw")" \
            "$(cat "$dir/before.fresh")" "$(cat "$dir/after.fresh")" \
            "$(wc -l < "$dir/loaded.maps")" "$(wc -l < "$dir/after.maps")"
        grep -E '^(MAP_COMPARE|PROBE_BEGIN|PROBE_END|.*FAIL)' "$dir/jobs.log" || :
        test "$status" -eq 0
    done
done
check_absent
grep -qx operating /sys/class/fpga_manager/fpga0/state
