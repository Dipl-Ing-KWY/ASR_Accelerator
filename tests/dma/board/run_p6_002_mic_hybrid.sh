#!/bin/sh
# Capture a live MIC stream through HYBRID, then replay the archived PCM on CPU.
set -eu
case ${1-} in
    short) short=1; periods=2 ;;
    live) short=0; periods=224 ;;
    *) echo 'usage: run_p6_002_mic_hybrid.sh short|live NEW_EVIDENCE_DIR [8|16]' >&2; exit 2 ;;
esac
test "$#" -eq 2 || test "$#" -eq 3 || exit 2
test "$(id -u)" = 0
test "$(uname -m)" = armv7l
array_side=${3-8}
dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out=$2/$1
[ ! -e "$out" ] || { echo "evidence path already exists: $out" >&2; exit 2; }
mkdir -p -- "$(dirname -- "$out")"
mkdir -- "$out"
base=/run/media/mmcblk0p1/p1-003-smoke
model=$base/model.int8.onnx
hybrid_model=/tmp/asr_fixed_hal03/model.offline.onnx
tokens=$base/tokens.txt
joint=/lib/firmware/asr/asr-navigator-joint-probe.bin
hybrid="$dir/asr-sherpa-hybrid"
feeder="$dir/mic-live-stream"
projection="$dir/asr_projection_exec.ko"
mic="$dir/asr_mic_live_probe.ko"
case "$array_side" in
    8) works=96; btt_octal=020 ;;
    16) works=24; btt_octal=021; joint=/lib/firmware/asr/asr-navigator-mic-16x16.bin ;;
    *) exit 2 ;;
esac
test -r "$model" && test -r "$hybrid_model" && test -r "$tokens"
test -x "$hybrid" && test -x "$feeder"
test -r "$projection" && test -r "$mic" && test -r "$joint"

# Bind this run to the fixed board image and the prepack runtime staged beside
# the runner. The kernel mode is intentionally CPU_ONLY: it describes capture.
printf '%s  %s\n' \
    68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a "$model" \
    82328cc4f12a4c19752b44ea1c466558b0bc209ba8d1aa7c078078ad4d71eca6 "$hybrid_model" \
    6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd "$tokens" \
    33961681750ef47caf94aeb877a28891de0feefa36857d7ce299aeec6999f4b2 "$base/runtime/libonnxruntime.so" \
    | sha256sum -c > "$out/input-checks.log"
if [ "$array_side" = 16 ]; then
    (cd "$dir"; sha256sum -c SHA256SUMS) >> "$out/input-checks.log"
    cmp -s "$dir/asr-navigator-mic-16x16.bin" "$joint"
    printf '%s: OK\n' "$joint" >> "$out/input-checks.log"
else
    printf '%s  %s\n' \
    f616a2b52135d875be356db1a5cf1928319753c403fb689971910a10bd1b26ce "$joint" \
    dec8fb9ba80033f712cde0b5eebc53f15648968aab451e543f14566400c4baf6 "$hybrid" \
    62ce620edc5614d67cb3869f18986e5619cf806d867fc5dc4e9ec9280ee7f1f8 "$feeder" \
    d950d4831513681e7f9945b1ef3dd0303a3b99358f065603d1912511a371328b "$projection" \
    2651ad7deb3a1d4adab9e452012387ad66cf743fd886c881b240198985d2727b "$mic" \
    | sha256sum -c >> "$out/input-checks.log"
fi
grep -qx operating /sys/class/fpga_manager/fpga0/state
grep -qx applied /sys/kernel/config/device-tree/overlays/asr-projection-joint/status
grep -qx applied /sys/kernel/config/device-tree/overlays/asr-mic-live/status
test "$(basename "$(readlink /sys/bus/platform/devices/40410000.dma/driver)")" = xilinx-vdma
od -b /sys/bus/platform/devices/40400000.dma/of_node/xlnx,sg-length-width |
    awk -v width="$btt_octal" 'NR==1 {if ($2 != "000" || $3 != "000" || $4 != "000" || $5 != width) exit 1; seen=1} END {if (!seen) exit 1}'
test ! -e /dev/asr-projection-exec
test ! -d /sys/module/asr_projection_exec
test ! -d /sys/module/asr_mic_live_probe
test ! -d /sys/module/asr_projection_full_replay
printf '{"capture_mode":"%s","periods":%s,"period_samples":4096,"driver_mode":"CPU_ONLY","requested_backend":"HYBRID","actual_ort_backend":1}\n' \
    "$1" "$periods" > "$out/runner.json"
mic_unloaded=false
projection_unloaded=false
export LD_LIBRARY_PATH="$base/runtime" ASR_PROFILE_STREAM=1 ASR_CPU_BENCH_THREADS=2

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
begin="ASR_P6002_MIC_BEGIN out=$out"
end="ASR_P6002_MIC_END out=$out"
(
    run_started=0
    while IFS= read -r line; do
        printf '%s\n' "$line" >> "$out/kmsg.txt"
        case "$line" in
            *"$begin"*) run_started=1 ;;
        esac
        [ "$run_started" = 1 ] || continue
        case "$line" in
            *';ASR_MIC START '* )
                printf 'ASR_STIMULUS_START mode=%s\n' "$1" | tee -a "$out/stimulus-cues.log"
                ;;
            *';ASR_MIC SOURCE_CLOSED '* )
                printf 'ASR_STIMULUS_STOP mode=%s\n' "$1" | tee -a "$out/stimulus-cues.log"
                ;;
        esac
    done
) < /dev/kmsg 2> "$out/kmsg-errors.log" &
collector=$!
printf '<6>%s\n' "$begin" > /dev/kmsg
if [ "$array_side" = 16 ]; then
    insmod "$projection" profile_work_windows=1
