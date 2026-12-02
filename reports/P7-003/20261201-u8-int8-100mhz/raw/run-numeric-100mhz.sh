#!/bin/sh
# Navigator COM6 qualification for an initially unconfigured PL. SD files are read-only inputs.
set -eu
[ "$#" = 2 ]
kit=$1
out=$2
case "$kit:$out" in /tmp/*:/tmp/*) ;; *) exit 2 ;; esac
test "$(id -u)" = 0
test "$(uname -m)" = armv7l
test "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1
cd "$kit"
sha256sum -c SHA256SUMS
(cd extra && sha256sum -c SHA256SUMS)
mgr=/sys/class/fpga_manager/fpga0
over=/sys/kernel/config/device-tree/overlays
projection=$over/asr-projection-joint
dma=/sys/bus/platform/devices/40400000.dma
fw=/lib/firmware/asr
base=/run/media/mmcblk0p1/p1-003-smoke
model=$base/model.int8.onnx
tokens=$base/tokens.txt
hybrid_model=$kit/model.offline.onnx
pcm=$kit/microphone.pcm32le
owned=0

unowned() {
    for module in asr_projection_exec asr_mic_live_probe asr_projection_replay asr_projection_full_replay asr_audio_tx; do
        test ! -d "/sys/module/$module" || return 1
    done
    test ! -e /dev/asr-projection-exec && test ! -e /dev/asr-mic-live
}
verify() {
    grep -qx operating "$mgr/state" &&
    grep -qx applied "$projection/status" &&
    test "$(basename "$(readlink "$dma/driver")")" = xilinx-vdma &&
    od -b "$dma/of_node/xlnx,sg-length-width" |
        awk 'NR==1 {ok=(NF==5 && $2=="000" && $3=="000" && $4=="000" && $5=="021")} END {exit !ok}'
}
detach() {
    unowned || return 1
    if [ -d "$projection" ]; then rmdir "$projection" || return 1; fi
    test ! -e "$dma" && test ! -e /sys/bus/platform/devices/40410000.dma
}
switch() {
    detach || return 1
    echo 0 > "$mgr/flags"
    echo "asr/$1" > "$mgr/firmware"
    grep -qx operating "$mgr/state"
    mkdir "$projection"
    cat /tmp/panel16-fclk100.dtbo > "$projection/dtbo"
    verify && sh /tmp/check_navigator_fclk0.sh 100000000
}
record() {
    {
        uname -a
        cat "$mgr/state"
        [ ! -d "$projection" ] || cat "$projection/status"
        cat /proc/interrupts
        cat /proc/modules
        cat /proc/sys/kernel/random/boot_id
        for cpu in /sys/devices/system/cpu/cpu[01]/cpufreq; do
            if [ -d "$cpu" ]; then
                cat "$cpu/scaling_governor" "$cpu/scaling_cur_freq"
            fi
        done
        for sensor in /sys/class/thermal/thermal_zone*/temp; do
            if [ -f "$sensor" ]; then cat "$sensor"; fi
        done
    } > "$out/$1.txt"
}
restore_clock_and_image() {
    detach || return 1
    echo 0 > "$mgr/flags" && echo asr/asr-u6-reference-t5.bin > "$mgr/firmware" &&
        grep -qx operating "$mgr/state" || return 1
    mkdir "$projection" || return 1
    restored=1
    if cat /tmp/u3-clocked-live-kit/t5-50mhz.dtbo > "$projection/dtbo" &&
        verify && sh /tmp/check_navigator_fclk0.sh 50000000 > "$out/fclk-restored.txt"; then
        restored=0
    fi
    detach && [ "$restored" = 0 ]
}
finish() {
    result=$?
    trap - EXIT HUP INT TERM
    if [ "$owned" = 1 ]; then
        if restore_clock_and_image; then
            record detached
            echo RESTORED_T5_50MHZ_IDLE > "$out/restore.result"
        else
            echo STOP_PROVIDER_OWNED_OR_OVERLAY_NOT_REMOVED > "$out/restore.result"
            result=1
        fi
    fi
    exit "$result"
}
install_verified() {
    if [ -e "$fw/$2" ]; then cmp -s "$1" "$fw/$2"
    else (set -C; cat "$1" > "$fw/$2") && cmp -s "$1" "$fw/$2"
    fi
}

