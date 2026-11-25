#!/bin/sh
# Test-only P3-005 Audio SG fixture. No ADC input or production UAPI.
set -u
exec 2>&1
fail() { echo "FAIL: $*"; exit 1; }
[ "$#" -eq 5 ] || { echo "usage: $0 <module.ko> <firmware.bin> <firmware_sha256> <run_id> --run-audio-sg"; exit 2; }
module=$1; firmware=$2; expected_hash=$3; run_id=$4
[ "$5" = --run-audio-sg ] || fail 'explicit --run-audio-sg opt-in required'
case "$run_id" in *[!A-Za-z0-9_]*|'') fail 'invalid run ID' ;; esac
[ "${#run_id}" -ge 8 ] && [ "${#run_id}" -le 32 ] || fail 'run ID must be 8 to 32 characters'
case "$expected_hash" in *[!0123456789abcdef]*|'') fail 'firmware hash must be lowercase SHA-256' ;; esac
[ "${#expected_hash}" -eq 64 ] || fail 'firmware hash must have 64 hex characters'
[ "$firmware" = /lib/firmware/navigator_audio_sg_probe.bin ] || fail 'unexpected firmware path'
script_dir=$(CDPATH= cd "$(dirname "$0")" && pwd) || fail 'cannot resolve runner directory'
parser="$script_dir/check_p3_005_audio_sg.awk"
profile="$script_dir/audio_sg_board_synthetic.json"
[ -r "$parser" ] && [ -r "$profile" ] || fail 'missing bundled parser or profile'
[ "$(id -u)" = 0 ] || fail 'run as root'
[ -f "$module" ] && [ -f "$firmware" ] || fail 'missing module or firmware'
for cmd in modinfo insmod rmmod uname od awk sha256sum readlink cat dmesg grep sed mktemp rm rmdir sleep tail; do
    command -v "$cmd" >/dev/null 2>&1 || fail "missing command: $cmd"
