#!/bin/sh
# The prepared overlay and experiment firmware must already be active.
set -eu
case ${1-} in
    short) short=1 ;;
    live) short=0 ;;
    *) echo 'usage: run_p6_001_mic_live.sh short|live NEW_EVIDENCE_DIR' >&2; exit 2 ;;
esac
[ "$#" -eq 2 ] && [ "$(id -u)" -eq 0 ] && [ "$(uname -m)" = armv7l ]
dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out=$2
mkdir -- "$out"
base=/run/media/mmcblk0p1/p1-003-smoke
test -r "$base/model.int8.onnx" && test -r "$base/tokens.txt"
test "$(cat /sys/class/fpga_manager/fpga0/state)" = operating
test "$(cat /sys/kernel/config/device-tree/overlays/asr-mic-live/status)" = applied
test "$(basename "$(readlink /sys/bus/platform/devices/40410000.dma/driver)")" = xilinx-vdma
test ! -d /sys/module/asr_mic_live_probe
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
cat /proc/interrupts > "$out/irq-before.txt"
sentinel="ASR_MIC_BEGIN out=$out"
end="ASR_MIC_END out=$out"
cat /dev/kmsg > "$out/kmsg.txt" 2> "$out/kmsg-errors.log" &
collector=$!
printf '<6>%s\n' "$sentinel" > /dev/kmsg
insmod "$dir/asr_mic_live_probe.ko" enable=1 short_capture="$short"
export LD_LIBRARY_PATH="$base/runtime"
mkfifo "$out/results.fifo"
tee "$out/results.jsonl" < "$out/results.fifo" &
relay=$!
rc=0
"$dir/mic-live-cpu-only" "$dir/asr-sherpa-file" "$base/model.int8.onnx" "$base/tokens.txt" \
    "$out/microphone.pcm32le" "$1" > "$out/results.fifo" 2> "$out/ingest.log" || rc=$?
wait "$relay" || rc=1
rm "$out/results.fifo"
cat /proc/interrupts > "$out/irq-after.txt"
printf '<6>%s\n' "$end" > /dev/kmsg
for attempt in 1 2 3 4 5; do
    grep -Fq "$end" "$out/kmsg.txt" && break
    sleep 1
done
if ! awk -F '[,;]' -v begin="$sentinel" -v end="$end" '
    index($0, begin) { seen=1; last=$2; next }
    seen && $1 ~ /^[0-9]+$/ { if ($2 != last+1) gap=1; last=$2 }
    index($0, end) { finished=seen; exit }
    seen && /;ASR_MIC / { sub(/^[^;]*;/, ""); print }
    END { if (!finished || gap) exit 1 }
' "$out/kmsg.txt" > "$out/kernel.log" || [ -s "$out/kmsg-errors.log" ]; then
    echo 'Kernel event stream incomplete.' >&2
    rc=1
fi
echo "adapter_exit=$rc"
head -n 4 "$out/kernel.log"
tail -n 6 "$out/kernel.log"
tail -n 3 "$out/ingest.log"
wc -c "$out/microphone.pcm32le" "$out/results.jsonl" 2>/dev/null || :
if grep -Eq '(^|[[:space:]])ASR_MIC STOP .* safe=1 ' "$out/kernel.log"; then
    rmmod asr_mic_live_probe
else
    echo 'Preserving module and diagnostics pending stopped-DMA proof.' >&2
fi
printf '%s\n' "$rc" > "$out/adapter.exit"
exit "$rc"
