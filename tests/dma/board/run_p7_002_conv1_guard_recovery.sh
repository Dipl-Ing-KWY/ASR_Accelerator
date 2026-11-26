#!/bin/sh
# Exercise one injected RX guard mismatch and a clean Conv1 retry on the board.
set -eu
test "$#" = 1 || test "$#" = 2
out=$1
mode=${2-band}
case "$mode" in band|batch_guard|batch_cancel) ;; *) exit 2 ;; esac
case "$out" in /tmp/*) ;; *) exit 2 ;; esac
test "$(id -u)" = 0
test "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1
bundle=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
cd "$bundle"
test ! -d /sys/module/asr_projection_exec
test ! -e /dev/asr-projection-exec
mkdir "$out"
sha256sum -c SHA256SUMS > "$out/bundle-checks.log"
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
begin="ASR_CONV1_GUARD_BEGIN $out"
end="ASR_CONV1_GUARD_END $out"
cat /dev/kmsg > "$out/kmsg.txt" 2> "$out/kmsg-errors.log" &
collector=$!
printf '<6>%s\n' "$begin" > /dev/kmsg
case "$mode" in
    band) insmod ./asr_projection_exec.ko profile_detail=0 test_guard_fault_once=1 ;;
    batch_guard) insmod ./asr_projection_exec.ko profile_detail=0 test_guard_fault_once=1 test_guard_fault_band=19 ;;
    batch_cancel) insmod ./asr_projection_exec.ko profile_detail=0 ;;
esac
test -c /dev/asr-projection-exec
cat /proc/interrupts > "$out/irq-before.txt"
rc=0
case "$mode" in
    band) ./conv1-guard-recovery ./band_input.bin ./band_golden.bin ;;
    batch_guard) ./conv1-batch-numeric --guard-fault ./band_input.bin ./band_golden.bin ;;
    batch_cancel) ./conv1-batch-numeric --cancel ./band_input.bin ./band_golden.bin ;;
esac > "$out/guard-recovery.log" 2>&1 || rc=$?
cat /proc/interrupts > "$out/irq-after.txt"
printf '%s\n' "$rc" > "$out/adapter.exit"
if [ "$rc" -eq 0 ]; then
    rmmod asr_projection_exec
    test ! -d /sys/module/asr_projection_exec
    test ! -e /dev/asr-projection-exec
fi
printf '<6>%s\n' "$end" > /dev/kmsg
for attempt in 1 2 3 4 5; do
    grep -Fq "$end" "$out/kmsg.txt" && break
    sleep 1
done
awk -F '[,;]' -v begin="$begin" -v end="$end" '
    index($0, begin) { seen=1; last=$2; next }
    seen && $1 ~ /^[0-9]+$/ { if ($2 != last+1) gap=1; last=$2 }
    index($0, end) { finished=seen; exit }
    seen && /;ASR_HYBRID / { sub(/^[^;]*;/, ""); print }
    END { if (!finished || gap) exit 1 }
' "$out/kmsg.txt" > "$out/kernel.log"
test ! -s "$out/kmsg-errors.log"
cat "$out/guard-recovery.log"
if [ "$rc" -eq 0 ]; then
    case "$mode" in
        band) expected='(band=0 )?' ;;
        batch_guard) expected='band=19 ' ;;
        batch_cancel) expected= ;;
    esac
    if [ -n "$expected" ]; then
        test "$(grep -Ec "^ASR_HYBRID TEST_GUARD_FAULT projection=conv1 ${expected}work=0 side=rx offset=1032 phase=after_dma_rmb$" "$out/kernel.log")" -eq 1
    fi
fi
exit "$rc"
