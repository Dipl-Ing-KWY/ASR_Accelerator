#!/bin/sh
# Test-only P3-004 joint M6 + Simple DMA target fixture. Never run automatically.
set -u
exec 2>&1
fail() { echo "FAIL: $*"; exit 1; }
[ "$#" -eq 5 ] || { echo "usage: $0 <module.ko> <firmware.bin> <firmware_sha256> <run_id> --run-joint"; exit 2; }
module=$1; firmware=$2; expected_hash=$3; run_id=$4
[ "$5" = --run-joint ] || fail 'explicit --run-joint opt-in required'
case "$run_id" in *[!A-Za-z0-9_]*|'') fail 'invalid run ID' ;; esac
[ "${#run_id}" -ge 8 ] && [ "${#run_id}" -le 32 ] || fail 'run ID must be 8 to 32 characters'
case "$expected_hash" in *[!0123456789abcdef]*|'') fail 'firmware hash must be lowercase SHA-256' ;; esac
[ "${#expected_hash}" -eq 64 ] || fail 'firmware hash must have 64 hex characters'
[ "$(id -u)" = 0 ] || fail 'run as root'
[ -f "$module" ] && [ -f "$firmware" ] || fail 'module or firmware missing'
for cmd in modinfo insmod rmmod uname od awk sha256sum readlink cat dmesg grep sed cmp mktemp rm rmdir sleep tail; do
    command -v "$cmd" >/dev/null 2>&1 || fail "missing command: $cmd"
done
[ "$(uname -m)" = armv7l ] || fail 'expected ARM32 target'
[ "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1 ] || fail 'unexpected kernel release'
vermagic=$(modinfo -F vermagic "$module") || fail 'cannot read module vermagic'
# Normalize only surrounding whitespace, compare every kernel ABI token.
vermagic=$(echo "$vermagic" | awk '{$1=$1; print}')
[ "$vermagic" = '6.12.40-xilinx-g31626ef92ff1 SMP preempt mod_unload modversions ARMv7 p2v8' ] || fail "unexpected module vermagic: $vermagic"
[ "$(modinfo -F name "$module")" = asr_m6_joint_probe ] || fail 'unexpected module name'
modinfo -p "$module" | grep -E '^result:.*int' >/dev/null || fail 'module lacks pending/result capability'
[ ! -d /sys/module/asr_staging ] && [ ! -e /dev/asr-staging ] || fail 'staging is active'
[ ! -d /sys/module/asr_dma_loopback ] && [ ! -d /sys/module/asr_m6_joint_probe ] || fail 'test module already loaded'
[ -r /sys/class/fpga_manager/fpga0/state ] && [ "$(cat /sys/class/fpga_manager/fpga0/state)" = operating ] || fail 'FPGA manager not operating'
actual_hash=$(sha256sum "$firmware") || fail 'firmware hash failed'
set -- $actual_hash
[ "${1:-}" = "$expected_hash" ] || fail 'firmware hash mismatch'
echo 'P3-004 synthetic M6 + DMA joint probe; not production compute'
uname -a
printf 'module vermagic: %s\n' "$vermagic"
sha256sum "$module" || fail 'module hash failed'
echo "firmware SHA-256: $actual_hash (file hash alone does not prove loaded image)"
bytes() {
    [ -r "$1" ] || return 1
    od -b "$1" | awk '{ for (i = 2; i <= NF; i++) { if (n++) printf " "; printf "%s", $i } } END { print "" }'
}
providers=0; consumers=0
for node in /sys/bus/platform/devices/*; do
    [ -r "$node/of_node/compatible" ] || continue
    compat=$(bytes "$node/of_node/compatible") || fail "cannot read compatible: $node"
    case "$compat" in
        '170 154 156 170 054 141 170 151 055 144 155 141 055 061 056 060 060 056 141 000') providers=$((providers+1)); provider=$node ;;
        '141 163 162 054 156 141 166 151 147 141 164 157 162 055 155 066 055 152 157 151 156 164 055 166 061 000') consumers=$((consumers+1)); consumer=$node ;;
    esac
done
[ "$providers" -eq 1 ] && [ "$consumers" -eq 1 ] || fail "expected one provider and consumer, found $providers/$consumers"
[ "${provider##*/}" = 40400000.dma ] || fail 'unexpected DMA provider'
[ "$(bytes "$provider/of_node/reg")" = '100 100 000 000 000 001 000 000' ] || fail 'unexpected DMA register window'
[ -L "$provider/driver" ] || fail 'DMA provider unbound'
provider_driver=$(readlink "$provider/driver") || fail 'cannot read DMA driver'
[ "${provider_driver##*/}" = xilinx-vdma ] || fail 'unexpected DMA driver'
[ ! -L "$consumer/driver" ] || fail 'joint consumer already bound'
phandle=$(bytes "$provider/of_node/phandle") || fail 'provider phandle unavailable'
set -- $phandle
[ "$#" -eq 4 ] && [ "$phandle" != '000 000 000 000' ] || fail 'invalid provider phandle'
[ "$(bytes "$consumer/of_node/dma-names")" = '155 155 062 163 000 163 062 155 155 000' ] || fail 'unexpected DMA names'
[ "$(bytes "$consumer/of_node/dmas")" = "$phandle 000 000 000 000 $phandle 000 000 000 001" ] || fail 'unexpected DMA phandles or channels'
echo "provider=$provider driver=$provider_driver phandle=$phandle consumer=$consumer"
[ "$firmware" = /lib/firmware/asr-p3004-m6-joint.bin ] || fail 'firmware must be /lib/firmware/asr-p3004-m6-joint.bin'
[ "${consumer##*/}" = 43c00000.asr-m6-joint ] || fail "unexpected consumer platform device: $consumer"
[ "$(bytes "$consumer/of_node/reg")" = '103 300 000 000 000 001 000 000 103 301 000 000 000 001 000 000' ] || fail 'unexpected M6/GPIO register windows'
[ "$(bytes "$consumer/of_node/reg-names")" = '155 066 000 147 160 151 157 000' ] || fail 'unexpected register names'
[ "$(bytes "$consumer/of_node/interrupts")" = '000 000 000 000 000 000 000 037 000 000 000 004' ] || fail 'unexpected M6 interrupt SPI/flags'
echo "consumer reg: $(bytes "$consumer/of_node/reg"); interrupt: $(bytes "$consumer/of_node/interrupts")"