done
[ "$(uname -m)" = armv7l ] || fail 'expected ARM32 target'
[ "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1 ] || fail 'unexpected kernel release'
vermagic=$(modinfo -F vermagic "$module") || fail 'cannot read module vermagic'
vermagic=$(echo "$vermagic" | awk '{$1=$1; print}')
[ "$vermagic" = '6.12.40-xilinx-g31626ef92ff1 SMP preempt mod_unload modversions ARMv7 p2v8' ] || fail "unexpected module vermagic: $vermagic"
[ "$(modinfo -F name "$module")" = asr_audio_sg_probe ] || fail 'unexpected module name'
parameters=$(modinfo -p "$module") || fail 'module parameters unavailable'
for expected in 'result:.*int' 'completed:.*bool' 'safe:.*bool' 'quarantine:.*bool' 'allow_synthetic:.*bool'; do
    echo "$parameters" | grep -E "^$expected" >/dev/null || fail "missing required module parameter $expected"
done
[ ! -d /sys/module/asr_audio_sg_probe ] || fail 'audio SG probe already loaded'
[ -r /sys/class/fpga_manager/fpga0/state ] && [ "$(cat /sys/class/fpga_manager/fpga0/state)" = operating ] || fail 'FPGA manager not operating'
profile_hash=$(sha256sum "$profile") || fail 'profile hash failed'
set -- $profile_hash; profile_hash=${1:-}
[ "$profile_hash" = 59bb5bfbcb857182ac3a58d7999b7ef87fd4f3fbf4739be0961bcb59dcadfdbc ] || fail 'unexpected synthetic profile hash'
actual_hash=$(sha256sum "$firmware") || fail 'firmware hash failed'
set -- $actual_hash
[ "${1:-}" = "$expected_hash" ] || fail 'firmware hash mismatch'
echo 'P3-005 synthetic burst Audio SG probe; source is not a real ADC'
uname -a
printf 'module vermagic: %s\n' "$vermagic"
sha256sum "$module" "$parser" "$profile" || fail 'bundle input hash failed'
echo "firmware SHA-256: $actual_hash (file hash alone does not prove loaded image)"
bytes() {
    [ -r "$1" ] || return 1
    od -v -b "$1" | awk '{ for (i = 2; i <= NF; i++) { if (n++) printf " "; printf "%s", $i } } END { print "" }'
}
# Exact audio consumer/provider identity; do not claim the accelerator DMA.
provider=/sys/bus/platform/devices/40410000.dma
[ -d "$provider" ] || fail 'audio DMA provider missing'
[ "$(bytes "$provider/of_node/compatible")" = '170 154 156 170 054 141 170 151 055 144 155 141 055 061 056 060 060 056 141 000' ] || fail 'audio provider compatible mismatch'
[ "$(bytes "$provider/of_node/reg")" = '100 101 000 000 000 001 000 000' ] || fail 'audio provider register window mismatch'
[ "$(bytes "$provider/of_node/#dma-cells")" = '000 000 000 001' ] || fail 'unexpected DMA cells'
[ "$(bytes "$provider/of_node/xlnx,addrwidth")" = '000 000 000 040' ] || fail 'unexpected DMA address width'
[ "$(bytes "$provider/of_node/xlnx,sg-length-width")" = '000 000 000 020' ] || fail 'unexpected SG length width'
[ -e "$provider/of_node/xlnx,include-sg" ] || fail 'SG property missing'
[ -L "$provider/driver" ] || fail 'audio DMA provider unbound'
provider_driver=$(readlink "$provider/driver") || fail 'cannot read audio DMA provider driver'
[ "${provider_driver##*/}" = xilinx-vdma ] || fail 'unexpected audio DMA provider driver'
child="$provider/of_node/dma-channel-s2mm"
[ "$(bytes "$child/compatible")" = '170 154 156 170 054 141 170 151 055 144 155 141 055 163 062 155 155 055 143 150 141 156 156 145 154 000' ] || fail 'unexpected audio DMA channel'
[ "$(bytes "$child/interrupts")" = '000 000 000 000 000 000 000 040 000 000 000 004' ] || fail 'unexpected audio DMA interrupt'
[ "$(bytes "$child/xlnx,datawidth")" = '000 000 000 040' ] || fail 'unexpected stream width'
[ "$(bytes "$child/dma-channels")" = '000 000 000 001' ] || fail 'unexpected channel count'
[ ! -e "$child/xlnx,include-dre" ] || fail 'unexpected audio DMA DRE'
consumers=0
for node in /sys/bus/platform/devices/*; do
    [ -r "$node/of_node/compatible" ] || continue
    compat=$(bytes "$node/of_node/compatible") || fail "cannot read compatible: $node"
    if [ "$compat" = '141 163 162 054 156 141 166 151 147 141 164 157 162 055 141 165 144 151 157 055 163 147 055 164 145 163 164 055 166 061 000' ]; then
        consumers=$((consumers+1)); consumer=$node
    fi
done
[ "$consumers" -eq 1 ] || fail "expected one audio SG consumer, found $consumers"
[ "${consumer##*/}" = 43c20000.asr-audio-sg ] || fail "unexpected audio SG consumer: $consumer"
[ ! -L "$consumer/driver" ] || fail 'audio SG consumer already bound'
[ "$(bytes "$consumer/of_node/reg")" = '103 302 000 000 000 001 000 000' ] || fail 'audio source GPIO register window mismatch'
[ "$(bytes "$consumer/of_node/reg-names")" = '146 151 170 164 165 162 145 000' ] || fail 'audio source GPIO reg-names mismatch'
[ "$(bytes "$consumer/of_node/firmware-name")" = '156 141 166 151 147 141 164 157 162 137 141 165 144 151 157 137 163 147 137 160 162 157 142 145 056 142 151 156 000' ] || fail 'DT firmware name mismatch'
[ "$(bytes "$consumer/of_node/asr,build-id")" = '365 000 005 001' ] || fail 'DT build ID mismatch'
[ "$(bytes "$consumer/of_node/asr,profile-id")" = '155 065 055 141 165 144 151 157 055 163 147 055 142 157 141 162 144 055 163 171 156 164 150 145 164 151 143 055 166 061 000' ] || fail 'DT profile ID mismatch'
profile_oct=$(printf '%s\0' "$profile_hash" | od -v -b | awk '{ for (i = 2; i <= NF; i++) { if (n++) printf " "; printf "%s", $i } } END { print "" }') || fail 'cannot encode profile hash'
[ "$(bytes "$consumer/of_node/asr,profile-sha256")" = "$profile_oct" ] || fail 'DT and bundled profile hashes differ'

[ "$(bytes "$consumer/of_node/dma-names")" = '163 062 155 155 000' ] || fail 'audio DMA channel name mismatch'
phandle=$(bytes "$provider/of_node/phandle") || fail 'audio DMA phandle missing'
set -- $phandle
[ "$#" -eq 4 ] && [ "$phandle" != '000 000 000 000' ] || fail 'invalid audio DMA phandle'
[ "$(bytes "$consumer/of_node/dmas")" = "$phandle 000 000 000 001" ] || fail 'audio DMA phandle/channel mismatch'
echo "audio provider=$provider driver=$provider_driver consumer=$consumer phandle=$phandle SPI=32"
tmp=$(mktemp -d) || fail 'cannot create temporary directory'
loaded=0; unload_allowed=0; collector_pid=
cleanup() {
    status=$?
    trap - 0 HUP INT TERM
    if [ -n "$collector_pid" ]; then kill -TERM "$collector_pid" 2>/dev/null || :; wait "$collector_pid" 2>/dev/null || :; fi
    if [ "$status" -ne 0 ] && [ -s "$tmp/kmsg" ]; then
        echo 'Captured current-run kernel records before failure (may be incomplete):'
        grep -F "ASR_P3005_SG $run_id " "$tmp/kmsg" | sed 's/^.*ASR_P3005_SG /ASR_P3005_SG /' || :
        [ ! -s "$tmp/kmsg_err" ] || cat "$tmp/kmsg_err"
    fi
    if [ "$loaded" -eq 1 ]; then
        if [ "$unload_allowed" -eq 1 ]; then
            if rmmod asr_audio_sg_probe && [ ! -d /sys/module/asr_audio_sg_probe ]; then echo 'PASS: audio SG test module unloaded'; else echo 'FAIL: audio SG module unload or removal check failed'; status=1; fi
        else
            echo 'FAIL: audio SG module retained: inspect job, DMA and references before any further action'
            status=1
        fi
    fi
    rm -f "$tmp/before" "$tmp/after" "$tmp/smoke" "$tmp/markers" "$tmp/trace" "$tmp/irq_before" "$tmp/irq_after" "$tmp/done" "$tmp/timed_out" "$tmp/kmsg" "$tmp/kmsg_err"
    rmdir "$tmp" || status=1
    exit "$status"
}
trap cleanup 0
trap 'exit 1' HUP INT TERM
dmesg -s 262144 > "$tmp/before" || fail 'cannot snapshot kernel log'
cat /proc/interrupts > "$tmp/irq_before" || fail 'cannot snapshot IRQ counters before'
echo 'IRQ counters before:'
cat "$tmp/irq_before"
if grep -F "ASR_P3005_SG $run_id " "$tmp/before" >/dev/null; then fail 'run ID already exists in kernel log'; fi
[ -r /dev/kmsg ] && [ -w /dev/kmsg ] || fail '/dev/kmsg must be readable and writable for loss-detectable capture'
cat /dev/kmsg > "$tmp/kmsg" 2> "$tmp/kmsg_err" &
collector_pid=$!
# Let the reader start before insmod can emit this run's first record.
sleep 1
kill -0 "$collector_pid" 2>/dev/null || { cat "$tmp/kmsg_err"; fail 'kernel log collector exited before test'; }
if grep -F "ASR_P3005_SG $run_id " "$tmp/kmsg" >/dev/null; then fail 'run ID already exists in captured kernel history'; fi
begin_sentinel="ASR_P3005_SG_BEGIN $run_id pid=$$"
printf '<6>%s\n' "$begin_sentinel" > /dev/kmsg || fail 'cannot write kernel log begin sentinel'
seen=0; tries=0
while [ "$tries" -lt 10 ]; do
    if grep -F "$begin_sentinel" "$tmp/kmsg" >/dev/null; then seen=1; break; fi
    kill -0 "$collector_pid" 2>/dev/null || { cat "$tmp/kmsg_err"; fail 'kernel log collector stopped before begin sentinel'; }
    sleep 1; tries=$((tries+1))
done
[ "$seen" -eq 1 ] || fail 'kernel log begin sentinel not observed'
if insmod "$module" enable=1 allow_synthetic=1 "run_id=$run_id"; then loaded=1
else
    [ ! -d /sys/module/asr_audio_sg_probe ] || loaded=1
    dmesg -s 262144 | tail -n 40
    fail 'insmod failed'
fi
param=/sys/module/asr_audio_sg_probe/parameters
for name in result completed safe quarantine; do [ -r "$param/$name" ] || fail "missing module parameter $name"; done
attempt=0
while :; do
    value=$(cat "$param/result") || fail 'cannot read module result'
    completed=$(cat "$param/completed") || fail 'cannot read completed'
    case "$completed" in Y|1) break ;; N|0) ;; *) fail "invalid completed=$completed" ;; esac
    [ "$attempt" -lt 120 ] || fail 'test still pending after 120 seconds; preserve module and hardware'
    sleep 1; attempt=$((attempt+1))
