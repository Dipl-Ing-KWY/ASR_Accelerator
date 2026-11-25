#!/bin/sh
# Target-only, test-only Simple AXI DMA loopback. Requires a separately
# programmed, verified probe bitstream and the P3-002 staging overlay.
# Capture all output in a new reports/P3-004/<run_id>/ directory.
set -u
exec 2>&1

fail() { echo "FAIL: $*"; exit 1; }
[ "$#" -eq 3 ] || { echo "usage: $0 <asr_dma_loopback.ko> <run_id> --run-dma"; exit 2; }
module=$1
run_id=$2
[ "$3" = --run-dma ] || fail 'explicit --run-dma opt-in required'
case "$run_id" in *[!A-Za-z0-9_]*|'') fail 'run_id must contain only letters, digits or underscore' ;; esac
[ "${#run_id}" -ge 8 ] && [ "${#run_id}" -le 32 ] || fail 'run_id must be 8 to 32 characters'
[ "$(id -u)" = 0 ] || fail 'run as root on the target'
[ -f "$module" ] || fail "missing module: $module"
for cmd in modinfo insmod rmmod uname od awk sha256sum readlink cat dmesg grep sed cmp mktemp rm rmdir sleep tail; do
    command -v "$cmd" >/dev/null 2>&1 || fail "missing command: $cmd"
done
[ "$(uname -m)" = armv7l ] || fail 'expected ARM32 target'
[ ! -d /sys/module/asr_staging ] || fail 'staging module is loaded'
[ ! -d /sys/module/asr_dma_loopback ] || fail 'loopback module is already loaded'
[ ! -e /dev/asr-staging ] || fail 'staging device already exists'
release=$(uname -r)
vermagic=$(modinfo -F vermagic "$module") || fail 'cannot read module vermagic'
set -- $vermagic
[ "${1:-}" = "$release" ] || fail "kernel release mismatch: $vermagic"
[ -r /sys/class/fpga_manager/fpga0/state ] || fail 'FPGA manager state unavailable'
[ "$(cat /sys/class/fpga_manager/fpga0/state)" = operating ] || fail 'FPGA is not operating'

echo 'P3-004 test-only Simple DMA loopback; M5.S01; T-DMA-01 subset'
uname -a
echo "module vermagic: $vermagic"
sha256sum "$module" || fail 'module hashing failed'
echo 'FPGA manager state: operating (does not establish loaded image identity)'
firmware=/lib/firmware/asr-p3004-loopback.bin
[ -f "$firmware" ] || fail "missing previously loaded firmware file: $firmware"
firmware_hash=$(sha256sum "$firmware") || fail 'firmware hashing failed'
set -- $firmware_hash
[ "${1:-}" = 3d60751b1e50838a014a28bf1dcbe478db16ad5e04bdf02ba3ff0285b8a316c4 ] || fail 'firmware file hash mismatch'
echo "firmware file SHA-256: $firmware_hash (file alone does not prove loaded identity)"

# Convert a binary device-tree property to space-separated, three-digit octal
# bytes. BusyBox od -b is known to work on this target. Exact comparisons below
# detect trailing bytes and preserve the byte order of DT cells.
bytes() {
    od -b "$1" | awk '{ for (i = 2; i <= NF; i++) { if (n++) printf " "; printf "%s", $i } } END { print "" }'
}
providers=0
consumers=0
for node in /sys/bus/platform/devices/*; do
    [ -r "$node/of_node/compatible" ] || continue
    compat=$(bytes "$node/of_node/compatible") || fail "cannot read compatible: $node"
    case "$compat" in
        '170 154 156 170 054 141 170 151 055 144 155 141 055 061 056 060 060 056 141 000')
            providers=$((providers + 1)); provider=$node ;;
        '141 163 162 054 156 141 166 151 147 141 164 157 162 055 163 164 141 147 151 156 147 055 166 061 000')
            consumers=$((consumers + 1)); consumer=$node ;;
    esac
done
[ "$providers" -eq 1 ] || fail "expected one exact DMA provider, found $providers"
[ "$consumers" -eq 1 ] || fail "expected one exact consumer, found $consumers"
[ "${provider##*/}" = 40400000.dma ] || fail "unexpected provider: $provider"
[ -r "$provider/of_node/reg" ] || fail 'provider reg unavailable'
[ "$(bytes "$provider/of_node/reg")" = '100 100 000 000 000 001 000 000' ] || fail 'unexpected provider reg'
[ -L "$provider/driver" ] || fail 'DMA provider is unbound'
provider_driver=$(readlink "$provider/driver") || fail 'cannot read provider driver'
[ "${provider_driver##*/}" = xilinx-vdma ] || fail "unexpected DMA provider driver: $provider_driver"
[ ! -L "$consumer/driver" ] || fail 'consumer already bound'
[ -r "$provider/of_node/phandle" ] || fail 'provider phandle unavailable'
phandle=$(bytes "$provider/of_node/phandle") || fail 'cannot read provider phandle'
set -- $phandle
[ "$#" -eq 4 ] || fail 'invalid provider phandle'
[ "$phandle" != '000 000 000 000' ] || fail 'zero provider phandle'
[ -r "$consumer/of_node/dma-names" ] || fail 'consumer dma-names unavailable'
[ "$(bytes "$consumer/of_node/dma-names")" = '155 155 062 163 000 163 062 155 155 000' ] || fail 'unexpected DMA names'
[ -r "$consumer/of_node/dmas" ] || fail 'consumer dmas unavailable'
[ "$(bytes "$consumer/of_node/dmas")" = "$phandle 000 000 000 000 $phandle 000 000 000 001" ] || fail 'DMA references do not match provider and channels 0/1'
echo "provider: $provider; driver: $provider_driver"
echo "provider phandle (octal): $phandle"
echo "consumer: $consumer"
echo "consumer dmas (octal): $(bytes "$consumer/of_node/dmas")"

