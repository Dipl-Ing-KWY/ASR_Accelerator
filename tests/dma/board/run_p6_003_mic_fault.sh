#!/bin/sh
# Inject a controlled recognizer-process failure during a real finite MIC capture.
# This tests client failure propagation and safe capture stop only; it does not
# prove PL/DMA recovery for an in-flight projection.
set -eu
[ "$#" -eq 1 ] && [ "$(id -u)" = 0 ] && [ "$(uname -m)" = armv7l ] || {
    echo 'usage: run_p6_003_mic_fault.sh NEW_EVIDENCE_DIR (root on ARMv7 board)' >&2
    exit 2
}
dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out=$1/mic-recognizer-kill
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
test -r "$model" && test -r "$hybrid_model" && test -r "$tokens"
test -x "$hybrid" && test -x "$feeder"
test -r "$projection" && test -r "$mic" && test -r "$joint"
printf '%s  %s\n' \
    68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a "$model" \
    82328cc4f12a4c19752b44ea1c466558b0bc209ba8d1aa7c078078ad4d71eca6 "$hybrid_model" \
    6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd "$tokens" \
    33961681750ef47caf94aeb877a28891de0feefa36857d7ce299aeec6999f4b2 "$base/runtime/libonnxruntime.so" \
    f616a2b52135d875be356db1a5cf1928319753c403fb689971910a10bd1b26ce "$joint" \
    dec8fb9ba80033f712cde0b5eebc53f15648968aab451e543f14566400c4baf6 "$hybrid" \
    62ce620edc5614d67cb3869f18986e5619cf806d867fc5dc4e9ec9280ee7f1f8 "$feeder" \
    d950d4831513681e7f9945b1ef3dd0303a3b99358f065603d1912511a371328b "$projection" \
    2651ad7deb3a1d4adab9e452012387ad66cf743fd886c881b240198985d2727b "$mic" \
    | sha256sum -c > "$out/input-checks.log"
grep -qx operating /sys/class/fpga_manager/fpga0/state
grep -qx applied /sys/kernel/config/device-tree/overlays/asr-projection-joint/status
grep -qx applied /sys/kernel/config/device-tree/overlays/asr-mic-live/status
test "$(basename "$(readlink /sys/bus/platform/devices/40410000.dma/driver)")" = xilinx-vdma
test ! -e /dev/asr-projection-exec
test ! -d /sys/module/asr_projection_exec
test ! -d /sys/module/asr_mic_live_probe
test ! -d /sys/module/asr_projection_full_replay
printf '{"scenario":"terminate_recognizer_after_mic_start_and_first_hybrid_job","capture_mode":"live","periods":224,"period_samples":4096,"driver_mode":"CPU_ONLY","requested_backend":"HYBRID","actual_ort_backend":1,"expected_client_result":"failure_no_final_no_fallback","hardware_recovery_claim":"not_proven"}\n' > "$out/runner.json"
mic_unloaded=false
export LD_LIBRARY_PATH="$base/runtime" ASR_PROFILE_STREAM=1 ASR_CPU_BENCH_THREADS=2
read -r old_printk rest </proc/sys/kernel/printk
collector= feeder_pid= child_pid=
cleanup() {
    if [ -n "$child_pid" ]; then
        kill -TERM "$child_pid" 2>/dev/null || :
    fi
    if [ -n "$feeder_pid" ] && kill -0 "$feeder_pid" 2>/dev/null; then
        kill -TERM "$feeder_pid" 2>/dev/null || :
        wait "$feeder_pid" 2>/dev/null || :
    fi
    if [ -n "$collector" ]; then
        kill "$collector" 2>/dev/null || :
        wait "$collector" 2>/dev/null || :
    fi
    dmesg -n "$old_printk"
}
trap cleanup EXIT HUP INT TERM
dmesg -n 4
begin="ASR_P6003_MIC_BEGIN out=$out"
end="ASR_P6003_MIC_END out=$out"
(
    run_started=0
    while IFS= read -r line; do
        printf '%s\n' "$line" >> "$out/kmsg.txt"
        case "$line" in *"$begin"*) run_started=1 ;; esac
        [ "$run_started" = 1 ] || continue
        case "$line" in
            *';ASR_MIC START '* ) printf 'ASR_STIMULUS_START mode=live\n' >> "$out/stimulus-cues.log" ;;
            *';ASR_MIC SOURCE_CLOSED '* ) printf 'ASR_STIMULUS_STOP mode=live\n' >> "$out/stimulus-cues.log" ;;
        esac
    done
) < /dev/kmsg 2> "$out/kmsg-errors.log" &
collector=$!
printf '<6>%s\n' "$begin" > /dev/kmsg
insmod "$projection"
test -c /dev/asr-projection-exec
insmod "$mic" enable=1 short_capture=0
cat /proc/interrupts > "$out/irq-before.txt"

# Start the verified production feeder and recognizer. Once kernel START and a
# real HYBRID/M5 job are both visible, terminate only the feeder-owned child.
ASR_MIC_RECOGNIZER_LOG="$out/recognizer.log" \
    "$feeder" "$hybrid" "$hybrid_model" "$tokens" "$out/capture.pcm32le" live HYBRID \
    > "$out/results.jsonl" 2> "$out/ingest.log" &
