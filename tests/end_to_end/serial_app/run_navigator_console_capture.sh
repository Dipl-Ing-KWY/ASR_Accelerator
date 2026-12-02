#!/bin/sh
# Stage A on an already loaded Navigator audio overlay. Stdout stays on ttyPS0.
set -eu
test "$#" -eq 2 || test "$#" -eq 3
bundle=$1
out=$2
mode=${3-console-demo}
case "$mode" in console-demo|capture-only|voice-capture) ;; *) exit 2 ;; esac
case "$bundle:$out" in /tmp/*:/tmp/*) ;; *) exit 2 ;; esac
test "$(id -u)" = 0
test "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1
base=/run/media/mmcblk0p1/p1-003-smoke
model=$base/model.int8.onnx
tokens=$base/tokens.txt
grep -qx operating /sys/class/fpga_manager/fpga0/state
overlay=asr-mic-live
if [ "$mode" = voice-capture ]; then
    overlay=p9-audio-rx
    test -n "${ASR_WARM_SOCKET-}"
fi
grep -qx applied "/sys/kernel/config/device-tree/overlays/$overlay/status"
test "$(basename "$(readlink /sys/bus/platform/devices/40410000.dma/driver)")" = xilinx-vdma
test ! -e /dev/asr-mic-live
test ! -e /dev/asr-projection-exec
test -x "$bundle/mic-live-stream" && test -x "$bundle/asr-sherpa-hybrid" || {
    echo 'Stage A executables require mode 0755 before capture' >&2
    exit 126
}
mkdir "$out"
(cd "$bundle"; sha256sum -c SHA256SUMS) > "$out/bundle-checks.log"
printf '%s  %s\n' \
    68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a "$model" \
    6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd "$tokens" \
    33961681750ef47caf94aeb877a28891de0feefa36857d7ce299aeec6999f4b2 "$base/runtime/libonnxruntime.so" \
    | sha256sum -c > "$out/inputs.log"
cat /proc/sys/kernel/random/boot_id > "$out/boot-id"
read -r old_printk rest </proc/sys/kernel/printk
collector=
trap 'if [ -n "$collector" ]; then kill "$collector" 2>/dev/null || :; wait "$collector" 2>/dev/null || :; fi; dmesg -n "$old_printk"' EXIT
dmesg -n 4
begin="P8_SERIAL_BEGIN $out"
end="P8_SERIAL_END $out"
(
    active=0
    while IFS= read -r line; do
        printf '%s\n' "$line" >> "$out/kmsg.txt"
        case "$line" in *"$begin"*) active=1 ;; esac
        case "$active:$line" in
            1:*';ASR_MIC START '*)
                if [ "$mode" = voice-capture ]; then
                    printf '%s\n' "${line#*;}" > "$out/capture-started"
                    printf 'P9_MIC_STARTED\n'
                    exit 0
                fi
                printf 'P8_AUDIO_START\n' > "$out/capture-started"
                if [ "$mode" = console-demo ]; then printf 'P8_AUDIO_START\n'; fi
                ;;
        esac
    done
) < /dev/kmsg 2> "$out/kmsg-errors.log" &
collector=$!
printf '<6>%s\n' "$begin" > /dev/kmsg
cat /proc/interrupts > "$out/irq-before.txt"
insmod "$bundle/asr_mic_live_probe.ko" enable=1 short_capture=0
test -c /dev/asr-mic-live

export LD_LIBRARY_PATH="$base/runtime" ASR_PROFILE_STREAM=1 ASR_CPU_BENCH_THREADS=2
mkfifo "$out/results.fifo"
tee "$out/results.jsonl" < "$out/results.fifo" &
relay=$!
rc=0
ASR_MIC_RECOGNIZER_LOG="$out/recognizer.log" \
    "$bundle/mic-live-stream" "$bundle/asr-sherpa-hybrid" "$model" "$tokens" \
    "$out/capture.pcm32le" live CPU_ONLY > "$out/results.fifo" 2> "$out/ingest.log" || rc=$?
wait "$relay" || rc=1
rm "$out/results.fifo"
cat /proc/interrupts > "$out/irq-after.txt"
printf '%s\n' "$rc" > "$out/adapter.exit"
if [ "$mode" = voice-capture ]; then
    # The driver can log a burst of 224 completions faster than a shell can
    # drain the kmsg ring. Save START separately and bind the later STOP
    # to it by the driver's monotonic timestamp. The adapter checks every
    # period and only reports EOF when the driver's stop completion succeeds.
    start=$(sed -n 's/^ASR_MIC START t_ns=\([0-9]*\) .*/\1/p' "$out/capture-started")
    case "$start" in ''|*[!0-9]*) exit 1 ;; esac
    dmesg | awk -v start="$start" '
        /^ASR_MIC STOP t_ns=/ { split($3, t, "="); if (t[2]+0 >= start+0) print }
    ' > "$out/kernel-stop.log"
    test "$(wc -l < "$out/kernel-stop.log")" -eq 1
    grep -Eq '^ASR_MIC STOP .* safe=1 result=0 ' "$out/kernel-stop.log"
    cat "$out/capture-started" "$out/kernel-stop.log" > "$out/kernel.log"
    test ! -s "$out/kmsg-errors.log"
else
printf '<6>%s\n' "$end" > /dev/kmsg
for attempt in 1 2 3 4 5; do
    grep -Fq "$end" "$out/kmsg.txt" && break
    sleep 1
done
awk -F '[,;]' -v begin="$begin" -v end="$end" '
    index($0, begin) { seen=1; last=$2; next }
    seen && $1 ~ /^[0-9]+$/ { if ($2 != last+1) gap=1; last=$2 }
    index($0, end) { finished=seen; exit }
    seen && /;ASR_MIC / { sub(/^[^;]*;/, ""); print }
    END { if (!finished || gap) exit 1 }
' "$out/kmsg.txt" > "$out/kernel.log"
test ! -s "$out/kmsg-errors.log"
if grep -q '^ASR_MIC CONFIG ' "$out/kernel.log"; then
    # A failed inference session may still have drained the finite DMA safely.
    grep -Eq '^ASR_MIC STOP .* safe=1 ' "$out/kernel.log"
elif [ "$rc" -eq 0 ] || grep -Eq '^ASR_MIC (ARM|START|PERIOD|STOP) ' "$out/kernel.log"; then
    exit 1
fi
fi
rmmod asr_mic_live_probe
test ! -e /dev/asr-mic-live
test ! -e /dev/asr-projection-exec
test "$rc" -eq 0
grep -Eq '^ASR_MIC STOP .* safe=1 result=0 ' "$out/kernel.log"
sha256sum "$out/capture.pcm32le" > "$out/pcm.sha256"
if [ "$mode" != console-demo ]; then
    exit 0
fi

ASR_MIC_RECOGNIZER_LOG="$out/replay-recognizer.log" \
    "$bundle/mic-live-stream" "$bundle/asr-sherpa-hybrid" "$model" "$tokens" \
    "$out/capture.pcm32le" replay CPU_ONLY > "$out/replay.jsonl" 2> "$out/replay-ingest.log"
sha256sum -c "$out/pcm.sha256" > "$out/replay-input.log"
echo P8_UART_BOARD_PASS