done
# Re-read result after completed=1: the preceding result read may have raced publication.
value=$(cat "$param/result") || fail 'cannot read final module result'
safe=$(cat "$param/safe") || fail 'cannot read safe'
quarantine=$(cat "$param/quarantine") || fail 'cannot read quarantine'
echo "module completed=$completed result=$value safe=$safe quarantine=$quarantine"
# A sentinel establishes that the streaming reader consumed all earlier
# records. A short dmesg snapshot is diagnostic only and cannot replace it.
kill -0 "$collector_pid" 2>/dev/null || { cat "$tmp/kmsg_err"; fail 'kernel log collector exited during test'; }
sentinel="ASR_P3005_SG_END $run_id pid=$$"
printf '<6>%s\n' "$sentinel" > /dev/kmsg || fail 'cannot write kernel log sentinel'
seen=0; tries=0
while [ "$tries" -lt 10 ]; do
    if grep -F "$sentinel" "$tmp/kmsg" >/dev/null; then seen=1; break; fi
    kill -0 "$collector_pid" 2>/dev/null || { cat "$tmp/kmsg_err"; fail 'kernel log collector stopped before sentinel'; }
    sleep 1; tries=$((tries+1))
done
[ "$seen" -eq 1 ] || fail 'kernel log sentinel not observed'
kill -TERM "$collector_pid" 2>/dev/null || fail 'kernel log collector was not live after sentinel'
wait "$collector_pid" 2>/dev/null || :
collector_pid=
[ ! -s "$tmp/kmsg_err" ] || { cat "$tmp/kmsg_err"; fail 'kernel log reader reported loss or failure'; }
# /dev/kmsg prefixes each record with priority,sequence,time,flags. Any gap
# after this run begins means the reader missed records; never infer success.
awk -v begin="$begin_sentinel" -v sentinel="$sentinel" '
/^[0-9]+,[0-9]+,[0-9]+,/ {
 split($0,a,",");seq=a[2]+0
 if(index($0,begin)) { if(active || found)bad=1; active=1; last=seq; next }
 if(active && seq!=last+1) bad=1
 if(active) last=seq
 if(index($0,sentinel)) { if(!active)bad=1; found=1; active=0; exit }
}
END {if(!found || bad)exit 1}
' "$tmp/kmsg" || fail 'kernel log sequence gap or missing run/sentinel'
dmesg -s 262144 > "$tmp/after" || fail 'cannot snapshot kernel log'
cat /proc/interrupts > "$tmp/irq_after" || fail 'cannot snapshot IRQ counters after'
echo 'IRQ counters after:'
cat "$tmp/irq_after"
echo "kernel log streaming sentinel: $sentinel"
grep -F "ASR_P3005_SG $run_id " "$tmp/kmsg" | sed 's/^.*ASR_P3005_SG /ASR_P3005_SG /' > "$tmp/trace" || :
cat "$tmp/trace"
[ "$value" = 0 ] || fail "module result=$value; preserve module and hardware"
case "$safe:$quarantine" in Y:N|Y:0|1:N|1:0) ;; *) fail "unsafe or quarantined: safe=$safe quarantine=$quarantine" ;; esac
if grep -E 'FAIL|QUARANTINE|DT_FAIL|IRQ_BAD' "$tmp/trace" >/dev/null; then fail 'kernel reported failure or quarantine'; fi
grep -F "ASR_P3005_SG $run_id " "$tmp/kmsg" | sed 's/^.*ASR_P3005_SG /ASR_P3005_SG /' > "$tmp/markers" || fail 'missing result markers'
# Derive all expected bytes and trace relationships in a separate oracle.
awk -v run="$run_id" -v profile_hash="$profile_hash" -f "$parser" "$tmp/trace" || fail 'audio SG trace or byte oracle failed'
irq=$(awk '$3=="CONFIG" {for(i=4;i<=NF;i++){split($i,a,"=");if(a[1]=="linux_irq") {count++;value=a[2]}}} END{if(count!=1 || value !~ /^[0-9]+$/ || value+0<=0)exit 1;print value}' "$tmp/trace") || fail 'unique Linux IRQ unavailable'
irq_count() {
    awk -v irq="$1" '
    $1==irq ":" {
        found++; if(index($0,"xilinx-dma")==0) bad=1
        for(i=2;i<=NF && $i~/^[0-9]+$/;i++) total+=$i
    }
    END { if(found!=1 || bad)exit 1; printf "%.0f",total }
    ' "$2"
}
before_count=$(irq_count "$irq" "$tmp/irq_before") || fail 'provider IRQ missing or changed before test'
after_count=$(irq_count "$irq" "$tmp/irq_after") || fail 'provider IRQ missing or changed after test'
case "$before_count:$after_count" in *[!0-9:]*) fail 'invalid IRQ counts' ;; esac
[ "$after_count" -ge "$before_count" ] || fail 'provider IRQ counter decreased'
delta=$((after_count-before_count))
[ "$delta" -ge 3 ] || fail "provider IRQ delta=$delta; three batches require at least three interrupts"
echo "provider Linux IRQ=$irq before=$before_count after=$after_count delta=$delta"
# All independent evidence passed. Only normal unload is permitted.
unload_allowed=1
if rmmod asr_audio_sg_probe && [ ! -d /sys/module/asr_audio_sg_probe ] && [ ! -L "$consumer/driver" ]; then
    loaded=0
    echo 'PASS: audio SG test module unloaded'
else
    unload_allowed=0
    fail 'normal module unload or unbind check failed'
fi
echo 'PASS: AUDIO_SG_BOARD_OWNERSHIP'