feeder_pid=$!
fault_sent=false
attempt=0
while [ "$attempt" -lt 900 ]; do
    attempt=$((attempt + 1))
    if grep -qx 'ASR_STIMULUS_START mode=live' "$out/stimulus-cues.log" 2>/dev/null && \
       grep -q '^ASR_HYBRID_HAL job_id=' "$out/recognizer.log" 2>/dev/null; then
        grep -qx 'ASR_STIMULUS_STOP mode=live' "$out/stimulus-cues.log" 2>/dev/null && {
            echo 'MIC source already closed before fault trigger; refusing late injection.' >&2
            break
        }
        children=
        for status in /proc/[0-9]*/status; do
            [ -r "$status" ] || continue
            pid=${status#/proc/}; pid=${pid%/status}
            ppid=$(awk '$1 == "PPid:" { print $2; exit }' "$status" 2>/dev/null) || continue
            [ "$ppid" = "$feeder_pid" ] || continue
            children="$children $pid"
        done
        set -- $children
        [ "$#" -eq 1 ] || { echo 'Expected one direct recognizer child; refusing ambiguous kill.' >&2; break; }
        candidate_pid=$1
        tr '\000' ' ' < "/proc/$candidate_pid/cmdline" > "$out/child-cmdline.txt" || break
        grep -Fq "$hybrid" "$out/child-cmdline.txt" || { echo 'Child identity mismatch; refusing kill.' >&2; break; }
        child_pid=$candidate_pid
        printf 'fault=SIGTERM target=feeder-owned-recognizer pid=%s after=MIC_START+HYBRID_HAL local_runtime_signal_handler=none\n' "$child_pid" > "$out/fault-injection.log"
        fault_marker="ASR_P6003_FAULT out=$out pid=$child_pid trigger=MIC_START+HYBRID_HAL action=SIGTERM"
        printf '<3>%s\n' "$fault_marker" > /dev/kmsg
        kill -TERM "$child_pid"
        fault_sent=true
        break
    fi
    kill -0 "$feeder_pid" 2>/dev/null || break
    sleep 0.1
done
if [ "$fault_sent" != true ]; then
    echo 'Timed out or could not prove target identity before injecting fault.' >&2
    rc=1
else
    rc=0
fi
feed_status=0
wait "$feeder_pid" || feed_status=$?
feeder_pid=
child_pid=
printf '%s\n' "$feed_status" > "$out/feeder.exit"
cat /proc/interrupts > "$out/irq-after.txt"
printf '<6>%s\n' "$end" > /dev/kmsg
for attempt in 1 2 3 4 5; do grep -Fq "$end" "$out/kmsg.txt" && break; sleep 1; done

if ! grep -Fq ';ASR_MIC START ' "$out/kmsg.txt"; then echo 'Real MIC recording start was not observed.' >&2; rc=1; fi
if [ -n "${fault_marker-}" ] && ! grep -Fq "$fault_marker" "$out/kmsg.txt"; then
    echo 'Run-scoped fault marker missing from captured kernel log.' >&2; rc=1
fi
if ! grep -Fq ';ASR_MIC SOURCE_CLOSED ' "$out/kmsg.txt"; then echo 'MIC source close was not observed.' >&2; rc=1; fi
if ! grep -q '^MIC_FAIL ' "$out/ingest.log"; then echo 'Feeder did not report explicit recognizer/pipe failure.' >&2; rc=1; fi
if grep -Eq '"type":"final"|"final"[[:space:]]*:' "$out/results.jsonl"; then echo 'Faulted run published a final result.' >&2; rc=1; fi
if grep -Eiq 'fallback|mode_switch[^[:alnum:]]*CPU_ONLY' "$out/ingest.log" "$out/recognizer.log" "$out/results.jsonl"; then echo 'Unexpected fallback evidence.' >&2; rc=1; fi
if [ -f "$out/capture.pcm32le" ]; then sha256sum "$out/capture.pcm32le" > "$out/capture.sha256"; fi
if ! awk -F '[,;]' -v begin="$begin" -v end="$end" '
    index($0, begin) { seen=1; last=$2; next }
    seen && $1 ~ /^[0-9]+$/ { if ($2 != last+1) gap=1; last=$2 }
    index($0, end) { finished=seen; exit }
    seen && /;ASR_(MIC|HYBRID) / { sub(/^[^;]*;/, ""); print }
    END { if (!finished || gap) exit 1 }
' "$out/kmsg.txt" > "$out/kernel.log"; then
    echo 'Kernel event stream incomplete or has sequence gaps.' >&2; rc=1
fi
[ ! -s "$out/kmsg-errors.log" ] || { echo 'Kernel event collector reported errors.' >&2; rc=1; }

# User process completion closes its MIC/archive descriptors. Unload only with
# actual kernel safe-stop proof; on missing proof retain the module and report it.
if grep -Eq '(^|[[:space:]])ASR_MIC STOP .* safe=1 ' "$out/kernel.log"; then
    if rmmod asr_mic_live_probe; then test ! -d /sys/module/asr_mic_live_probe; mic_unloaded=true
    else echo 'MIC module remains loaded after safe-stop proof.' >&2; rc=1; fi
else
    echo 'Preserving MIC module: ASR_MIC STOP safe=1 proof missing.' >&2; rc=1
fi
# The fault may have interrupted a projection or its recovery. Keep the PL
# executor loaded; process exit and MIC stop do not prove DMA recovery/quiescence.
printf 'projection_module=retained reason=inflight_PL_DMA_recovery_unproven\n' > "$out/module-retention.log"
printf '{"scenario":"terminate_recognizer_after_mic_start_and_first_hybrid_job","capture_mode":"live","periods":224,"period_samples":4096,"driver_mode":"CPU_ONLY","requested_backend":"HYBRID","actual_ort_backend":1,"fault_sent":%s,"feeder_exit":%s,"mic_module_unloaded":%s,"projection_module_unloaded":false,"hardware_recovery_claim":"not_proven"}\n' \
    "$fault_sent" "$feed_status" "$mic_unloaded" > "$out/runner.json"
if [ "$fault_sent" != true ] || [ "$feed_status" -eq 0 ]; then rc=1; fi
printf '%s\n' "$rc" > "$out/adapter.exit"
exit "$rc"
