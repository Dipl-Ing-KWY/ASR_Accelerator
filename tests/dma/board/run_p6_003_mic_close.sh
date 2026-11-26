#!/bin/sh
set -eu
[ "$#" -eq 3 ]
module=$1
out=$2
mode=$3
case $mode in baseline|fixed) ;; *) exit 2 ;; esac
[ "$(id -u)" = 0 ] && [ "$(uname -m)" = armv7l ]
test ! -d /sys/module/asr_mic_live_probe
test ! -e /dev/asr-mic-live
grep -qx operating /sys/class/fpga_manager/fpga0/state
mkdir -- "$out"
sha256sum "$module" >"$out/module.sha256"
cat /proc/sys/kernel/random/boot_id >"$out/boot-id.txt"
uname -r >"$out/kernel-version.txt"
grep dma-coherent /proc/vmallocinfo >"$out/maps-before.txt"
begin="ASR_P6003_CLOSE_BEGIN out=$out"
end="ASR_P6003_CLOSE_END out=$out"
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
cat /dev/kmsg >"$out/kmsg.txt" 2>"$out/kmsg-errors.log" &
collector=$!
printf '<6>%s\n' "$begin" >/dev/kmsg
echo 'phase=load'
insmod "$module" enable=1 short_capture=0
test -c /dev/asr-mic-live
cat /proc/interrupts >"$out/irq-before.txt"
echo 'phase=capture'
exec 3</dev/asr-mic-live
dd bs=16384 count=2 <&3 >"$out/two-periods.pcm" 2>"$out/read.log"
wc -c <"$out/two-periods.pcm" >"$out/read-bytes.txt"
awk '{print "before_close", $1}' /proc/uptime >"$out/close.tsv"
echo 'phase=close'
exec 3<&-
awk '{print "after_close", $1}' /proc/uptime >>"$out/close.tsv"
if [ "$mode" = fixed ]; then
    test "$(cat /sys/module/asr_mic_live_probe/refcnt)" -ge 1
    test -c /dev/asr-mic-live
    printf 'module_held_after_close=1\n' >"$out/state.txt"
    echo 'phase=deferred_drain'
    attempt=0
    while ! awk -v begin="$begin" '
        index($0, begin) {run=1}
        run && /;ASR_MIC STOP .* safe=1 result=0 / {ok=1; exit}
        END {if (!ok) exit 1}
    ' "$out/kmsg.txt"; do
        attempt=$((attempt + 1))
        [ "$attempt" -lt 60 ] || { echo 'No safe drain proof'; exit 1; }
        sleep 0.5
    done
    for attempt in 1 2 3 4 5; do
        [ "$(cat /sys/module/asr_mic_live_probe/refcnt)" = 0 ] && break
        sleep 0.2
    done
fi
cat /proc/interrupts >"$out/irq-after.txt"
echo 'phase=unload'
rmmod asr_mic_live_probe
sleep 1
printf '<6>%s\n' "$end" >/dev/kmsg
for attempt in 1 2 3 4 5; do
    grep -Fq "$end" "$out/kmsg.txt" && break
    sleep 1
done
test ! -s "$out/kmsg-errors.log"
awk -F '[,;]' -v begin="$begin" -v end="$end" '
    index($0, begin) {run=1; last=$2; next}
    run && $1 ~ /^[0-9]+$/ {if ($2 != last+1) gap=1; last=$2}
    index($0, end) {done=run; exit}
    run && /;ASR_MIC / {sub(/^[^;]*;/, ""); print}
    END {if (!done || gap) exit 1}
' "$out/kmsg.txt" >"$out/kernel.log"
grep dma-coherent /proc/vmallocinfo >"$out/maps-after.txt"
test ! -d /sys/module/asr_mic_live_probe
test ! -e /dev/asr-mic-live
printf 'module_present=0\ndevice_present=0\n' >>"$out/state.txt"
cat "$out/close.tsv"
grep -E 'ASR_MIC (READER_CLOSED|SOURCE_CLOSED|DMA_TERMINATE_BEGIN|DMA_TERMINATE_END|DMA_STOP|STOP)' "$out/kernel.log"
