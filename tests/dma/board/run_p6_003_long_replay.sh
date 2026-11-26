#!/bin/sh
# One continuous recognizer session per backend; input is a locked MIC archive.
set -eu
[ "$#" -eq 3 ] || { echo 'usage: run_p6_003_long_replay.sh BUNDLE PCM_ARCHIVE NEW_EVIDENCE_DIR' >&2; exit 2; }
bundle=$1
source_pcm=$2
out=$3
base=/run/media/mmcblk0p1/p1-003-smoke
derived=/tmp/asr_fixed_hal03/model.offline.onnx
feeder="$bundle/mic-live-stream-p6003"
recognizer="$bundle/asr-sherpa-hybrid"
module="$bundle/asr_projection_exec.ko"
joint=/lib/firmware/asr/asr-navigator-joint-probe.bin
[ "$(id -u)" = 0 ] && [ "$(uname -m)" = armv7l ]
test ! -e /dev/asr-mic-live && test ! -e /dev/asr-projection-exec
grep -qx operating /sys/class/fpga_manager/fpga0/state
grep -qx applied /sys/kernel/config/device-tree/overlays/asr-projection-joint/status
mkdir -- "$out"
printf '%s  %s\n' \
    f82f9c1222a7c79e03a9a8e65e87f8e21550fd51b707cfdcda5f0c786b30a62d "$source_pcm" \
    68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a "$base/model.int8.onnx" \
    82328cc4f12a4c19752b44ea1c466558b0bc209ba8d1aa7c078078ad4d71eca6 "$derived" \
    6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd "$base/tokens.txt" \
    33961681750ef47caf94aeb877a28891de0feefa36857d7ce299aeec6999f4b2 "$base/runtime/libonnxruntime.so" \
    dec8fb9ba80033f712cde0b5eebc53f15648968aab451e543f14566400c4baf6 "$recognizer" \
    d950d4831513681e7f9945b1ef3dd0303a3b99358f065603d1912511a371328b "$module" \
    f616a2b52135d875be356db1a5cf1928319753c403fb689971910a10bd1b26ce "$joint" |
    sha256sum -c > "$out/input-checks.log"
sha256sum "$feeder" > "$out/feeder.sha256"
pcm="$out/four-copies.pcm32le"
cat "$source_pcm" "$source_pcm" "$source_pcm" "$source_pcm" > "$pcm"
test "$(wc -c < "$pcm")" -eq 14680064
sha256sum "$pcm" > "$out/replay.sha256"
printf 'threads=2\n' > "$out/thread-config.txt"
cat /proc/meminfo > "$out/mem-before.txt"
export LD_LIBRARY_PATH="$base/runtime" ASR_PROFILE_STREAM=1 ASR_CPU_BENCH_THREADS=2
unset ASR_PROFILE_PROJECTION ASR_PROJECTION_LEGACY_PACK

run_stream() {
    mode=$1
    model=$2
    run=$3
    ASR_MIC_RECOGNIZER_LOG="$run/recognizer.log" \
        "$feeder" "$recognizer" "$model" "$base/tokens.txt" "$pcm" replay "$mode" 896 \
        > "$run/results.jsonl" 2> "$run/ingest.log" &
    feeder_pid=$!
    printf 'uptime_ms,pid,vmrss_kib,vmhwm_kib,threads\n' > "$run/process.csv"
    while kill -0 "$feeder_pid" 2>/dev/null; do
        child=$(awk -v pp="$feeder_pid" '$1=="PPid:" && $2==pp {print FILENAME; exit}' \
            /proc/[0-9]*/status 2>/dev/null || :)
        if [ -n "$child" ] && [ -r "$child" ]; then
            tick=$(awk '{printf "%.0f", $1 * 1000}' /proc/uptime)
            awk -v t="$tick" '
                $1=="Pid:" {pid=$2} $1=="VmRSS:" {rss=$2} $1=="VmHWM:" {hwm=$2} $1=="Threads:" {threads=$2}
                END {if (pid!="" && rss!="" && hwm!="" && threads!="") printf "%s,%s,%s,%s,%s\n",t,pid,rss,hwm,threads}
            ' "$child" >> "$run/process.csv" 2>/dev/null || :
        fi
        sleep 2
    done
    rc=0
    wait "$feeder_pid" || rc=$?
    printf '%s\n' "$rc" > "$run/adapter.exit"
    return "$rc"
}

mkdir "$out/cpu" "$out/hybrid"
run_stream CPU_ONLY "$base/model.int8.onnx" "$out/cpu"
echo 'ASR_P6003_LONG CPU_ONLY completed'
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
cat /dev/kmsg > "$out/hybrid/kmsg.txt" 2> "$out/hybrid/kmsg-errors.log" &
collector=$!
begin="ASR_P6003_LONG_BEGIN out=$out"
end="ASR_P6003_LONG_END out=$out"
printf '<6>%s\n' "$begin" > /dev/kmsg
insmod "$module"
test -c /dev/asr-projection-exec
cat /proc/interrupts > "$out/hybrid/irq-before.txt"
rc=0
run_stream HYBRID "$derived" "$out/hybrid" || rc=$?
cat /proc/interrupts > "$out/hybrid/irq-after.txt"
if [ "$rc" -eq 0 ]; then
    rmmod asr_projection_exec
    test ! -e /dev/asr-projection-exec
fi
printf '<6>%s\n' "$end" > /dev/kmsg
for attempt in 1 2 3 4 5; do
    grep -Fq "$end" "$out/hybrid/kmsg.txt" && break
    sleep 1
done
awk -F '[,;]' -v begin="$begin" -v end="$end" '
    index($0, begin) { seen=1; last=$2; next }
    seen && $1 ~ /^[0-9]+$/ { if ($2 != last+1) gap=1; last=$2 }
    index($0, end) { finished=seen; exit }
    seen && /;ASR_HYBRID / { sub(/^[^;]*;/, ""); print }
    END { if (!finished || gap) exit 1 }
' "$out/hybrid/kmsg.txt" > "$out/hybrid/kernel.log"
test ! -s "$out/hybrid/kmsg-errors.log"
cat /proc/meminfo > "$out/mem-after.txt"
sha256sum -c "$out/replay.sha256" > "$out/replay-recheck.log"
if [ "$rc" -eq 0 ]; then echo 'ASR_P6003_LONG HYBRID completed and released'; fi
exit "$rc"
