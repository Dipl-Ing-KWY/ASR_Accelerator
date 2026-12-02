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
    cat panel16.dtbo > "$projection/dtbo"
    verify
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
finish() {
    result=$?
    trap - EXIT HUP INT TERM
    if [ "$owned" = 1 ]; then
        if detach; then
            record detached
            echo DETACHED_TEST_OVERLAY_IDLE > "$out/restore.result"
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
        t5) run_stream "$label" "$kit/extra/asr-bench-threads" HYBRID "$hybrid_model" ./exec-t5.ko off ;;
        u2) run_stream "$label" /tmp/asr-u2-bench-threads HYBRID "$hybrid_model" ./exec-t5.ko off ;;
        both) run_stream "$label" /tmp/asr-u2-bench-threads HYBRID "$hybrid_model" /tmp/exec-u1-exact.ko off ;;
        *) exit 2 ;;
    esac
}
printf '%s  %s\n' 342564740ab1ed091e3613b76d4470d0cc77b7656c894514a9fc6d91d0f155e9 /tmp/asr-u2-bench-threads > "$out/replay.sha256"
printf '%s  %s\n' 638c4e0da29fdb68b4acf4a89cf2fcb8cf6f823d9e0b567c33bedec103793607 "$pcm" >> "$out/replay.sha256"
printf '%s  %s\n' 3dbf92a906e56a97a02f888f9e57a024e8021663ece097235588c20a0a34e322 /tmp/u8-clip0.pcm >> "$out/replay.sha256"
printf '%s  %s\n' 7b642962f65b4a0f6dcfb5fbf33f2fa39d83607ef44610e9e754f55089bf965c /tmp/u8-clip1.pcm >> "$out/replay.sha256"
sha256sum -c "$out/replay.sha256"
chmod u+x /tmp/asr-u2-bench-threads
owned=1
switch asr-u6-reference-t5.bin
for item in live 0 1; do
    case "$item" in
        live) periods=224 ;;
        0) periods=66; pcm=/tmp/u8-clip0.pcm ;;
        1) periods=61; pcm=/tmp/u8-clip1.pcm ;;
    esac
    record "clip${item}-initial"
    run_case "clip${item}_warm_cpu" cpu
    run_case "clip${item}_warm_t5" t5
    for mode in cpu t5 u2 both; do run_case "clip${item}_a_$mode" "$mode"; done
    for mode in both u2 t5 cpu; do run_case "clip${item}_b_$mode" "$mode"; done
    record "clip${item}-completed"
done
