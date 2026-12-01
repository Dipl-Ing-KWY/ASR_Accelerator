#!/bin/sh
# Board-owner entry point for the isolated U3 BTT17 single-group diagnostic.
# This script does not configure a serial/JTAG transport or install a bitstream.
set -eu

module=${1:-./asr_u3_btt17_diag_test.ko}
run_id=${2:-u3_btt17_diag}
firmware=/lib/firmware/asr/u3_btt17_group_v1.bin
module_name=asr_u3_btt17_diag_test
log_dir=${ASR_U3_LOG_DIR:-/tmp/u3-btt17-$run_id}
mkdir -p "$log_dir"

case "$run_id" in
    ''|*[!A-Za-z0-9_]* ) echo "invalid run id" >&2; exit 2 ;;
esac
test -r "$module" || { echo "missing module: $module" >&2; exit 2; }
test -s "$firmware" || { echo "missing U3 vector firmware: $firmware" >&2; exit 2; }
test ! -e "/sys/module/$module_name" || { echo "module already loaded" >&2; exit 2; }

cat /proc/interrupts > "$log_dir/interrupts-before.txt"
insmod "$module" enable=1 run_id="$run_id" &
loader_pid=$!
(
    while kill -0 "$loader_pid" 2>/dev/null; do
        awk '$1 == "61:" || $1 == "62:" || $1 == "63:"' /proc/interrupts
        sleep 0.01
    done
) > "$log_dir/dma-m6-irq-samples.txt" &
sampler_pid=$!
if wait "$loader_pid"; then
    load_status=0
else
    load_status=$?
fi
wait "$sampler_pid" || true
cat /proc/interrupts > "$log_dir/interrupts-after.txt"
if [ -s "$log_dir/dma-m6-irq-samples.txt" ]; then
    echo "physical SPI29-31 Linux IRQ lines sampled while module was active" > "$log_dir/irq-corroboration.txt"
    echo "M6 event count acceptance is independently bound to the registered IRQ handler trace in kernel.log" >> "$log_dir/irq-corroboration.txt"
else
    echo "no live /proc/interrupts sample captured during module init" > "$log_dir/irq-corroboration.txt"
    echo "M6 corroboration is scoped to exactly one registered driver IRQ event; no /proc/sysfs IRQ counter claim" >> "$log_dir/irq-corroboration.txt"
fi
if [ "$load_status" -ne 0 ]; then
    echo "insmod failed status=$load_status; inspect kernel log and preserve device state" >&2
    exit "$load_status"
fi
result=$(cat "/sys/module/$module_name/parameters/result")
if [ "$result" -ne 0 ]; then
    echo "U3 diagnostic failed result=$result; inspect kernel log and preserve device state" >&2
    exit 1
fi
dmesg | grep -F "ASR_U3_BTT17" | grep -F "$run_id" > "$log_dir/kernel.log" || true
pl_count=$(grep -c 'EVENT kind=PL ' "$log_dir/kernel.log" || true)
tx_count=$(grep -c 'EVENT kind=TX ' "$log_dir/kernel.log" || true)
rx_count=$(grep -c 'EVENT kind=RX ' "$log_dir/kernel.log" || true)
if [ "$pl_count" -ne 1 ] || [ "$tx_count" -ne 1 ] || [ "$rx_count" -ne 1 ] || \
   ! grep -Eq 'OBSERVED .*tx_dma_complete=1 .*rx_dma_complete=1 .*rx_actual_btt=2048 m6_irq_events=1 ' "$log_dir/kernel.log" || \
   ! grep -Fq 'GROUP_COMPLETE epoch=1 tag=1 block=1 shape=1 work=2147483648 in=116752 out=2048 actual=2048' "$log_dir/kernel.log" || \
   ! grep -Fq 'armed=1 start=1 tx=1 rx=1 m6=1 golden=1 guards=1 pass=1' "$log_dir/kernel.log" || \
   ! grep -Fq 'FINAL_STOP halted=1 callbacks_drained=1 irq_drained=1 effective_reset=1 buffers_freed=1 pass=1' "$log_dir/kernel.log"; then
    rmmod "$module_name"
    echo "U3 trace acceptance failed; retain complete logs in $log_dir" >&2
    exit 1
fi
rmmod "$module_name"
echo "U3 BTT17 diagnostic completed result=0 run_id=$run_id logs=$log_dir"