else
    insmod "$projection"
fi
test -c /dev/asr-projection-exec
insmod "$mic" enable=1 short_capture="$short"
cat /proc/interrupts > "$out/irq-before.txt"

rc=0
ASR_MIC_RECOGNIZER_LOG="$out/recognizer.log" \
    "$feeder" "$hybrid" "$hybrid_model" "$tokens" "$out/capture.pcm32le" "$1" HYBRID \
    > "$out/results.jsonl" 2> "$out/ingest.log" || rc=$?
cat /proc/interrupts > "$out/irq-after.txt"
printf '<6>%s\n' "$end" > /dev/kmsg
for attempt in 1 2 3 4 5; do
    grep -Fq "$end" "$out/kmsg.txt" && break
    sleep 1
done
if ! awk -F '[,;]' -v begin="$begin" -v end="$end" '
    index($0, begin) { seen=1; last=$2; next }
    seen && $1 ~ /^[0-9]+$/ { if ($2 != last+1) gap=1; last=$2 }
    index($0, end) { finished=seen; exit }
    seen && /;ASR_(MIC|HYBRID) / { sub(/^[^;]*;/, ""); print }
    END { if (!finished || gap) exit 1 }
' "$out/kmsg.txt" > "$out/kernel.log"; then
    echo 'Kernel event stream incomplete or has sequence gaps.' >&2
    rc=1
fi
if [ -s "$out/kmsg-errors.log" ]; then
    echo 'Kernel event stream reported read errors.' >&2
    rc=1
fi
if [ -f "$out/capture.pcm32le" ]; then
    sha256sum "$out/capture.pcm32le" | awk '{print $1}' > "$out/capture.sha256"
fi
printf '%s\n' "$rc" > "$out/adapter.exit"
if grep -Eq '(^|[[:space:]])ASR_MIC STOP .* safe=1 ' "$out/kernel.log"; then
    if rmmod asr_mic_live_probe; then
        test ! -d /sys/module/asr_mic_live_probe
        mic_unloaded=true
    else
        echo 'Microphone module remains loaded after safe-stop proof.' >&2
        rc=1
    fi
else
    echo 'Preserving microphone module pending ASR_MIC STOP safe=1 evidence.' >&2
    rc=1
fi
if [ "$rc" = 0 ] && grep -q 'ASR_HYBRID M5_READY ' "$out/kernel.log" && \
   { [ "$1" = short ] || { grep -Eq "ASR_HYBRID M5 job_id=.* works=$works tx=$works rx=$works m6=$works irq_done=$works irq_error=0" "$out/kernel.log" && grep -q 'ASR_HYBRID_HAL job_id=' "$out/recognizer.log"; }; }; then
    if rmmod asr_projection_exec; then
        test ! -e /dev/asr-projection-exec
        test ! -d /sys/module/asr_projection_exec
        projection_unloaded=true
    else
        echo 'Projection executor did not unload cleanly.' >&2
        rc=1
    fi
else
    echo 'Preserving projection executor without successful application and M5/HAL evidence.' >&2
    rc=1
fi
printf '%s\n' "$rc" > "$out/adapter.exit"

capture_sha256=
if [ -f "$out/capture.sha256" ]; then capture_sha256=$(cat "$out/capture.sha256"); fi
printf '{"capture_mode":"%s","periods":%s,"period_samples":4096,"driver_mode":"CPU_ONLY","requested_backend":"HYBRID","actual_ort_backend":1,"array_side":%s,"capture_sha256":"%s","source_capture_sha256":"%s","mic_module_unloaded":%s,"projection_module_unloaded":%s}\n' \
    "$1" "$periods" "$array_side" "$capture_sha256" "$capture_sha256" "$mic_unloaded" "$projection_unloaded" > "$out/runner.json"

if [ "$1" = live ] && [ "$rc" = 0 ] && [ -f "$out/capture.pcm32le" ] && [ -s "$out/capture.pcm32le" ]; then
    mkdir "$out/cpu-replay"
    printf '{"requested_backend":"CPU_ONLY","actual_ort_backend":0,"source_capture_sha256":"%s","replay_input":"../capture.pcm32le"}\n' \
        "$(cat "$out/capture.sha256")" > "$out/cpu-replay/runner.json"
    ASR_MIC_RECOGNIZER_LOG="$out/cpu-replay/recognizer.log" \
        "$feeder" "$hybrid" "$model" "$tokens" "$out/capture.pcm32le" replay CPU_ONLY \
        > "$out/cpu-replay/results.jsonl" 2> "$out/cpu-replay/ingest.log" || rc=1
fi
printf '%s\n' "$rc" > "$out/adapter.exit"
exit "$rc"