tmp=$(mktemp -d) || fail 'cannot create temporary directory'
loaded=0; unload_allowed=0; quarantine=0
cleanup() {
    status=$?
    trap - 0 HUP INT TERM
    if [ "$loaded" -eq 1 ]; then
        if [ "$unload_allowed" -eq 1 ] && [ "$quarantine" -eq 0 ]; then
            if rmmod asr_m6_joint_probe; then echo 'PASS: test module unloaded'; else echo 'FAIL: unload failed'; status=1; fi
        else
            echo 'FAIL: module left loaded; result not fully verified or quarantined; inspect target before further action'
            status=1
        fi
    fi
    rm -f "$tmp/before" "$tmp/after" "$tmp/markers" "$tmp/trace" "$tmp/expected"
    rmdir "$tmp" || status=1
    exit "$status"
}
trap cleanup 0
trap 'exit 1' HUP INT TERM
dmesg > "$tmp/before" || fail 'cannot snapshot kernel log'
if grep -F "ASR_P3004_M6 $run_id " "$tmp/before" >/dev/null || grep -F "ASR_P3004_M6_TRACE $run_id " "$tmp/before" >/dev/null; then
    fail 'run ID already present in kernel log'
fi
echo "run_id: $run_id"
if insmod "$module" enable=1 "run_id=$run_id"; then loaded=1
else
    [ ! -d /sys/module/asr_m6_joint_probe ] || loaded=1
    dmesg | tail -n 40
    fail 'insmod failed'
fi
result=/sys/module/asr_m6_joint_probe/parameters/result
[ -r "$result" ] || fail 'module result capability unavailable'
attempt=0
while :; do
    value=$(cat "$result") || fail 'cannot read module result'
    case "$value" in -115) ;; 0|-[0-9]*) break ;; *) fail "invalid module result: $value" ;; esac
    [ "$attempt" -lt 120 ] || fail 'module did not complete within 120 seconds'
    sleep 1; attempt=$((attempt+1))
done
dmesg > "$tmp/after" || fail 'cannot snapshot result log'
grep -F "ASR_P3004_M6 $run_id " "$tmp/after" | sed 's/^.*ASR_P3004_M6 /ASR_P3004_M6 /' > "$tmp/markers" || :
grep -F "ASR_P3004_M6_TRACE $run_id " "$tmp/after" | sed 's/^.*ASR_P3004_M6_TRACE /ASR_P3004_M6_TRACE /' > "$tmp/trace" || :
cat "$tmp/markers"
echo 'DMA and M6 trace (same kernel log snapshot):'
cat "$tmp/trace"
if grep -F QUARANTINE "$tmp/markers" "$tmp/trace" >/dev/null; then quarantine=1; fi
[ "$value" = 0 ] || fail "module result=$value"
[ "$quarantine" -eq 0 ] || fail 'module quarantined resources'
if grep -E 'FAIL|SKIP|QUARANTINE' "$tmp/markers" "$tmp/trace" >/dev/null; then fail 'failure, skipped coverage or quarantine in current log'; fi

