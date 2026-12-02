#!/bin/sh
# Arm only a reviewed route/driver pair. On quarantine, keep the overlay and buffers owned.
set -eu
[ "$#" = 3 ]
kit=$1
out=$2
run_id=$3
case "$kit:$out" in /tmp/*:/tmp/*) ;; *) exit 2 ;; esac
test "$(id -u)" = 0
test "$(uname -m)" = armv7l
test "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1
mgr=/sys/class/fpga_manager/fpga0
over=/sys/kernel/config/device-tree/overlays
slot=$over/asr-u3-btt17-test
restore_slot=$over/asr-u3-t5-restore-clock
dma=/sys/bus/platform/devices/40400000.dma
ref_fw=/lib/firmware/asr/asr-u6-reference-t5.bin
test_fw=/lib/firmware/asr/asr-u3-btt17-diagnostic.bin
vector_fw=/lib/firmware/asr/u3_btt17_group_v1.bin
module=asr_u3_btt17_diag_test
no_consumer() {
    for name in "$module" asr_projection_exec asr_projection_replay asr_projection_full_replay asr_mic_live_probe; do
        test ! -d "/sys/module/$name" || return 1
    done
    test ! -e /dev/asr-projection-exec
}
irq_snapshot() {
    cat /proc/interrupts > "$out/irq-$1.txt"
    {
        for entry in /sys/kernel/irq/[0-9]*; do
            [ -r "$entry/hwirq" ] && [ -r "$entry/per_cpu_count" ] || continue
            hardware=$(cat "$entry/hwirq")
            case "$hardware" in
                61|62|63) printf '%s %s ' "$hardware" "${entry##*/}"; cat "$entry/per_cpu_count" ;;
            esac
        done
    } > "$out/sys-irq-$1.txt"
}
restore_rate() {
    [ ! -d "$restore_slot" ] && mkdir "$restore_slot" || return 1
    rc_rate=1
    if cat t5-50mhz.dtbo > "$restore_slot/dtbo" &&
        grep -qx applied "$restore_slot/status" &&
        sh ./check_navigator_fclk0.sh 50000000 > "$out/fclk-restored.txt"; then
        rc_rate=0
    fi
    rmdir "$restore_slot" && [ ! -e "$dma" ] && [ "$rc_rate" = 0 ]
}
installed=0
printk_level=
finish() {
    rc=$?
    trap - EXIT HUP INT TERM
    if [ "$installed" = 1 ]; then
        if no_consumer && { [ ! -d "$slot" ] || rmdir "$slot"; } &&
            [ ! -e "$dma" ] && [ ! -e /sys/bus/platform/devices/43c00000.u3_m6 ]; then
            if echo 0 > "$mgr/flags" &&
                echo asr/asr-u6-reference-t5.bin > "$mgr/firmware" &&
                grep -qx operating "$mgr/state" &&
                restore_rate; then
                echo RESTORED_T5_IDLE > "$out/restore.result"
            else
                echo STOP_T5_RESTORE_FAILED > "$out/restore.result"
                rc=1
            fi
        else
            echo STOP_PROVIDER_OWNED_OR_OVERLAY_NOT_REMOVED > "$out/restore.result"
            rc=1
        fi
    fi
    cat /proc/interrupts > "$out/irq-cleanup.txt"
    cat /proc/modules > "$out/modules-cleanup.txt"
    if [ -n "$printk_level" ]; then dmesg -n "$printk_level" || rc=1; fi
    exit "$rc"
}
install_verified() {
    if [ -e "$2" ]; then cmp -s "$1" "$2"
    else (set -C; cat "$1" > "$2") && cmp -s "$1" "$2"
    fi
}

cd "$kit"
sha256sum -c SHA256SUMS
printf '%s  %s\n' 64e28eedb0e558ae66a6d48c5a9778e83fdabec1742011e46df351415519988e "$ref_fw" | sha256sum -c -
test "$(modinfo -F vermagic "./$module.ko" | cut -d ' ' -f1)" = "$(uname -r)"
no_consumer
[ ! -d "$over/asr-projection-joint" ] && [ ! -d "$over/asr-mic-live" ] &&
[ ! -d "$slot" ] && [ ! -d "$restore_slot" ] && [ ! -e "$dma" ]
mkdir "$out"
cat /proc/sys/kernel/random/boot_id > "$out/boot_id.txt"
cat /proc/meminfo > "$out/meminfo-before.txt"
cp SHA256SUMS "$out/kit.sha256"
install_verified fpga.bin "$test_fw"
install_verified u3_btt17_group_v1.bin "$vector_fw"

trap finish EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
installed=1
echo 0 > "$mgr/flags"
echo asr/asr-u3-btt17-diagnostic.bin > "$mgr/firmware"
grep -qx operating "$mgr/state"
mkdir "$slot"
cat panel-u3.dtbo > "$slot/dtbo"
grep -qx applied "$slot/status"
test "$(basename "$(readlink "$dma/driver")")" = xilinx-vdma
od -b "$dma/of_node/xlnx,sg-length-width" |
    awk 'NR==1 {ok=(NF==5 && $2=="000" && $3=="000" && $4=="000" && $5=="021")} END {exit !ok}'
sh ./check_navigator_fclk0.sh 100000000 > "$out/fclk-test.txt"
cat "$out/fclk-test.txt"
irq_snapshot before
read -r printk_level rest </proc/sys/kernel/printk
dmesg -n 4
rc=0
sh ./run_u3_btt17_diag.sh "./$module.ko" "$run_id" > "$out/terminal.log" 2>&1 || rc=$?
irq_snapshot after
cat /proc/meminfo > "$out/meminfo-after.txt"
dmesg > "$out/dmesg.log"
echo "$rc" > "$out/diagnostic.exit"
cat "$out/terminal.log"
exit "$rc"
