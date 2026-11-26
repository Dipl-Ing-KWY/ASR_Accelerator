#!/bin/sh
# P4-005 fixed projection DMA/PL board runner. Never starts without explicit opt-in.
set -u
exec 2>&1

fail() { echo "FAIL: $*"; exit 1; }
usage() {
    echo "usage: $0 <module.ko> <fpga.bin> <fpga_sha256> <vectors.bin> <vectors_sha256> <source_manifest_sha256> <validation_sha256> <run_id> --run-projection" >&2
    exit 2
}
[ "$#" -eq 9 ] || usage
module=$1; fpga=$2; expected_fpga=$3; vectors=$4; expected_vectors=$5
expected_manifest=$6; expected_validation=$7; run_id=$8
[ "$9" = --run-projection ] || fail 'explicit --run-projection opt-in required'
joint=${ASR_P4_005_EXPECT_AUDIO_SG:-0}
array_side=${ASR_PROJECTION_REPLAY_ARRAY_SIDE:-8}
case "$array_side:$joint:$fpga" in
    8:0:/lib/firmware/asr/asr-p4005-projection.bin|8:1:/lib/firmware/asr/asr-navigator-joint-probe.bin)
        vector_name=p4_005_projection_replay_v1.bin
        out_bytes=38920; ffn3_bytes=10248; result_bytes=256; btt_oct=020 ;;
    16:0:/lib/firmware/asr/asr-navigator-16x16-projection.bin)
        vector_name=navigator_16x16_projection_replay_v1.bin
        out_bytes=77832; ffn3_bytes=20488; result_bytes=1024; btt_oct=021 ;;
    *) fail 'unexpected FPGA firmware for selected provider topology' ;;
esac
case "$run_id" in *[!A-Za-z0-9_]*|'') fail 'invalid run ID' ;; esac
[ "${#run_id}" -ge 8 ] && [ "${#run_id}" -le 32 ] || fail 'run ID must be 8 to 32 characters'
for hash in "$expected_fpga" "$expected_vectors" "$expected_manifest" "$expected_validation"; do
    case "$hash" in *[!0123456789abcdef]*|'') fail 'expected hashes must be lowercase SHA-256' ;; esac
    [ "${#hash}" -eq 64 ] || fail 'expected hash must have 64 hex characters'
done
[ "$(id -u)" = 0 ] || fail 'run as root'
[ -f "$module" ] && [ -f "$fpga" ] && [ -f "$vectors" ] || fail 'module, FPGA firmware or vector payload missing'
[ "$vectors" = "/lib/firmware/asr/$vector_name" ] || fail 'unexpected vector payload path'
for cmd in modinfo insmod uname od awk sha256sum readlink cat dmesg grep sed cmp mkdir dirname basename cp wc sleep dd; do
    command -v "$cmd" >/dev/null 2>&1 || fail "missing command: $cmd"
