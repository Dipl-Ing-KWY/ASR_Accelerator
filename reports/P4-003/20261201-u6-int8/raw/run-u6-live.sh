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
    ASR_MIC_RECOGNIZER_LOG="$dest/recognizer.log"         ./mic-live-stream "$binary" "$graph" "$tokens" "$pcm" replay "$mode"         > "$dest/results.jsonl" 2> "$dest/ingest.log" || rc=$?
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
grep -qx unknown "$mgr/state"
for mod in asr_projection_full_replay.ko exec-t5.ko exec-u1.ko; do
    test "$(modinfo -F vermagic "./$mod" | cut -d ' ' -f1)" = "$(uname -r)"
done
mkdir "$out"
record initial
cp SHA256SUMS "$out/bundle.sha256"
cp extra/SHA256SUMS "$out/extra.sha256"
printf '%s  %s
'     68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a "$model"     6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd "$tokens"     33961681750ef47caf94aeb877a28891de0feefa36857d7ce299aeec6999f4b2 "$base/runtime/libonnxruntime.so"     > "$out/source.sha256"
sha256sum -c "$out/source.sha256"
chmod u+x asr-base asr-u2 mic-live-stream apply-model-delta
./apply-model-delta "$model" model.delta "$hybrid_model"
gzip -dc microphone.pcm32le.gz > "$pcm"
printf '%s  %s
'     82328cc4f12a4c19752b44ea1c466558b0bc209ba8d1aa7c078078ad4d71eca6 "$hybrid_model"     638c4e0da29fdb68b4acf4a89cf2fcb8cf6f823d9e0b567c33bedec103793607 "$pcm"     > "$out/derived.sha256"
sha256sum -c "$out/derived.sha256"
test -d /lib/firmware || mkdir -p /lib/firmware
mkdir -p "$fw"
install_verified t5.bin asr-u6-reference-t5.bin
install_verified u6.bin asr-u6-candidate.bin
install_verified navigator_t5_projection_full_replay_v1.bin navigator_t5_projection_full_replay_v1.bin
export LD_LIBRARY_PATH="$base/runtime" ASR_CPU_BENCH_THREADS=2
chmod u+x extra/u0_cpu_projection extra/asr-bench-threads
for point in p1 p2; do
    ./extra/u0_cpu_projection "extra/$point" > "$out/$point.cpu-boundary.ns" 2> "$out/$point.cpu-boundary.log"
    cp "extra/$point.arm-optimized.onnx" "$out/"
done
trap finish EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
run_stream cpu_off "$kit/extra/asr-bench-threads" CPU_ONLY "$model" "" off
run_stream cpu_on "$kit/extra/asr-bench-threads" CPU_ONLY "$model" "" on
owned=1
for profile in t5 u6; do
    case "$profile" in t5) image=asr-u6-reference-t5.bin ;; u6) image=asr-u6-candidate.bin ;; esac
    switch "$image"
    sha256sum "$fw/$image" > "$out/$profile.image.sha256"
    record "$profile.numeric-before"
    for point in out ffn3; do
        ASR_FULL_REPLAY_ARRAY_SIDE=16 sh ./run_p6_002_full_projection.sh \
            "$point" "u6live_${profile}_${point}" "$out/$profile.$point" --run-full-projection \
            > "$out/$profile.$point.console.log" 2>&1
    done
    record "$profile.numeric-after"
    run_stream "${profile}_off" "$kit/extra/asr-bench-threads" HYBRID "$hybrid_model" ./exec-t5.ko off
    run_stream "${profile}_on" "$kit/extra/asr-bench-threads" HYBRID "$hybrid_model" ./exec-t5.ko on
done
switch asr-u6-reference-t5.bin
run_stream u1_on "$kit/extra/asr-bench-threads" HYBRID "$hybrid_model" ./exec-u1.ko on
run_stream u2_on "$kit/asr-u2" HYBRID "$hybrid_model" ./exec-t5.ko on