tmp=$(mktemp -d) || fail 'cannot create temporary directory'
loaded=0
unload_allowed=0
quarantine=0
cleanup() {
    status=$?
    trap - 0 HUP INT TERM
    if [ "$loaded" -eq 1 ]; then
        if [ "$unload_allowed" -eq 1 ] && [ "$quarantine" -eq 0 ]; then
            if rmmod asr_dma_loopback; then
                echo 'PASS: test module unloaded'
            else
                echo 'FAIL: module unload failed'
                status=1
            fi
        else
            echo 'FAIL: module left loaded: result is not fully verified or is quarantined; inspect target before further action'
            status=1
        fi
    fi
    rm -f "$tmp/before" "$tmp/after" "$tmp/markers" "$tmp/trace" "$tmp/expected"
    rmdir "$tmp" || status=1
    exit "$status"
}
trap cleanup 0
trap 'exit 1' HUP INT TERM
dmesg > "$tmp/before" || fail 'cannot read kernel log'
if grep -F "ASR_P3004 $run_id " "$tmp/before" >/dev/null; then
    fail 'run_id already exists in kernel log; use a fresh run_id'
fi
if grep -F "ASR_P3004_TRACE $run_id " "$tmp/before" >/dev/null; then
    fail 'run_id trace already exists in kernel log; use a fresh run_id'
fi
echo "run_id: $run_id"
if insmod "$module" enable=1 "run_id=$run_id"; then
    loaded=1
else
    [ ! -d /sys/module/asr_dma_loopback ] || loaded=1
    dmesg | tail -n 40
    fail 'insmod failed'
fi
result=/sys/module/asr_dma_loopback/parameters/result
[ -r "$result" ] || fail 'module result parameter unavailable'
attempt=0
while :; do
    value=$(cat "$result") || fail 'cannot read module result'
    case "$value" in
        -115) ;;
        0|-[0-9]*) break ;;
        *) fail "invalid module result: $value" ;;
    esac
    [ "$attempt" -lt 120 ] || fail 'module did not complete within 120 seconds'
    sleep 1
    attempt=$((attempt + 1))
done
dmesg > "$tmp/after" || fail 'cannot read kernel results'
grep -F "ASR_P3004 $run_id " "$tmp/after" | sed 's/^.*ASR_P3004 /ASR_P3004 /' > "$tmp/markers" || :
grep -F "ASR_P3004_TRACE $run_id " "$tmp/after" | sed 's/^.*ASR_P3004_TRACE /ASR_P3004_TRACE /' > "$tmp/trace" || :
cat "$tmp/markers"
echo 'DMA register trace (same kernel log snapshot):'
cat "$tmp/trace"
if grep -F 'QUARANTINE' "$tmp/markers" >/dev/null; then quarantine=1; fi
echo "module result: $value"
[ "$value" = 0 ] || fail 'module reported failure'
[ "$quarantine" -eq 0 ] || fail 'module reported quarantine'
if grep -E 'FAIL|SKIP|QUARANTINE' "$tmp/markers" >/dev/null; then fail 'module reported failure or skipped coverage'; fi
expected_line() {
    count=$(grep -F -x -c "$1" "$tmp/markers" || :)
    [ "$count" = 1 ] || fail "missing or duplicate result: $1 (count=$count)"
}
for length in 8 13 256 4096; do
    expected_line "ASR_P3004 $run_id CASE bytes=$length actual=$length armed=1 tx=1 rx=1 guards=1 pass=1"
done
expected_line "ASR_P3004 $run_id TIMEOUT rx_armed=1 tx_issued=0 halted=1 pass=1"
expected_line "ASR_P3004 $run_id RETRY bytes=256 actual=256 armed=1 tx=1 rx=1 guards=1 pass=1"
expected_line "ASR_P3004 $run_id PASS"
count=$(awk 'END { print NR }' "$tmp/markers")
[ "$count" = 7 ] || fail "unexpected result records: $count"
{
    for length in 8 13 256 4096; do
        echo "ASR_P3004 $run_id CASE bytes=$length actual=$length armed=1 tx=1 rx=1 guards=1 pass=1"
    done
    echo "ASR_P3004 $run_id TIMEOUT rx_armed=1 tx_issued=0 halted=1 pass=1"
    echo "ASR_P3004 $run_id RETRY bytes=256 actual=256 armed=1 tx=1 rx=1 guards=1 pass=1"
    echo "ASR_P3004 $run_id PASS"
} > "$tmp/expected"
cmp -s "$tmp/expected" "$tmp/markers" || fail 'result records are out of order'
unload_allowed=1
echo 'PASS: P3-004 Simple DMA loopback fixtures, timeout and retry'