run_stream() (
    label=$1
    binary=$2
    mode=$3
    graph=$4
    mod=$5
    instrumentation=$6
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
    unset ASR_PROFILE_STREAM ASR_PROFILE_PROJECTION ASR_PROJECTION_LEGACY_PACK
    unset ASR_WARM_SOCKET ASR_WARM_RESIDENT_LOG
    if [ "$instrumentation" = on ]; then
        export ASR_PROFILE_STREAM=1 ASR_PROFILE_PROJECTION=1
    fi
    dmesg -n 4
    begin="ASR_INT8_LIVE_BEGIN $label"
    end="ASR_INT8_LIVE_END $label"
    cat /dev/kmsg > "$dest/kmsg.txt" 2> "$dest/kmsg-errors.log" &
    collector=$!
    printf '<6>%s
' "$begin" >/dev/kmsg
    if [ -n "$mod" ]; then
        insmod "$mod" profile_detail=0
        test -c /dev/asr-projection-exec
    fi
    cat /proc/interrupts > "$dest/irq-before.txt"
    rc=0
    ASR_MIC_RECOGNIZER_LOG="$dest/recognizer.log"         ./mic-live-stream "$binary" "$graph" "$tokens" "$pcm" replay "$mode" "$periods"         > "$dest/results.jsonl" 2> "$dest/ingest.log" || rc=$?
    cat /proc/interrupts > "$dest/irq-after.txt"
    echo "$rc" > "$dest/adapter.exit"
    printf '<6>%s
' "$end" >/dev/kmsg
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
        tail -n 10 "$dest/recognizer.log" "$dest/ingest.log"
        exit "$rc"
    fi
    if [ -n "$mod" ]; then
        rmmod asr_projection_exec
        unowned
    fi
    echo "PASS_PROCESS $label"
)

unowned
[ ! -d "$projection" ] && [ ! -e "$dma" ] && [ ! -d "$over/asr-mic-live" ]
test "$(modinfo -F vermagic /tmp/exec-u1-exact.ko | cut -d ' ' -f1)" = "$(uname -r)"
mkdir "$out"
printf '%s  %s\n' f01bf0a91c139577f4d2229292cc5324bf1aa17e772e7bb374d5a52bed427d7e /tmp/exec-u1-exact.ko > "$out/module.sha256"
printf '%s  %s\n' 64e28eedb0e558ae66a6d48c5a9778e83fdabec1742011e46df351415519988e "$fw/asr-u6-reference-t5.bin" >> "$out/module.sha256"
sha256sum -c "$out/module.sha256"
record initial
export LD_LIBRARY_PATH="$base/runtime" ASR_CPU_BENCH_THREADS=2
trap finish EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
run_case() {
    label=$1
    case "$2" in
        cpu) run_stream "$label" "$kit/extra/asr-bench-threads" CPU_ONLY "$model" "" off ;;
        t5|u6) run_stream "$label" "$kit/extra/asr-bench-threads" HYBRID "$hybrid_model" ./exec-t5.ko off ;;
        u2) run_stream "$label" /tmp/asr-u2-bench-threads HYBRID "$hybrid_model" ./exec-t5.ko off ;;
        both) run_stream "$label" /tmp/asr-u2-bench-threads HYBRID "$hybrid_model" /tmp/exec-u1-exact.ko off ;;
        *) exit 2 ;;
    esac
}

printf '%s  %s\n' 342564740ab1ed091e3613b76d4470d0cc77b7656c894514a9fc6d91d0f155e9 /tmp/asr-u2-bench-threads > "$out/runtime.sha256"
printf '%s  %s\n' 1b0538b882b0af8e6fbe3785d3b167b53e3c56f4257b9a23cd0ef27db1323b74 /tmp/panel16-fclk100.dtbo >> "$out/runtime.sha256"
printf '%s  %s\n' 9c3e59cd6bf90a5157be759d078cb095229d530a51ca474b9b337df0426ec869 /tmp/u3-clocked-live-kit/t5-50mhz.dtbo >> "$out/runtime.sha256"
printf '%s  %s\n' a9ae84286b3849fdb0b9f8cad5ec685dcfb1ae232fd0711a688fe8ede24e0628 /tmp/check_navigator_fclk0.sh >> "$out/runtime.sha256"
printf '%s  %s\n' 74126319fba7258f8141349eb5c42ac1769b2ad73eb9e81d0be4f42fde83de08 "$fw/asr-u6-candidate.bin" >> "$out/runtime.sha256"
printf '%s  %s\n' 638c4e0da29fdb68b4acf4a89cf2fcb8cf6f823d9e0b567c33bedec103793607 "$pcm" >> "$out/runtime.sha256"
sha256sum -c "$out/runtime.sha256"
owned=1
for profile in t5 u6; do
    case "$profile" in t5) image=asr-u6-reference-t5.bin ;; u6) image=asr-u6-candidate.bin ;; esac
    switch "$image" > "$out/fclk-$profile.txt"
    sha256sum "$fw/$image" > "$out/$profile.image.sha256"
    record "$profile.numeric-before"
    for point in out ffn3; do
        ASR_FULL_REPLAY_ARRAY_SIDE=16 sh ./run_p6_002_full_projection.sh             "$point" "u6clock_${profile}_${point}" "$out/$profile.$point" --run-full-projection             > "$out/$profile.$point.console.log" 2>&1 ||
            { cat "$out/$profile.$point.console.log"; exit 1; }
    done
    record "$profile.numeric-after"
done