done
[ "$(uname -m)" = armv7l ] || fail 'expected ARM32 target'
[ "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1 ] || fail 'unexpected kernel release'
vermagic=$(modinfo -F vermagic "$module") || fail 'cannot read module vermagic'
vermagic=$(echo "$vermagic" | awk '{$1=$1; print}')
[ "$vermagic" = '6.12.40-xilinx-g31626ef92ff1 SMP preempt mod_unload modversions ARMv7 p2v8' ] || fail "unexpected module vermagic: $vermagic"
[ "$(modinfo -F name "$module")" = asr_projection_replay ] || fail 'unexpected module name'
modinfo -p "$module" | grep -E '^enable:.*(bool|int)' >/dev/null || fail 'module lacks enable opt-in parameter'
modinfo -p "$module" | grep -E '^run_id:.*charp' >/dev/null || fail 'module lacks run_id parameter'
[ ! -d /sys/module/asr_staging ] && [ ! -e /dev/asr-staging ] || fail 'staging is active'
for busy in asr_dma_loopback asr_m6_joint_probe asr_m6_async_probe asr_projection_replay; do
    [ ! -d "/sys/module/$busy" ] || fail "test module already loaded: $busy"
done
[ -r /sys/class/fpga_manager/fpga0/state ] && [ "$(cat /sys/class/fpga_manager/fpga0/state)" = operating ] || fail 'FPGA manager not operating'

hash_file() {
    result=$(sha256sum "$1") || return 1
    set -- $result
    printf '%s\n' "${1:-}"
}
actual_fpga=$(hash_file "$fpga") || fail 'FPGA firmware hash failed'
actual_vectors=$(hash_file "$vectors") || fail 'vector payload hash failed'
[ "$actual_fpga" = "$expected_fpga" ] || fail 'FPGA firmware SHA-256 mismatch'
[ "$actual_vectors" = "$expected_vectors" ] || fail 'vector payload SHA-256 mismatch'
ffn3_offset=$((out_bytes + result_bytes))
ffn3_golden_offset=$((ffn3_offset + ffn3_bytes))
[ "$(wc -c < "$vectors" | awk '{print $1}')" = "$((ffn3_golden_offset + result_bytes))" ] || fail 'unexpected vector payload byte count'

# Keep complete evidence. No module unload, firmware operation, or cleanup is done here.
evidence_root=${ASR_P4_005_EVIDENCE_ROOT:-reports/P4-005}
evidence="$evidence_root/$run_id"
[ ! -e "$evidence" ] || fail "evidence path already exists: $evidence"
mkdir -p "$evidence" || fail 'cannot create evidence directory'
cp "$module" "$evidence/module.ko" || fail 'cannot archive module'
cp "$fpga" "$evidence/fpga.bin" || fail 'cannot archive FPGA firmware'
cp "$vectors" "$evidence/vectors.bin" || fail 'cannot archive vector payload'
cp "$(dirname "$0")/check_p4_005_projection_replay.awk" "$evidence/checker.awk" || fail 'cannot archive checker'
dd if="$vectors" of="$evidence/out_tx.bin" bs=1 skip=0 count="$out_bytes" 2>/dev/null || fail 'cannot extract OUT input bytes'
dd if="$vectors" of="$evidence/out_golden.bin" bs=1 skip="$out_bytes" count="$result_bytes" 2>/dev/null || fail 'cannot extract OUT golden bytes'
dd if="$vectors" of="$evidence/ffn3_tx.bin" bs=1 skip="$ffn3_offset" count="$ffn3_bytes" 2>/dev/null || fail 'cannot extract FFN3 input bytes'
dd if="$vectors" of="$evidence/ffn3_golden.bin" bs=1 skip="$ffn3_golden_offset" count="$result_bytes" 2>/dev/null || fail 'cannot extract FFN3 golden bytes'
out_tx_sha=$(hash_file "$evidence/out_tx.bin") || fail 'cannot hash OUT input bytes'
out_gold_sha=$(hash_file "$evidence/out_golden.bin") || fail 'cannot hash OUT golden bytes'
ffn3_tx_sha=$(hash_file "$evidence/ffn3_tx.bin") || fail 'cannot hash FFN3 input bytes'
ffn3_gold_sha=$(hash_file "$evidence/ffn3_golden.bin") || fail 'cannot hash FFN3 golden bytes'
{
    printf 'run_id=%s\n' "$run_id"
    printf 'kernel=%s\n' "$(uname -a)"
    printf 'module=%s\n' "$module"
    printf 'module_sha256=%s\n' "$(hash_file "$module")"
    printf 'module_vermagic=%s\n' "$vermagic"
    printf 'fpga=%s\nfpga_sha256=%s\n' "$fpga" "$actual_fpga"
    printf 'vectors=%s\nvectors_sha256=%s\n' "$vectors" "$actual_vectors"
    printf 'source_manifest_sha256=%s\nvalidation_sha256=%s\n' "$expected_manifest" "$expected_validation"
    printf 'out_tx_sha256=%s\nout_golden_sha256=%s\n' "$out_tx_sha" "$out_gold_sha"
    printf 'ffn3_tx_sha256=%s\nffn3_golden_sha256=%s\n' "$ffn3_tx_sha" "$ffn3_gold_sha"
    printf 'opt_in=--run-projection\n'
} > "$evidence/package_identity.txt"

bytes() {
    [ -r "$1" ] || return 1
    od -b "$1" | awk '{ for (i = 2; i <= NF; i++) { if (n++) printf " "; printf "%s", $i } } END { print "" }'
}
providers=0; consumers=0; audio_providers=0
for node in /sys/bus/platform/devices/*; do
    [ -r "$node/of_node/compatible" ] || continue
    compat=$(bytes "$node/of_node/compatible") || fail "cannot read compatible: $node"
    case "$compat" in
        '170 154 156 170 054 141 170 151 055 144 155 141 055 061 056 060 060 056 141 000')
            if [ "${node##*/}" = 40410000.dma ] && [ "$joint" -eq 1 ]; then
                [ -r "$node/of_node/xlnx,include-sg" ] &&
                    [ "$(bytes "$node/of_node/reg")" = '100 101 000 000 000 001 000 000' ] &&
                    [ "$(basename "$(readlink "$node/driver")")" = xilinx-vdma ] ||
                    fail 'unexpected Audio SG provider identity'
                audio_providers=$((audio_providers+1))
            else
                providers=$((providers+1)); provider=$node
            fi ;;
        '141 163 162 054 156 141 166 151 147 141 164 157 162 055 155 066 055 152 157 151 156 164 055 166 061 000') : ;;
        '141 163 162 054 156 141 166 151 147 141 164 157 162 055 160 162 157 152 145 143 164 151 157 156 055 162 145 160 154 141 171 055 166 061 000') consumers=$((consumers+1)); consumer=$node ;;
    esac
