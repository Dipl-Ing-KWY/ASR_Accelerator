#!/bin/sh
# Apply only with exclusive ownership of the Navigator and its live PL.
set -eu
if [ "$#" -ne 4 ] || [ "$2" != --run-t5-m5-pair ]; then
    echo "usage: $0 /tmp/NEW_EVIDENCE --run-t5-m5-pair /ABSOLUTE/T5_BASELINE /ABSOLUTE/T3_ROLLBACK" >&2
    exit 2
fi
out=$1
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
for kit in "$baseline" "$root"; do
    test "$(modinfo -F vermagic "$kit/asr_projection_full_replay.ko" | cut -d ' ' -f1)" = "$(uname -r)"
done
verify 020
grep -qx applied "$audio/status"
cmp -s "$rollback/$original" "$fw/$original"
cmp -s "$baseline/run_p6_002_full_projection.sh" "$root/run_p6_002_full_projection.sh"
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
sha256sum "$fw/asr-t5-panel16.bin" > "$out/panel.image.sha256"
sha256sum "$baseline/asr_projection_full_replay.ko" > "$out/baseline.software.sha256"
sha256sum "$root/asr_projection_full_replay.ko" > "$out/candidate.software.sha256"
{
    sha256sum "$baseline/panel16.dtbo" "$baseline/run_p6_002_full_projection.sh" "$fw/$vectors"
    cat "$out/panel.image.sha256" "$out/baseline.software.sha256" "$out/candidate.software.sha256"
} > "$out/assets.sha256"
record panel-before
for pair in 00 01 02 03 04; do
    case "$pair" in
        02|04) modes='candidate baseline' ;;
        *) modes='baseline candidate' ;;
    esac
    for mode in $modes; do
        case "$mode" in
            baseline) kit=$baseline ;;
            candidate) kit=$root ;;
        esac
        for projection_name in out ffn3; do
            verify 021
            restore_safe=0
            printf '%s %s %s\n' "$pair" "$mode" "$projection_name" >> "$out/order.txt"
            ASR_FULL_REPLAY_ARRAY_SIDE=16 sh "$kit/run_p6_002_full_projection.sh" "$projection_name" \
                "M5_${pair}_${mode}_${projection_name}" "$out/$pair-$mode-$projection_name" --run-full-projection \
                > "$out/$pair-$mode-$projection_name.console.log" 2>&1
            unowned
            restore_safe=1
        done
    done
done
record panel-after
