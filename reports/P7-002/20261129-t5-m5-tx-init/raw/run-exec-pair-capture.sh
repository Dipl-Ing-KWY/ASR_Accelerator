#!/bin/sh
# Apply only with exclusive ownership of the Navigator and its live PL.
set -eu
if [ "$#" -ne 5 ] || [ "$2" != --run-t5-exec-pair ]; then
    echo "usage: $0 /tmp/NEW_EVIDENCE --run-t5-exec-pair /ABSOLUTE/T5_BASELINE /ABSOLUTE/T3_ROLLBACK <ambient|quiet>" >&2
    exit 2
fi
out=$1
case "$5" in ambient|quiet) sampling=$5 ;; *) exit 2 ;; esac
case "${out#/tmp/}" in ""|*/*|.|..) exit 2 ;; esac
case "$out" in /tmp/*) ;; *) exit 2 ;; esac
test "$(id -u)" = 0
test "$(uname -m)" = armv7l
test "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
baseline=$(CDPATH= cd -- "$3" && pwd -P)
rollback=$(CDPATH= cd -- "$4" && pwd -P)
(cd "$rollback" && sha256sum -c SHA256SUMS)
(cd "$baseline" && sha256sum -c SHA256SUMS)
cd "$root"
sha256sum -c SHA256SUMS
mgr=/sys/class/fpga_manager/fpga0
over=/sys/kernel/config/device-tree/overlays
projection=$over/asr-projection-joint
audio=$over/asr-mic-live
fw=/lib/firmware/asr
original=asr-navigator-joint-probe.bin
vectors=navigator_t5_projection_full_replay_v1.bin
dma=/sys/bus/platform/devices/40400000.dma
changed=0
log_level_changed=0
restore_safe=1
unowned() {
    for module in asr_projection_exec asr_mic_live_probe asr_projection_replay asr_projection_full_replay asr_audio_tx; do
        test ! -d "/sys/module/$module" || return 1
    done
    test ! -e /dev/asr-projection-exec && test ! -e /dev/asr-mic-live
}
record() {
    {
        uname -a
        cat "$mgr/state"
        [ ! -d "$projection" ] || cat "$projection/status"
        [ ! -d "$audio" ] || cat "$audio/status"
        cat /proc/interrupts
        cat /proc/modules
        cat /proc/sys/kernel/random/boot_id
    } > "$out/$1.txt"
}
verify() {
    grep -qx operating "$mgr/state" &&
    grep -qx applied "$projection/status" &&
    test "$(basename "$(readlink "$dma/driver")")" = xilinx-vdma &&
    od -b "$dma/of_node/xlnx,sg-length-width" |
        awk -v width="$1" 'NR==1 {ok=(NF==5 && $2=="000" && $3=="000" && $4=="000" && $5==width)} END {exit !ok}'
}
switch() {
    unowned || return 1
    if [ -d "$audio" ]; then rmdir "$audio" || return 1; fi
    if [ -d "$projection" ]; then rmdir "$projection" || return 1; fi
    test ! -e "$dma" && test ! -e /sys/bus/platform/devices/40410000.dma || return 1
    echo 0 > "$mgr/flags" && echo "asr/$1" > "$mgr/firmware" &&
    grep -qx operating "$mgr/state" && mkdir "$projection" &&
    cat "$2" > "$projection/dtbo" && verify "$3"
}
restore() {
    switch "$original" "$rollback/joint.dtbo" 020 && mkdir "$audio" &&
    cat "$rollback/mic.dtbo" > "$audio/dtbo" && grep -qx applied "$audio/status" && unowned
}
finish() {
    result=$?
    trap - EXIT HUP INT TERM
    if [ "$log_level_changed" = 1 ]; then dmesg -n "$old_level" || result=1; fi
    if [ "$changed" = 1 ]; then
        if [ "$restore_safe" = 1 ] && unowned && restore; then
            record restored
            printf 'RESTORED_JOINT_IDLE\n' > "$out/restore.result"
        else
            printf 'STOP: automatic restore could not prove idle resources. Preserve state.\n' | tee "$out/restore.result" >&2
            exit 1
        fi
    fi
    exit "$result"
}
install_verified() {
    if [ -e "$fw/$2" ]; then
        cmp -s "$1" "$fw/$2"
    else
        (set -C; cat "$1" > "$fw/$2") && cmp -s "$1" "$fw/$2"
    fi
}
unowned
for mode in baseline candidate; do
    mod=$root/$mode/asr_projection_exec.ko
    test "$(modinfo -F vermagic "$mod" | cut -d ' ' -f1)" = "$(uname -r)"
done
verify 020
grep -qx applied "$audio/status"
cmp -s "$rollback/$original" "$fw/$original"
mkdir "$out"
record initial
install_verified "$baseline/panel16.bin" asr-t5-panel16.bin
install_verified "$baseline/$vectors" "$vectors"
trap finish EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
changed=1
switch asr-t5-panel16.bin "$baseline/panel16.dtbo" 021
record panel-before
cat /proc/sys/kernel/printk > "$out/printk-before.txt"
read -r old_level rest < /proc/sys/kernel/printk
if [ "$sampling" = quiet ]; then log_level_changed=1; dmesg -n 4; fi
cat /proc/sys/kernel/printk > "$out/printk-during.txt"
sha256sum "$fw/asr-t5-panel16.bin" "$fw/$vectors" "$baseline/panel16.dtbo" \
    "$root/t5-exec-check" "$root/baseline/asr_projection_exec.ko" "$root/candidate/asr_projection_exec.ko" > "$out/assets.sha256"
for pair in 00 01 02 03 04; do
    case "$pair" in
        02|04) modes='candidate baseline' ;;
        *) modes='baseline candidate' ;;
    esac
    for mode in $modes; do
        verify 021
        restore_safe=0
        printf '%s %s\n' "$pair" "$mode" >> "$out/order.txt"
        insmod "$root/$mode/asr_projection_exec.ko" profile_detail=0
        test -e /dev/asr-projection-exec
        "$root/t5-exec-check" "$fw/$vectors" > "$out/$pair-$mode.log" 2>&1
        rmmod asr_projection_exec
        unowned
        restore_safe=1
        dmesg > "$out/printk-tail.txt"
        ids=$(awk '{for(i=1;i<=NF;i++) if ($i ~ /^job_id=/) print substr($i,8)}' "$out/$pair-$mode.log")
        for id in $ids; do
            grep "ASR_HYBRID M5_TIMING job_id=$id " "$out/printk-tail.txt" >> "$out/kernel.log"
            grep "ASR_HYBRID M5 job_id=$id " "$out/printk-tail.txt" >> "$out/kernel.log"
        done
    done
done
record panel-after
