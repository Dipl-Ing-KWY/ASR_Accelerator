#!/bin/sh
# Compare three graphs on the same native 16x16 Conv1-capable board profile.
set -eu
test "$#" = 1 || { test "$#" = 2 && test "$2" = --batch-compare; }
out=$1
case "$out" in /tmp/*) ;; *) exit 2 ;; esac
test "$(id -u)" = 0
test "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1
bundle=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
cd "$bundle"
base=/run/media/mmcblk0p1/p1-003-smoke
pcm=/tmp/mic16_live_r2/live/capture.pcm32le
dual=/tmp/asr_fixed_hal03/model.offline.onnx
test ! -d /sys/module/asr_mic_live_probe
test ! -d /sys/module/asr_projection_exec
test ! -e /dev/asr-projection-exec
grep -qx operating /sys/class/fpga_manager/fpga0/state
grep -qx applied /sys/kernel/config/device-tree/overlays/asr-projection-joint/status
od -b /sys/bus/platform/devices/40400000.dma/of_node/xlnx,sg-length-width |
    awk 'NR==1 {if ($2 != "000" || $3 != "000" || $4 != "000" || $5 != "021") exit 1; seen=1} END {if (!seen) exit 1}'
mkdir "$out"
printf '%s  %s\n' \
    06b785192e17c92162162ab83fe444239c1389e1d559413574f92956d06ce982 "$pcm" \
    82328cc4f12a4c19752b44ea1c466558b0bc209ba8d1aa7c078078ad4d71eca6 "$dual" \
    6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd "$base/tokens.txt" \
    33961681750ef47caf94aeb877a28891de0feefa36857d7ce299aeec6999f4b2 "$base/runtime/libonnxruntime.so" \
    | sha256sum -c > "$out/input-checks.log"
sha256sum "$pcm" | awk '{print $1}' > "$out/pcm.sha256"
sha256sum -c SHA256SUMS > "$out/bundle-checks.log"
printf 'threads=2\n' > "$out/thread-config.txt"
export LD_LIBRARY_PATH="$base/runtime" ASR_PROFILE_STREAM=1 ASR_CPU_BENCH_THREADS=2 ASR_PROFILE_PROJECTION=1
unset ASR_PROJECTION_LEGACY_PACK ASR_CONV1_BATCH

run_phase() (
    label=$1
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
    begin="ASR_CONV1_BEGIN $dest"
    end="ASR_CONV1_END $dest"
    cat /dev/kmsg > "$dest/kmsg.txt" 2> "$dest/kmsg-errors.log" &
    collector=$!
    printf '<6>%s\n' "$begin" > /dev/kmsg
    insmod ./asr_projection_exec.ko profile_detail=0
    test -c /dev/asr-projection-exec
    cat /proc/interrupts > "$dest/irq-before.txt"
    rc=0
    if [ "$label" = numeric ]; then
        ./conv1-band-numeric ./band_input.bin ./band_golden.bin > "$dest/numeric.log" 2>&1 || rc=$?
    else
        if [ "$label" = native_batch ]; then export ASR_CONV1_BATCH=1; fi
        ASR_MIC_RECOGNIZER_LOG="$dest/recognizer.log" \
        ./mic-live-stream "$bundle/asr-sherpa-conv1" "$2" "$base/tokens.txt" "$pcm" replay HYBRID \
            > "$dest/results.jsonl" 2> "$dest/ingest.log" || rc=$?
    fi
    cat /proc/interrupts > "$dest/irq-after.txt"
    printf '%s\n' "$rc" > "$dest/adapter.exit"
    if [ "$rc" = 0 ]; then
        rmmod asr_projection_exec
        test ! -e /dev/asr-projection-exec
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
    if [ "$rc" -ne 0 ]; then
        if [ "$label" = numeric ]; then cat "$dest/numeric.log"; else tail -n 12 "$dest/recognizer.log"; fi
        exit "$rc"
    fi
    echo "CONV1_${label}_PROCESS_PASS"
)

run_phase numeric
run_phase fp32 "$dual"
run_phase quant_cpu "$bundle/model.conv1-cpu.onnx"
run_phase native_pl "$bundle/model.conv1-pl.onnx"
if [ "$#" = 2 ]; then
    run_phase native_batch "$bundle/model.conv1-pl.onnx"
fi
