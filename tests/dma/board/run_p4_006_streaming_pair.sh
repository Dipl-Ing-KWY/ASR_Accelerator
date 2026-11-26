#!/bin/sh
# Opt-in matched PCM replay on the Navigator. A sole board owner runs this script.
set -eu
if [ "$#" -ne 2 ] || [ "$2" != --run-streaming-pair ]; then
    echo "usage: $0 NEW_EVIDENCE_DIRECTORY --run-streaming-pair" >&2
    exit 2
fi
out=$1
case "$out" in /tmp/*) ;; *) exit 2 ;; esac
test "$(id -u)" = 0
test "$(uname -m)" = armv7l
test "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1
bundle=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
cd "$bundle"
base=/run/media/mmcblk0p1/p1-003-smoke
model=$base/model.int8.onnx
tokens=$base/tokens.txt
hybrid_model=/tmp/asr_fixed_hal03/model.offline.onnx
pcm=/tmp/asr_cpu_trace01/microphone.pcm32le
fw=/lib/firmware/asr
joint=$fw/asr-navigator-joint-probe.bin
array16=$fw/asr-navigator-16x16-projection.bin
mgr=/sys/class/fpga_manager/fpga0
over=/sys/kernel/config/device-tree/overlays
projection=$over/asr-projection-joint
audio=$over/asr-mic-live
mkdir "$out"
printf '%s  %s\n' \
    68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a "$model" \
    82328cc4f12a4c19752b44ea1c466558b0bc209ba8d1aa7c078078ad4d71eca6 "$hybrid_model" \
    6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd "$tokens" \
    33961681750ef47caf94aeb877a28891de0feefa36857d7ce299aeec6999f4b2 "$base/runtime/libonnxruntime.so" \
    638c4e0da29fdb68b4acf4a89cf2fcb8cf6f823d9e0b567c33bedec103793607 "$pcm" \
    f616a2b52135d875be356db1a5cf1928319753c403fb689971910a10bd1b26ce "$joint" \
    053e0d7e096ac79e47f9104e0d9b311219f9c8e5187738f6756f9bc36d427827 "$array16" \
    | sha256sum -c > "$out/input-checks.log"
sha256sum -c SHA256SUMS > "$out/bundle-checks.log"
printf 'threads=2\n' > "$out/thread-config.txt"
cat /proc/sys/kernel/random/boot_id > "$out/boot-id.txt"
export LD_LIBRARY_PATH="$base/runtime" ASR_PROFILE_STREAM=1 ASR_CPU_BENCH_THREADS=2
unset ASR_PROFILE_PROJECTION ASR_PROJECTION_LEGACY_PACK

unowned() {
    for module in asr_projection_exec asr_mic_live_probe asr_projection_replay asr_projection_full_replay; do
        test ! -d "/sys/module/$module" || return 1
    done
    test ! -e /dev/asr-projection-exec && test ! -e /dev/asr-mic-live
}

verify_fpga() {
    grep -qx operating "$mgr/state"
    grep -qx applied "$projection/status"
    test "$(basename "$(readlink /sys/bus/platform/devices/40400000.dma/driver)")" = xilinx-vdma
    od -b /sys/bus/platform/devices/40400000.dma/of_node/xlnx,sg-length-width |
        awk -v width="$1" 'NR==1 {if ($2 != "000" || $3 != "000" || $4 != "000" || $5 != width) exit 1; seen=1} END {if (!seen) exit 1}'
}

switch_fpga() {
    unowned
    if [ -d "$audio" ]; then rmdir "$audio"; fi
    rmdir "$projection"
    test ! -e /sys/bus/platform/devices/40400000.dma
    test ! -e /sys/bus/platform/devices/40410000.dma
    echo 0 > "$mgr/flags"
    echo "asr/$1" > "$mgr/firmware"
    grep -qx operating "$mgr/state"
    mkdir "$projection"
    cat "$2" > "$projection/dtbo"
    verify_fpga "$3"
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
    begin="ASR_ISSUE9_BEGIN $out $label"
    end="ASR_ISSUE9_END $out $label"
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
verify_fpga 020
grep -qx applied "$audio/status"
run_stream cpu "$bundle/asr-stream8" CPU_ONLY "$model" ""
run_stream array8 "$bundle/asr-stream8" HYBRID "$hybrid_model" "$bundle/exec8.ko"
switch_fpga asr-navigator-16x16-projection.bin "$bundle/array16.dtbo" 021
run_stream array16 "$bundle/asr-stream16" HYBRID "$hybrid_model" "$bundle/exec16.ko"
switch_fpga asr-navigator-joint-probe.bin "$bundle/joint.dtbo" 020
mkdir "$audio"
cat "$bundle/mic.dtbo" > "$audio/dtbo"
grep -qx applied "$audio/status"
unowned
echo BOARD_IDLE_JOINT_READY
