#!/bin/sh
# Full frozen projection work replay, one selected projection per module instance.
set -eu
if [ "$#" -ne 4 ] || [ "$4" != --run-full-projection ]; then
    echo "usage: $0 <out|ffn3> <run-id> <new-output-dir> --run-full-projection" >&2
    exit 2
fi
projection=$1
run_id=$2
out=$3
case "$projection" in out|ffn3) ;; *) exit 2 ;; esac
case "$run_id" in *[!0-9A-Za-z_]*|'') exit 2 ;; esac
[ "${#run_id}" -ge 8 ] && [ "${#run_id}" -le 32 ]
[ "$(id -u)" = 0 ] && [ "$(uname -m)" = armv7l ]
[ "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1 ]
case ${ASR_FULL_REPLAY_ARRAY_SIDE:-8} in
    8) works=96; btt=16 ;;
    16) works=24; btt=17 ;;
    *) exit 2 ;;
esac
case ${ASR_FULL_REPLAY_T5_FCLK100:-0} in
    0) ;;
    1) test "$btt" -eq 17 || exit 2 ;;
    *) exit 2 ;;
esac
grep -qx operating /sys/class/fpga_manager/fpga0/state
grep -qx applied /sys/kernel/config/device-tree/overlays/asr-projection-joint/status
[ "$(basename "$(readlink /sys/bus/platform/devices/40400000.dma/driver)")" = xilinx-vdma ]
# The mode must agree with the live 32-bit big-endian DT value before insmod.
length_width=$(od -b /sys/bus/platform/devices/40400000.dma/of_node/xlnx,sg-length-width)
[ "$(echo "$length_width" | awk 'NR == 1 {print $2, $3, $4, $5}')" = "000 000 000 $(printf '%03o' "$btt")" ]
[ ! -d /sys/module/asr_projection_replay ] && [ ! -d /sys/module/asr_projection_full_replay ]
dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
mod="$dir/asr_projection_full_replay.ko"
[ "$(modinfo -F name "$mod")" = asr_projection_full_replay ]
mkdir -- "$out"
if [ "${ASR_FULL_REPLAY_T5_FCLK100:-0}" = 1 ]; then
    sh "$dir/check_navigator_t5_fclk100.sh" > "$out/fclk0-before.log" 2>&1
fi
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
begin="ASR_FULL_REPLAY_BEGIN $run_id"
end="ASR_FULL_REPLAY_END $run_id"
cat /dev/kmsg > "$out/kmsg.txt" 2> "$out/kmsg-errors.log" &
collector=$!
printf '<6>%s\n' "$begin" > /dev/kmsg
rc=0
insmod "$mod" enable=1 "run_id=$run_id" "projection=$projection" || rc=$?
param=/sys/module/asr_projection_full_replay/parameters/result
remaining=180
if [ -r "$param" ]; then
    value=$(cat "$param")
    while [ "$value" = -115 ] && [ "$remaining" -gt 0 ]; do
        sleep 1
        remaining=$((remaining - 1))
        value=$(cat "$param")
    done
    [ "$value" = 0 ] || rc=1
else
    value=missing
    rc=1
fi
printf '<6>%s\n' "$end" > /dev/kmsg
for attempt in 1 2 3 4 5; do
    grep -Fq "$end" "$out/kmsg.txt" && break
    sleep 1
done
if ! awk -F '[,;]' -v begin="$begin" -v end="$end" -v run="$run_id" '
    index($0, begin) { seen=1; last=$2; next }
    seen && $1 ~ /^[0-9]+$/ { if ($2 != last+1) gap=1; last=$2 }
    index($0, end) { finished=seen; exit }
    seen && (index($0,";ASR_P6_002_FULL_REPLAY " run " ") ||
             index($0,";ASR_P6_002_FULL_REPLAY_TRACE " run " ")) {
        sub(/^[^;]*;/, ""); print
    }
    END { if (!finished || gap) exit 1 }
' "$out/kmsg.txt" > "$out/full.log" || [ -s "$out/kmsg-errors.log" ]; then
    echo 'Kernel event stream incomplete.' >&2
    rc=1
fi
printf 'result=%s\n' "$value" > "$out/module-result.txt"
awk -v run="$run_id" '$1=="ASR_P6_002_FULL_REPLAY" && $2==run' "$out/full.log" > "$out/terminal.log"
tail -n 8 "$out/full.log"
if [ "$rc" = 0 ] &&
    grep -Fxq "ASR_P6_002_FULL_REPLAY $run_id FINAL_STOP projection=$projection works=$works mm2s_halted=1 s2mm_halted=1 callbacks_drained=1 irq_drained=1 m6_reset=1 buffers_freed=1 channels_released=1 firmware_released=1 pass=1" "$out/full.log" &&
    grep -Fxq "ASR_P6_002_FULL_REPLAY $run_id PASS" "$out/full.log"; then
    rmmod asr_projection_full_replay
    [ ! -d /sys/module/asr_projection_full_replay ]
    if [ "${ASR_FULL_REPLAY_T5_FCLK100:-0}" = 1 ]; then
        sh "$dir/check_navigator_t5_fclk100.sh" > "$out/fclk0-after.log" 2>&1
    fi
    echo "PASS: $projection safe unload"
else
    echo "FAIL: $projection result=$value. Module state preserved." >&2
    exit 1
fi