done
[ "$providers" -eq 1 ] && [ "$consumers" -eq 1 ] || fail "expected one DMA provider and projection consumer, found $providers/$consumers"
[ "$audio_providers" -eq "$joint" ] || fail "unexpected Audio SG provider count $audio_providers"
[ "${provider##*/}" = 40400000.dma ] || fail 'unexpected DMA provider'
[ "$(bytes "$provider/of_node/xlnx,sg-length-width")" = "000 000 000 $btt_oct" ] || fail 'unexpected DMA BTT width'
[ "$(bytes "$provider/of_node/reg")" = '100 100 000 000 000 001 000 000' ] || fail 'unexpected DMA register window'
[ -L "$provider/driver" ] || fail 'DMA provider unbound'
provider_driver=$(readlink "$provider/driver") || fail 'cannot read DMA driver'
[ "${provider_driver##*/}" = xilinx-vdma ] || fail 'unexpected DMA driver'
[ ! -L "$consumer/driver" ] || fail 'projection consumer already bound'
phandle=$(bytes "$provider/of_node/phandle") || fail 'provider phandle unavailable'
set -- $phandle
[ "$#" -eq 4 ] && [ "$phandle" != '000 000 000 000' ] || fail 'invalid provider phandle'
[ "$(bytes "$consumer/of_node/dma-names")" = '155 155 062 163 000 163 062 155 155 000' ] || fail 'unexpected DMA names'
[ "$(bytes "$consumer/of_node/dmas")" = "$phandle 000 000 000 000 $phandle 000 000 000 001" ] || fail 'unexpected provider channels'
[ "${consumer##*/}" = 43c00000.asr-projection-replay ] || fail "unexpected consumer device: $consumer"
[ "$(bytes "$consumer/of_node/reg")" = '103 300 000 000 000 001 000 000 103 301 000 000 000 001 000 000' ] || fail 'unexpected M6/GPIO register windows'
[ "$(bytes "$consumer/of_node/reg-names")" = '155 066 000 147 160 151 157 000' ] || fail 'unexpected register names'
[ "$(bytes "$consumer/of_node/interrupts")" = '000 000 000 000 000 000 000 037 000 000 000 004' ] || fail 'unexpected M6 interrupt SPI/flags'
echo "provider=$provider driver=$provider_driver phandle=$phandle consumer=$consumer" | tee "$evidence/device_tree.txt"

dmesg > "$evidence/dmesg.before.log" || fail 'cannot snapshot kernel log'
if grep -F "ASR_P4_005_REPLAY $run_id " "$evidence/dmesg.before.log" >/dev/null || grep -F "ASR_P4_005_REPLAY_TRACE $run_id " "$evidence/dmesg.before.log" >/dev/null; then
    fail 'run ID already present in kernel log'
fi
echo "run_id: $run_id"
insmod "$module" enable=1 "run_id=$run_id" || fail 'insmod failed; module state retained for inspection'
loaded=1
result=/sys/module/asr_projection_replay/parameters/result
[ -r "$result" ] || fail 'module result capability unavailable; module left loaded'
attempt=0
while :; do
    value=$(cat "$result") || fail 'cannot read module result; module left loaded'
    case "$value" in -115) ;; 0|-[0-9]*) break ;; *) fail "invalid module result: $value" ;; esac
    [ "$attempt" -lt 300 ] || fail 'module did not complete within 300 seconds; left loaded'
    sleep 1; attempt=$((attempt+1))
done
dmesg > "$evidence/dmesg.after.log" || fail 'cannot snapshot result log; module left loaded'
grep -F "ASR_P4_005_REPLAY $run_id " "$evidence/dmesg.after.log" | sed 's/^.*ASR_P4_005_REPLAY /ASR_P4_005_REPLAY /' > "$evidence/terminal.log" || :
grep -F "ASR_P4_005_REPLAY_TRACE $run_id " "$evidence/dmesg.after.log" | sed 's/^.*ASR_P4_005_REPLAY_TRACE /ASR_P4_005_REPLAY_TRACE /' > "$evidence/trace.log" || :
cat "$evidence/terminal.log"
echo 'Projection replay raw trace:'
cat "$evidence/trace.log"
[ "$value" = 0 ] || fail "module result=$value; module left loaded"
if grep -E 'FAIL|SKIP|QUARANTINE|ISOLATE' "$evidence/terminal.log" "$evidence/trace.log" >/dev/null; then fail 'failure, skipped coverage or quarantine in current log; module left loaded'; fi
awk -v array_side="$array_side" -v run_id="$run_id" -v expected_fpga="$expected_fpga" -v expected_vectors="$expected_vectors" \
    -v expected_manifest="$expected_manifest" -v expected_validation="$expected_validation" \
    -v out_tx="$out_tx_sha" -v out_gold="$out_gold_sha" -v ffn3_tx="$ffn3_tx_sha" -v ffn3_gold="$ffn3_gold_sha" \
    -f "$(dirname "$0")/check_p4_005_projection_replay.awk" \
    "$evidence/terminal.log" "$evidence/trace.log" || fail 'result/trace contract failed; module left loaded'
echo 'PASS: P4-005 projection replay evidence validated; module remains loaded'
