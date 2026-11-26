#!/bin/sh
# Run the exact same paced PCM on both backends of the Navigator test build.
set -eu
if [ "$#" -ne 2 ]; then
    echo 'usage: run_p6_002_hybrid_comparison.sh NEW_EVIDENCE_DIRECTORY 1|2' >&2
    exit 2
fi
out=$1
threads=$2
case "$threads" in 1|2) ;; *) exit 2 ;; esac
[ "$(id -u)" = 0 ] && [ "$(uname -m)" = armv7l ]
[ "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1 ]
dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
base=/run/media/mmcblk0p1/p1-003-smoke
model=$base/model.int8.onnx
tokens=$base/tokens.txt
hybrid_model=/tmp/asr_fixed_hal03/model.offline.onnx
pcm=/tmp/asr_cpu_trace01/microphone.pcm32le
joint=/lib/firmware/asr/asr-navigator-joint-probe.bin
mod="$dir/asr_projection_exec.ko"
checks() {
    printf '%s  %s\n' \
        68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a "$model" \
        82328cc4f12a4c19752b44ea1c466558b0bc209ba8d1aa7c078078ad4d71eca6 "$hybrid_model" \
        6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd "$tokens" \
        33961681750ef47caf94aeb877a28891de0feefa36857d7ce299aeec6999f4b2 "$base/runtime/libonnxruntime.so" \
        638c4e0da29fdb68b4acf4a89cf2fcb8cf6f823d9e0b567c33bedec103793607 "$pcm" \
        f616a2b52135d875be356db1a5cf1928319753c403fb689971910a10bd1b26ce "$joint" | sha256sum -c
}
mkdir -- "$out"
checks > "$out/input-checks.log"
grep -qx operating /sys/class/fpga_manager/fpga0/state
grep -qx applied /sys/kernel/config/device-tree/overlays/asr-projection-joint/status
grep -qx applied /sys/kernel/config/device-tree/overlays/asr-mic-live/status
[ ! -e /dev/asr-projection-exec ]
[ ! -d /sys/module/asr_mic_live_probe ] && [ ! -d /sys/module/asr_projection_full_replay ]
export LD_LIBRARY_PATH="$base/runtime" ASR_PROFILE_STREAM=1 ASR_CPU_BENCH_THREADS="$threads"
printf 'threads=%s\n' "$threads" > "$out/thread-config.txt"
cpu="$out/cpu"
hybrid="$out/hybrid"
mkdir "$cpu" "$hybrid"
if "$dir/asr-sherpa-hybrid" HYBRID "$model" "$tokens" - </dev/null > "$out/wrong-model.stdout" 2> "$out/wrong-model.log"; then
    echo 'HYBRID accepted the original CPU model' >&2
    exit 1
fi
grep -Fq 'HYBRID model or tokens identity mismatch' "$out/wrong-model.log"
if "$dir/asr-sherpa-hybrid" HYBRID "$hybrid_model" "$tokens" - </dev/null > "$out/no-device.stdout" 2> "$out/no-device.log"; then
    echo 'HYBRID accepted an unavailable device' >&2
    exit 1
fi
grep -Fq '/dev/asr-projection-exec' "$out/no-device.log"
test ! -s "$out/wrong-model.stdout" && test ! -s "$out/no-device.stdout"
ASR_MIC_RECOGNIZER_LOG="$cpu/recognizer.log" \
    "$dir/mic-live-stream" "$dir/asr-sherpa-hybrid" "$model" "$tokens" "$pcm" replay CPU_ONLY \
    > "$cpu/results.jsonl" 2> "$cpu/ingest.log"
echo 'CPU_ONLY run completed'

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
begin="ASR_HYBRID_BEGIN out=$out"
end="ASR_HYBRID_END out=$out"
cat /dev/kmsg > "$hybrid/kmsg.txt" 2> "$hybrid/kmsg-errors.log" &
collector=$!
printf '<6>%s\n' "$begin" > /dev/kmsg
insmod "$mod"
test -c /dev/asr-projection-exec
cat /proc/interrupts > "$hybrid/irq-before.txt"
rc=0
ASR_MIC_RECOGNIZER_LOG="$hybrid/recognizer.log" \
    "$dir/mic-live-stream" "$dir/asr-sherpa-hybrid" "$hybrid_model" "$tokens" "$pcm" replay HYBRID \
    > "$hybrid/results.jsonl" 2> "$hybrid/ingest.log" || rc=$?
cat /proc/interrupts > "$hybrid/irq-after.txt"
printf '%s\n' "$rc" > "$hybrid/adapter.exit"
if [ "$rc" = 0 ]; then
    rmmod asr_projection_exec
    test ! -e /dev/asr-projection-exec
fi
printf '<6>%s\n' "$end" > /dev/kmsg
for attempt in 1 2 3 4 5; do
    grep -Fq "$end" "$hybrid/kmsg.txt" && break
    sleep 1
done
awk -F '[,;]' -v begin="$begin" -v end="$end" '
    index($0, begin) { seen=1; last=$2; next }
    seen && $1 ~ /^[0-9]+$/ { if ($2 != last+1) gap=1; last=$2 }
    index($0, end) { finished=seen; exit }
    seen && /;ASR_HYBRID / { sub(/^[^;]*;/, ""); print }
    END { if (!finished || gap) exit 1 }
' "$hybrid/kmsg.txt" > "$hybrid/kernel.log"
test ! -s "$hybrid/kmsg-errors.log"
if [ "$rc" -ne 0 ]; then
    tail -n 10 "$hybrid/ingest.log" "$hybrid/recognizer.log" >&2
    exit "$rc"
fi
echo 'HYBRID run completed and executor unloaded'