{
    echo "ASR_P3004_M6 $run_id FULL in=16 out=8 actual=8 armed=1 start=1 tx=1 rx=1 pl=1 guards=1 pass=1"
    echo "ASR_P3004_M6 $run_id TAIL in=21 out=13 actual=13 armed=1 start=1 tx=1 rx=1 pl=1 guards=1 pass=1"
    echo "ASR_P3004_M6 $run_id TIMEOUT armed=1 start=1 tx_issued=0 aborted=1 halted=1 local_reset=1 guards=1 pass=1"
    echo "ASR_P3004_M6 $run_id RETRY in=21 out=13 actual=13 armed=1 start=1 tx=1 rx=1 pl=1 guards=1 pass=1"
    echo "ASR_P3004_M6 $run_id FINAL_STOP halted=1 local_reset=1 callbacks_drained=1 buffers_freed=1 pass=1"
    echo "ASR_P3004_M6 $run_id PASS"
} > "$tmp/expected"
cmp -s "$tmp/expected" "$tmp/markers" || fail 'missing, duplicated, unexpected or out-of-order result records'
# Independently check current-run raw values. All counters are local to this run;
# an unexpected duplicate of a per-work record is a failure.
awk '
function bad(s) { print "FAIL: trace " s; errors++ }
function hx(s,  i,n,c,v) {
 if (s !~ /^[0-9a-fA-F]+$/) return -1
 n=0; s=tolower(s)
 for(i=1;i<=length(s);i++){ c=substr(s,i,1); v=index("0123456789abcdef",c)-1; n=n*16+v }
 return n
}
function bit(v,b) { return int(v/b)%2 }
function getfields(  i,a,b) { for(b in f) delete f[b]; for(i=4;i<=NF;i++){ split($i,a,"="); f[a[1]]=a[2] } }
function single(kind,tag) { if (++seen[kind,tag]!=1) bad("duplicate " kind " tag=" tag) }
$1 != "ASR_P3004_M6_TRACE" { bad("foreign trace"); next }
{
 k=$3; getfields(); tag=f["tag"]+0
 if(k=="CASE" || k=="CONFIG" || k=="ARM" || k=="START" || k=="TX_BEGIN" || k=="TX_ISSUE" || k=="DEADLINE") {
   if(tag<1 || tag>4 || f["epoch"] != (tag==4 ? "2" : "1")) { bad("invalid epoch/tag " k); next }
   single(k,tag)
 }
 if(k=="CASE") {
   if(f["in"] != (tag==1 ? 16 : 21) || f["out"] != (tag==1 ? 8 : 13) || f["budget_ms"] != (tag==3 ? 50 : 2000)) bad("case sizes/budget")
   begin_ns[tag]=f["begin_ns"]+0
 }
 if(k=="CONFIG") {
   if(f["in"] != (tag==1?16:21) || f["out"] != (tag==1?8:13) || f["irq_enable"]!="7" || f["block"]!="f6000001" || f["shape"]!="f6000011" || f["work"]!=(tag==1?"f6000101":"f6000102")) bad("config")
   config_ns[tag]=f["ns"]+0
 }
 if(k=="ARM") {
   cr=hx(f["cr"]); sr=hx(f["sr"])
   if(!bit(cr,1) || bit(cr,4) || !bit(cr,4096) || !bit(cr,16384) || bit(sr,1) || bit(sr,2) || bit(sr,8) || int(sr/16)%128!=0 || f["addr"]!=f["expected_addr"] || f["btt"]!=f["expected_btt"] || f["btt"]!=(tag==1?40:48)) bad("RX armed registers")
   arm_ns[tag]=f["ns"]+0
 }
 if(k=="START") {
   if(hx(f["active"])!=tag || hx(f["status"])!=1) bad("START witness")
   start_ns[tag]=f["ns"]+0
 }
 if(k=="TX_BEGIN") tx_ns[tag]=f["ns"]+0
 if(k=="TX_ISSUE") { issue_ns[tag]=f["ns"]+0; cookie[tag]=f["cookie"]+0; if(cookie[tag]<=0)bad("TX cookie") }
 if(k=="DEADLINE") { if(tag!=3 || f["tx_issued"]!="0")bad("timeout issue"); deadline_ns=f["ns"]+0 }
 if(k=="EVENT") {
   if(tag!=1 && tag!=2 && tag!=4) {bad("unexpected event tag");next}
   if(f["epoch"]!=(tag==4?"2":"1") || f["seq"]!~/^[0-9]+$/ || f["ns"]!~/^[0-9]+$/ || f["ns"]+0<=0)bad("event identity")
   kind=f["kind"]; if(kind!="TX" && kind!="RX" && kind!="PL")bad("event kind")
   single("EVENT_" kind,tag); if(++sequences[f["seq"]]!=1)bad("duplicate sequence")
   if(kind=="TX" || kind=="RX") {
     if(f["valid"]!="1" || f["result"]!="0" || f["duplicate"]!="0" || f["cookie"]+0<=0)bad("DMA callback")
     if(kind=="TX") event_cookie[tag]=f["cookie"]+0
   } else if(f["irq"]!="00000001" || f["status"]!="00000002" || f["error"]!="00000000" || f["in"]!=(tag==1?16:21) || f["out"]!=(tag==1?8:13)) bad("PL IRQ snapshot")
 }
 if(k=="COMPLETE") {
   ncomplete++; tag=(ncomplete==1?1:ncomplete==2?2:4); if(f["tag"]!=tag || f["epoch"]!=(tag==4?"2":"1"))bad("completion identity")
   tx=hx(f["tx_sr"]);rx=hx(f["rx_sr"])
   if(!bit(tx,2)||bit(tx,1)||bit(tx,8)||int(tx/16)%128!=0 || !bit(rx,2)||bit(rx,1)||bit(rx,8)||int(rx/16)%128!=0 || f["actual"]!=(tag==1?8:13) || f["irq"]!="00000001" || hx(f["irq_tag"])!=tag || f["status"]!="00000002" || f["in"]!=(tag==1?16:21) || f["out"]!=(tag==1?8:13))bad("completion registers")
 }
 if(k=="IDENTITY") { identities++; if(f["fixture"]!="f6000400" || f["ip"]!="4d365359" || f["abi"]!="80000001" || f["build"]!="f6000001" || f["config"]!="f6000301" || f["reset_state"]!="1")bad("fixture identity") }
 if(k=="RESET_STATE") {
   reset_states++; if(f["ip"]!="4d365359" || f["abi"]!="80000001" || f["build"]!="f6000001" || f["config"]!="f6000301")bad("reset IDs")
   split("status irq enable block shape work host expect_in expect_out active in out error hi_before lo hi_after",fields," ")
   for(z=1;z<=16;z++)if(f[fields[z]]!="00000000")bad("reset " fields[z])
 }
 if(k=="READY") {
   readies++; tc=hx(f["tx_cr"]);rc=hx(f["rx_cr"]);ts=hx(f["tx_sr"]);rs=hx(f["rx_sr"])
   if(bit(tc,1)||bit(tc,4)||bit(rc,1)||bit(rc,4)||!bit(tc,4096)||!bit(tc,16384)||!bit(rc,4096)||!bit(rc,16384)||!bit(ts,1)||!bit(rs,1)||bit(ts,8)||bit(rs,8)||int(ts/16)%128!=0||int(rs/16)%128!=0)bad("ready readback")
 }
 if(k=="RESET") { resets++; if(f["before"]!="f6000400" || f["asserted"]!="f6000401" || f["released"]!="f6000400")bad("GPIO reset feedback") }
 if(k=="STOP") {
   stops++; tc=hx(f["tx_cr"]);rc=hx(f["rx_cr"]);ts=hx(f["tx_sr"]);rs=hx(f["rx_sr"])
   if(bit(tc,1)||bit(tc,4)||bit(rc,1)||bit(rc,4)||!bit(ts,1)||!bit(rs,1)||f["terminate_tx"]!="0"||f["terminate_rx"]!="0")bad("stop readback")
 }
 if(k=="ABORT") { aborts++; if(tag!=3 || f["status"]!="00000008" || f["rx_callback"]!="0")bad("timeout abort") }
}
END {
 for(t=1;t<=4;t++) {
   if(seen["CASE",t]!=1 || seen["CONFIG",t]!=1 || seen["ARM",t]!=1 || seen["START",t]!=1)bad("missing case stages tag=" t)
   if(!(begin_ns[t]<=config_ns[t] && config_ns[t]<=arm_ns[t] && arm_ns[t]<=start_ns[t]))bad("case stage order")
   if(t!=3) {
     if(seen["TX_BEGIN",t]!=1 || seen["TX_ISSUE",t]!=1 || seen["EVENT_TX",t]!=1 || seen["EVENT_RX",t]!=1 || seen["EVENT_PL",t]!=1 || cookie[t]!=event_cookie[t] || !(start_ns[t]<=tx_ns[t] && tx_ns[t]<=issue_ns[t]))bad("missing work events or issue order tag=" t)
   }
 }
 for(i=1;i<=9;i++)if(sequences[i]!=1)bad("missing event sequence " i)
 if(seen["DEADLINE",3]!=1 || seen["TX_BEGIN",3] || seen["TX_ISSUE",3] || deadline_ns<start_ns[3] || ncomplete!=3 || resets!=2 || stops!=2 || readies!=2 || identities!=1 || reset_states!=3 || aborts!=1)bad("missing terminal evidence")
 if(errors)exit 1
 print "PASS: raw joint trace checks"
}' "$tmp/trace" || fail 'raw trace incomplete, inconsistent or invalid'
unload_allowed=1
echo 'PASS: joint M6/DMA probe evidence validated'


