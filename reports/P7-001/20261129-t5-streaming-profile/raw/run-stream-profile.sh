#!/bin/sh
# Apply only with exclusive ownership of the Navigator and its live PL.
set -eu
if [ "$#" -ne 3 ] || [ "$2" != --profile-streaming ]; then
    echo "usage: $0 /tmp/NEW_EVIDENCE --profile-streaming /ABSOLUTE/T3_ROLLBACK" >&2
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
(cd "$baseline" && sha256sum -c SHA256SUMS)
cd "$root"
sha256sum -c SHA256SUMS
mgr=/sys/class/fpga_manager/fpga0
over=/sys/kernel/config/device-tree/overlays
projection=$over/asr-projection-joint
audio=$over/asr-mic-live
fw=/lib/firmware/asr
original=asr-navigator-joint-probe.bin
base=/run/media/mmcblk0p1/p1-003-smoke
model=$base/model.int8.onnx
tokens=$base/tokens.txt
pcm=/tmp/t5-stream-assets/microphone.pcm32le
hybrid_model=/tmp/t5-stream-assets/model.offline.onnx
bundle=$root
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
    switch "$original" "$baseline/joint.dtbo" 020 && mkdir "$audio" &&
    cat "$baseline/mic.dtbo" > "$audio/dtbo" && grep -qx applied "$audio/status" && unowned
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
run_stream() (
    label=$1
    binary=$2
    backend=$3
    graph=$4
    mod=$5
    dest=$out/$label
    mkdir "$dest"
    read -r old_printk rest </proc/sys/kernel/printk
    collector=
    cleanup() {
        if [ -n "$collector" ]; then
            kill "$collector" 2>/dev/null || :
            wait "$collector" 2>/dev/null || :
        fi
        dmesg -n "$old_printk"
    }
    trap cleanup EXIT
    dmesg -n 4
    begin="ASR_T5_STREAM_BEGIN $out $label"
    end="ASR_T5_STREAM_END $out $label"
    cat /dev/kmsg > "$dest/kmsg.txt" 2> "$dest/kmsg-errors.log" &
    collector=$!
    printf '<6>%s\n' "$begin" > /dev/kmsg
    if [ -n "$mod" ]; then
        insmod "$mod" profile_detail=0
        test -c /dev/asr-projection-exec
    fi
    cat /proc/interrupts > "$dest/irq-before.txt"
    rc=0
    ASR_MIC_RECOGNIZER_LOG="$dest/recognizer.log" \
        ./mic-live-stream "$binary" "$graph" "$tokens" "$pcm" replay "$backend" \
        > "$dest/results.jsonl" 2> "$dest/ingest.log" || rc=$?
    cat /proc/interrupts > "$dest/irq-after.txt"
    printf '%s\n' "$rc" > "$dest/adapter.exit"
    if [ -n "$mod" ] && [ "$rc" = 0 ]; then
        rmmod asr_projection_exec
        unowned
    fi
    printf '<6>%s\n' "$end" > /dev/kmsg
    for attempt in 1 2 3 4 5; do
        grep -Fq "$end" "$dest/kmsg.txt" && break
        sleep 1
    done
    awk -F '[,;]' -v begin="$begin" -v end="$end" '
        index($0, begin) { seen=1; last=$2; next }
        seen && $1 ~ /^[0-9]+$/ { if ($2 != last+1) gap=1; last=$2 }
        index($0, end) { finished=seen; exit }
        seen && /;ASR_HYBRID / { sub(/^[^;]*;/, ""); print }
        END { if (!finished || gap) exit 1 }
    ' "$dest/kmsg.txt" > "$dest/kernel.log"
    test ! -s "$dest/kmsg-errors.log"
    if [ "$rc" -ne 0 ]; then tail -n 10 "$dest/recognizer.log" "$dest/ingest.log"; exit "$rc"; fi
    echo "$label PASS_PROCESS_EXIT"
)

unowned
verify 020
grep -qx applied "$audio/status"
cmp -s "$baseline/$original" "$fw/$original"
for mod in exec-t3.ko exec-t5.ko; do
    test "$(modinfo -F vermagic "$mod" | cut -d ' ' -f1)" = "$(uname -r)"
done
mkdir "$out"
printf '%s  %s\n' \
    68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a "$model" \
    82328cc4f12a4c19752b44ea1c466558b0bc209ba8d1aa7c078078ad4d71eca6 "$hybrid_model" \
    6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd "$tokens" \
    33961681750ef47caf94aeb877a28891de0feefa36857d7ce299aeec6999f4b2 "$base/runtime/libonnxruntime.so" \
    638c4e0da29fdb68b4acf4a89cf2fcb8cf6f823d9e0b567c33bedec103793607 "$pcm" \
    f616a2b52135d875be356db1a5cf1928319753c403fb689971910a10bd1b26ce "$fw/$original" \
    04aed241621cb9c13f2697ad2a67845859efc59c13c6f109815f77810dc6c712 "$fw/asr-t3-overlap16.bin" \
    64e28eedb0e558ae66a6d48c5a9778e83fdabec1742011e46df351415519988e "$fw/asr-t5-panel16.bin" \
    > "$out/inputs.sha256"
sha256sum -c "$out/inputs.sha256" > "$out/input-checks.log"
cp SHA256SUMS "$out/bundle.sha256"
sha256sum -c "$out/bundle.sha256" > "$out/bundle-checks.log"
printf 'threads=2\n' > "$out/thread-config.txt"
printf 'fabric_clock_hz=100000000\ndma_btt_bits=17\nprofile_stream=1\nprofile_projection=1\n' > "$out/profile-config.txt"
cat /proc/sys/kernel/random/boot_id > "$out/boot-id.txt"
record initial
export LD_LIBRARY_PATH="$base/runtime" ASR_PROFILE_STREAM=1 ASR_CPU_BENCH_THREADS=2 ASR_PROFILE_PROJECTION=1
unset ASR_PROJECTION_LEGACY_PACK ASR_WARM_SOCKET ASR_WARM_RESIDENT_LOG
trap finish EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
run_stream cpu "$root/asr-t3" CPU_ONLY "$model" ""
changed=1
switch asr-t3-overlap16.bin "$baseline/array16.dtbo" 021
record t3-before
restore_safe=0
run_stream t3 "$root/asr-t3" HYBRID "$hybrid_model" "$root/exec-t3.ko"
unowned
restore_safe=1
record t3-after
switch asr-t5-panel16.bin "$baseline/array16.dtbo" 021
record t5-before
restore_safe=0
run_stream t5 "$root/asr-t5" HYBRID "$hybrid_model" "$root/exec-t5.ko"
unowned
restore_safe=1
record t5-after
