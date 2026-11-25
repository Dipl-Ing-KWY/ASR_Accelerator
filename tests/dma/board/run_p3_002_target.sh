#!/bin/sh
# P3-002 target-only staging acceptance. No DMA descriptors are submitted.
# Run on the already booted matching image, exclusively and as root:
#   sh run_p3_002_target.sh /path/asr_staging.ko /path/staging_smoke /path/fixed_submit_smoke
# Capture stdout externally in a new reports/P3-002/<run_id>/ directory.
set -u
exec 2>&1

fail() { echo "FAIL: $*"; exit 1; }
[ "$#" -eq 3 ] || { echo "usage: $0 <asr_staging.ko> <staging-smoke> <fixed-submit-smoke>"; exit 2; }
module=$1
staging_test=$2
fixed_test=$3
[ "$(id -u)" = 0 ] || fail "run as root on the matching target image"
for file in "$module" "$staging_test" "$fixed_test"; do
    [ -f "$file" ] || fail "missing input: $file"
done
[ -x "$staging_test" ] && [ -x "$fixed_test" ] || fail "smoke binaries must be executable"
for cmd in modinfo insmod rmmod uname od tr grep mktemp sha256sum; do
    command -v "$cmd" >/dev/null 2>&1 || fail "missing command: $cmd"
done
[ ! -d /sys/module/asr_staging ] || fail "asr_staging already loaded; refuse to disturb existing users"
[ ! -e /dev/asr-staging ] || fail "staging device already exists"
release=$(uname -r)
vermagic=$(modinfo -F vermagic "$module") || fail "cannot read module vermagic"
set -- $vermagic
[ "${1:-}" = "$release" ] || fail "module vermagic does not match running kernel: $vermagic"

echo "P3-002 target acceptance: T-DMA-01/02; M5.S01/S02/S03"
uname -a
printf 'module vermagic: %s\n' "$vermagic"
sha256sum "$module" "$staging_test" "$fixed_test" || fail "input hashing failed"
echo 'CMA /proc/meminfo:'
grep '^Cma' /proc/meminfo || echo 'CMA fields unavailable'
echo 'DT root compatible:'
if [ -r /sys/firmware/devicetree/base/compatible ]; then
    tr '\000' '\n' < /sys/firmware/devicetree/base/compatible
else
    fail "live device tree unavailable"
fi

# Record live platform nodes and resources. Binding to the selected pair of DMA
# channels is confirmed by successful driver probe; raw dmas cells are logged.
staging_count=0
provider_count=0
for node in /sys/bus/platform/devices/*; do
    [ -r "$node/of_node/compatible" ] || continue
    compatible=$(tr '\000' '\n' < "$node/of_node/compatible")
    case "$compatible" in
        *asr,navigator-staging-v1*)
            staging_count=$((staging_count + 1))
            staging_node=$node
            echo "staging platform: $node"
            printf '%s\n' "$compatible"
            for prop in dma-names dmas asr,pool-bytes asr,max-buffer-bytes; do
                [ -r "$node/of_node/$prop" ] || fail "missing staging DT property $prop"
                echo "DT $prop (octal bytes):"
                od -b "$node/of_node/$prop"
            done
            ;;
        *xlnx,axi-dma*)
            provider_count=$((provider_count + 1))
            echo "AXI DMA platform: $node"
            printf '%s\n' "$compatible"
            if [ -L "$node/driver" ]; then
                echo "provider driver: $(readlink "$node/driver")"
            else
                fail "AXI DMA provider is not bound: $node"
            fi
            [ -r "$node/of_node/reg" ] || fail "provider DT reg unavailable: $node"
            echo 'provider DT reg (octal bytes):'
            od -b "$node/of_node/reg" || fail "cannot read provider DT reg"
            if [ -r "$node/resource" ]; then
                echo 'provider resources:'
                cat "$node/resource" || fail "cannot read provider resources"
            else
                echo 'provider resource sysfs attribute unavailable; DT reg recorded above'
            fi
            ;;
    esac
done
[ "$staging_count" -eq 1 ] || fail "expected one staging platform device, found $staging_count"
[ "$provider_count" -gt 0 ] || fail "no bound AXI DMA provider found"

tmp=$(mktemp -d) || fail "cannot create temporary log directory"
loaded=0
cleanup() {
    status=$?
    trap - 0 HUP INT TERM
    if [ "$loaded" -eq 1 ]; then
        if rmmod asr_staging; then
            echo 'PASS: module unloaded'
        else
            echo 'FAIL: module unload failed; inspect open users and kernel log'
            status=1
        fi
    fi
    rm -f "$tmp/staging.log" "$tmp/fixed.log"
    rmdir "$tmp" || status=1
    exit "$status"
}
trap cleanup 0
trap 'exit 1' HUP INT TERM
insmod "$module" || fail "insmod failed; inspect kernel log and DT/provider"
loaded=1
[ -c /dev/asr-staging ] || fail "probe did not create /dev/asr-staging"
# Check the identified staging device, not unrelated driver-directory symlinks.
binding=/sys/bus/platform/drivers/asr-staging/${staging_node##*/}
[ -L "$binding" ] && [ -L "$staging_node/driver" ] || fail "staging device not bound to driver"
echo "staging driver binding: $binding -> $(readlink "$binding")"
echo "staging device driver: $(readlink "$staging_node/driver")"

run_smoke() {
    binary=$1
    log=$2
    echo "running $binary /dev/asr-staging"
    if "$binary" /dev/asr-staging >"$log" 2>&1; then rc=0; else rc=$?; fi
    cat "$log"
    echo "smoke exit code: $rc"
    [ "$rc" -eq 0 ] || fail "smoke failed"
    if grep -q 'SKIP' "$log"; then fail "smoke skipped required coverage"; fi
    if grep -q 'FAIL' "$log"; then fail "smoke reported failure"
    fi
}
run_smoke "$staging_test" "$tmp/staging.log"
grep -q '^PASS: 0 failure(s)$' "$tmp/staging.log" || fail "missing staging completion"
grep -q '^PASS: last unmap releases charge$' "$tmp/staging.log" || fail "missing staging accounting evidence"
run_smoke "$fixed_test" "$tmp/fixed.log"
[ "$(grep -c '^PASS accepted nonzero token$' "$tmp/fixed.log")" -eq 2 ] || fail "both projections did not submit"
[ "$(grep -c '^PASS allocation charges returned$' "$tmp/fixed.log")" -eq 2 ] || fail "both projection accounting checks did not pass"
echo 'PASS: target staging and fixed-submit checks completed; final accounting returned to baseline'
