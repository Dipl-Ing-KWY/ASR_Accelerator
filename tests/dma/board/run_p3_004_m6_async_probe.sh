#!/bin/sh
# Test-only P3-004 asynchronous M6 + Simple DMA target fixture. Never run automatically.
set -u
exec 2>&1
fail() { echo "FAIL: $*"; exit 1; }
[ "$#" -eq 6 ] || { echo "usage: $0 <module.ko> <smoke> <firmware.bin> <firmware_sha256> <run_id> --run-async"; exit 2; }
module=$1; smoke=$2; firmware=$3; expected_hash=$4; run_id=$5
[ "$6" = --run-async ] || fail 'explicit --run-async opt-in required'
case "$run_id" in *[!A-Za-z0-9_]*|'') fail 'invalid run ID' ;; esac
[ "${#run_id}" -ge 8 ] && [ "${#run_id}" -le 32 ] || fail 'run ID must be 8 to 32 characters'
case "$expected_hash" in *[!0123456789abcdef]*|'') fail 'firmware hash must be lowercase SHA-256' ;; esac
[ "${#expected_hash}" -eq 64 ] || fail 'firmware hash must have 64 hex characters'
[ "$expected_hash" = 7c723f297795abe41db75a01a55db9a3420a387a510cecced33862a90d1b149f ] || fail 'firmware does not match required hw4 baseline'
[ "$(id -u)" = 0 ] || fail 'run as root'
[ -f "$module" ] && [ -x "$smoke" ] && [ -f "$firmware" ] || fail 'module, executable smoke or firmware missing'
for cmd in modinfo insmod rmmod uname od awk sha256sum readlink cat dmesg grep sed cmp mktemp rm rmdir sleep tail; do
    command -v "$cmd" >/dev/null 2>&1 || fail "missing command: $cmd"
done
[ "$(uname -m)" = armv7l ] || fail 'expected ARM32 target'
[ "$(uname -r)" = 6.12.40-xilinx-g31626ef92ff1 ] || fail 'unexpected kernel release'
vermagic=$(modinfo -F vermagic "$module") || fail 'cannot read module vermagic'
# Normalize only surrounding whitespace, compare every kernel ABI token.
vermagic=$(echo "$vermagic" | awk '{$1=$1; print}')
[ "$vermagic" = '6.12.40-xilinx-g31626ef92ff1 SMP preempt mod_unload modversions ARMv7 p2v8' ] || fail "unexpected module vermagic: $vermagic"
[ "$(modinfo -F name "$module")" = asr_m6_async_probe ] || fail 'unexpected module name'
[ ! -d /sys/module/asr_staging ] && [ ! -e /dev/asr-staging ] || fail 'staging is active'
[ ! -d /sys/module/asr_dma_loopback ] && [ ! -d /sys/module/asr_m6_joint_probe ] && [ ! -d /sys/module/asr_m6_async_probe ] || fail 'test module already loaded'
[ -r /sys/class/fpga_manager/fpga0/state ] && [ "$(cat /sys/class/fpga_manager/fpga0/state)" = operating ] || fail 'FPGA manager not operating'
actual_hash=$(sha256sum "$firmware") || fail 'firmware hash failed'
set -- $actual_hash
[ "${1:-}" = "$expected_hash" ] || fail 'firmware hash mismatch'
echo 'P3-004 synthetic asynchronous M6 + DMA probe; not production compute'
uname -a
printf 'module vermagic: %s\n' "$vermagic"
sha256sum "$module" "$smoke" || fail 'module or smoke hash failed'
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

# Preserve resources after any failed or incomplete run.
tmp=$(mktemp -d) || fail 'cannot create temporary directory'
loaded=0; unload_allowed=0; smoke_pid=; watchdog_pid=; collector_pid=
cleanup() {
    status=$?
    trap - 0 HUP INT TERM
    if [ -n "$smoke_pid" ]; then kill -TERM "$smoke_pid" 2>/dev/null || :; fi
    if [ -n "$watchdog_pid" ]; then kill -TERM "$watchdog_pid" 2>/dev/null || :; fi
    if [ -n "$collector_pid" ]; then kill -TERM "$collector_pid" 2>/dev/null || :; wait "$collector_pid" 2>/dev/null || :; fi
    if [ "$loaded" -eq 1 ]; then
        if [ "$unload_allowed" -eq 1 ]; then
            if rmmod asr_m6_async_probe && [ ! -d /sys/module/asr_m6_async_probe ] && [ ! -e /dev/asr-m6-async-test ]; then echo 'PASS: async test module unloaded'; else echo 'FAIL: async module unload or removal check failed'; status=1; fi
        else
            echo 'FAIL: async module retained: inspect job, DMA and references before any further action'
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
if grep -F "ASR_P3004_M6_ASYNC_TRACE $run_id " "$tmp/before" >/dev/null; then fail 'run ID already exists in kernel log'; fi
[ -r /dev/kmsg ] && [ -w /dev/kmsg ] || fail '/dev/kmsg must be readable and writable for loss-detectable capture'
cat /dev/kmsg > "$tmp/kmsg" 2> "$tmp/kmsg_err" &
collector_pid=$!
# Let the reader start before insmod can emit this run's first record.
sleep 1
kill -0 "$collector_pid" 2>/dev/null || { cat "$tmp/kmsg_err"; fail 'kernel log collector exited before test'; }
if grep -F "ASR_P3004_M6_ASYNC_TRACE $run_id " "$tmp/kmsg" >/dev/null; then fail 'run ID already exists in captured kernel history'; fi
begin_sentinel="ASR_P3004_M6_ASYNC_BEGIN $run_id pid=$$"
printf '<6>%s\n' "$begin_sentinel" > /dev/kmsg || fail 'cannot write kernel log begin sentinel'
seen=0; tries=0
while [ "$tries" -lt 10 ]; do
    if grep -F "$begin_sentinel" "$tmp/kmsg" >/dev/null; then seen=1; break; fi
    kill -0 "$collector_pid" 2>/dev/null || { cat "$tmp/kmsg_err"; fail 'kernel log collector stopped before begin sentinel'; }
    sleep 1; tries=$((tries+1))
done
[ "$seen" -eq 1 ] || fail 'kernel log begin sentinel not observed'
if insmod "$module" enable=1 "run_id=$run_id"; then loaded=1
else
    [ ! -d /sys/module/asr_m6_async_probe ] || loaded=1
    dmesg -s 262144 | tail -n 40
    fail 'insmod failed'
fi
[ -e /dev/asr-m6-async-test ] || fail 'async device missing after module load'
# The smoke uses bounded monotonic waits. An external deadline only bounds the
# userspace process; it never authorizes a module unload or buffer recovery.
rc=0
"$smoke" "$run_id" > "$tmp/smoke" 2>&1 &
smoke_pid=$!
(
    sleep 120
    if [ ! -e "$tmp/done" ]; then
        : > "$tmp/timed_out"
        kill -TERM "$smoke_pid" 2>/dev/null || :
    fi
) &
watchdog_pid=$!
wait "$smoke_pid" || rc=$?
: > "$tmp/done"
smoke_pid=
kill -TERM "$watchdog_pid" 2>/dev/null || :
wait "$watchdog_pid" 2>/dev/null || :
watchdog_pid=
cat "$tmp/smoke"
if [ -e "$tmp/timed_out" ]; then rc=124; fi
# A sentinel establishes that the streaming reader consumed all earlier
# records. A short dmesg snapshot is diagnostic only and cannot replace it.
kill -0 "$collector_pid" 2>/dev/null || { cat "$tmp/kmsg_err"; fail 'kernel log collector exited during test'; }
sentinel="ASR_P3004_M6_ASYNC_END $run_id pid=$$"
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
grep -F "ASR_P3004_M6_ASYNC_TRACE $run_id " "$tmp/kmsg" | sed 's/^.*ASR_P3004_M6_ASYNC_TRACE /ASR_P3004_M6_ASYNC_TRACE /' > "$tmp/trace" || :
cat "$tmp/trace"
[ "$rc" -eq 0 ] || fail "smoke exit=$rc; leave resources under kernel ownership"
if grep -E 'FAIL|QUARANTINE|DT_FAIL|IRQ_BAD' "$tmp/trace" >/dev/null; then fail 'kernel reported failure or quarantine'; fi
grep -F "ASR_P3004_M6_ASYNC " "$tmp/smoke" > "$tmp/markers" || fail 'missing result markers'
awk -v run="$run_id" '
BEGIN { prefix="ASR_P3004_M6_ASYNC " run " " }
{
 if(index($0,prefix)!=1){bad=1;next}
 n++; line=substr($0,length(prefix)+1); split(line,a," ");
 if(n<=7){
  if(a[2] !~ /^token=[0-9]+$/){bad=1;next}
  split(a[2],b,"=");tok=b[2]+0;if(tok<=last){bad=1;next}last=tok;t="token=" b[2] " "
 }
 if(n==1) expected="NORMAL " t "works=2 result=1 guards=1 cleanup=1 pass=1"
 else if(n==2) expected="CLOSE_RX_ARMED " t "released=1 start=0 tx=0 result=3 reason=10 cleanup=1 pass=1"
 else if(n==3) expected="RETRY_AFTER_CLOSE " t "works=2 result=1 guards=1 cleanup=1 pass=1"
 else if(n==4) expected="CANCEL_AFTER_START " t "start=1 tx=0 result=3 reason=9 cleanup=1 pass=1"
 else if(n==5) expected="RETRY_AFTER_CANCEL " t "works=2 result=1 guards=1 cleanup=1 pass=1"
 else if(n==6) expected="LATE_DELIVERY " t "captured=7 pending_before=7 late=3 publications=1 cleanup=1 pass=1"
 else if(n==7) expected="SUPERVISOR_OFFLINE " t "offline_before_gate=1 retained_bytes=192 release_after=1 reusable=0 publications=1 cleanup=1 pass=1"
 else if(n==8) expected="FINAL_LEDGER coherent_live=0 coherent_bytes=0 callbacks=0 irq=0 executor=0 recovery=0 timer=0 envelopes=0 contexts=0 pins=0 pass=1"
 else if(n==9) expected="PASS"
 else {bad=1;next}
 if(line!=expected)bad=1
}
END { if(n!=9 || bad)exit 1; print "PASS: exact ordered async markers" }
' "$tmp/markers" || fail 'missing, duplicate, inconsistent or out-of-order async markers'
# Do not set unload_allowed until the raw-kernel evidence protocol is checked.
# Trace records without token (ARM/STOP/RESET) belong to the one outstanding
# JOB through CLEANUP. Interrupt and callback records can print before ISSUE
# returns; cookies are compared after collecting the whole snapshot.
awk '
function bad(s){print "FAIL raw: " s; errors++}
function fields( i,a,b){for(b in f)delete f[b];for(i=4;i<=NF;i++){split($i,a,"=");f[a[1]]=a[2]}}
function hx(s, i,n,v){if(s!~/^[0-9a-fA-F]+$/)return -1;n=0;s=tolower(s);for(i=1;i<=length(s);i++){v=index("0123456789abcdef",substr(s,i,1))-1;n=n*16+v}return n}
function bit(v,b){return int(v/b)%2}
function once(k,j,w){if(++seen[k,j,w]!=1)bad("duplicate " k " job=" j " work=" w)}
function valid_status(s,active){v=hx(s);return v>=0 && bit(v,1)==0 && bit(v,2)==active && bit(v,8)==0 && int(v/16)%128==0}
FNR==NR {if(FNR<=7){split($4,a,"=");tokens[FNR]=a[2]}next}
{
 k=$3; fields(); tok=f["token"]; line=FNR
 if(k=="JOB"){
   j++;if(j>7){bad("too many jobs");next}
   if(j>1 && seen["CLEANUP",j-1,0]!=1)bad("overlapping jobs")
   if(tok!=tokens[j] || f["scenario"]!=(j==1||j==3||j==5?1:j==2?2:j==4?3:j==6?4:5) || f["works"]!=(j==1||j==3||j==5?2:1) || f["epoch"]+0<=last_epoch)bad("job identity")
   epoch[j]=f["epoch"];last_epoch=epoch[j]+0;w=-1;once("JOB",j,0)
 }
 if(k=="WORK"){
   if(j<1 || tok!=tokens[j]){bad("orphan work");next}
   w=f["seq"]+0; once("WORK",j,w); tag[j,w]=f["tag"]+0
   if(w<0 || w>(j==1||j==3||j==5?1:0) || tag[j,w]<=last_tag || f["in"]!=(w==0&&(j==1||j==3||j==5)?16:21) || f["out"]!=(w==0&&(j==1||j==3||j==5)?8:13) || f["cap"]!=(w==0&&(j==1||j==3||j==5)?40:48))bad("work fields")
   last_tag=tag[j,w]; ins[j,w]=f["in"]; outs[j,w]=f["out"];cap[j,w]=f["cap"]
 }
 if(k=="ISSUE"){
   src=f["source"]+0;seq=f["seq"]+0
   if(tok!=tokens[j] || seq!=w || (src!=1&&src!=2) || f["cookie"]+0<=0 || f["ns"]+0<=0 || f["return_ns"]+0<f["ns"]+0)bad("issue fields")
   once("ISSUE" src,j,w);cookie[j,w,src]=f["cookie"]; issue_ns[j,w,src]=f["ns"]+0
   if(src==1 && seen["START",j,w]!=1)bad("TX before START witness")
   if(src==2 && seen["ARM",j,w])bad("RX issue after armed")
 }
 if(k=="ARM"){
   once("ARM",j,w);cr=hx(f["cr"]);sr=hx(f["sr"])
   if(seen["ISSUE2",j,w]!=1 || !bit(cr,1)||bit(cr,4)||!bit(cr,4096)||!bit(cr,16384)||bit(sr,1)||bit(sr,2)||bit(sr,8)||int(sr/16)%128!=0||f["addr"]!=f["expected_addr"]||f["btt"]!=f["expected_btt"]||f["btt"]!=cap[j,w])bad("RX armed readback")
 }
 if(k=="START"){
   once("START",j,w)
   if(tok!=tokens[j]||f["epoch"]!=epoch[j]||f["tag"]!=tag[j,w]||hx(f["active"])!=tag[j,w]||f["status"]!="00000001"||seen["ARM",j,w]!=1||f["ns"]+0<=0)bad("START witness"); start_ns[j,w]=f["ns"]+0
 }
 if(k=="CALLBACK"){
   src=f["source"]+0
   if(tok!=tokens[j] || f["epoch"]!=epoch[j] || f["seq"]!=w || (src!=1&&src!=2)) {bad("callback identity");next}
   # Recovery can produce aborted noise. It does not count as a success fact.
   if(f["ok"]=="1"){
    if(f["valid"]!="1"||f["result"]!="0"||f["cookie_status"]!="0"||!valid_status(f[src==1?"tx_sr":"rx_sr"],1) || hx(f["tx_cr"])<0 || hx(f["rx_cr"])<0 || hx(f["tx_sr"])<0 || hx(f["rx_sr"])<0||f["capture_ns"]+0<=0||f["count"]!=(src==1?0:outs[j,w]))bad("callback result")
    key=j SUBSEP w SUBSEP src
    if(cbseen[key] && cb_cookie[key]!=f["cookie"])bad("conflicting callback")
    if(!cbseen[key])cb_ns[j,w,src]=f["capture_ns"]+0; cbseen[key]=1;cb_cookie[key]=f["cookie"]
   } else if(!((j==2||j==4||j==7) && src==2 && f["valid"]=="1" && f["result"]=="3"))bad("unexpected failed callback")
 }
 if(k=="IRQ" && f["event"]=="00000001"){
   if(tok!=tokens[j]||f["epoch"]!=epoch[j]||f["seq"]!=w||f["tag"]!=tag[j,w]||f["status"]!="00000002"||f["error"]!="00000000"||f["in"]!=ins[j,w]||f["out"]!=outs[j,w]||f["capture_ns"]+0<=0)bad("IRQ snapshot")
   if(!irq[j,w])irq_ns[j,w]=f["capture_ns"]+0; irq[j,w]=1
 }
 if(k=="IRQ" && f["event"]!="00000001"){
   if(!((j==2||j==4||j==6||j==7) && tok==tokens[j] && f["event"]=="00000004" && f["status"]=="00000008" && f["error"]=="00000000"))bad("unexpected IRQ fault")
 }
 if(k=="OFFLINE"){
   once("OFFLINE",j,0);offline_line=line
   if(j!=7||tok!=tokens[j]||f["now"]+0<f["deadline"]+0||f["gate"]!="8"||f["buffers"]!="2"||f["bytes"]!="192"||f["pins"]!="1"||seen["STOP",j,0])bad("OFFLINE held proof")
 }
 if(k=="STOP"){
   once("STOP",j,0);tc=hx(f["tx_cr"]);rc=hx(f["rx_cr"]);ts=hx(f["tx_sr"]);rs=hx(f["rx_sr"])
   if(bit(tc,1)||bit(tc,4)||bit(rc,1)||bit(rc,4)||!bit(ts,1)||!bit(rs,1)||f["terminate_tx"]!="0"||f["terminate_rx"]!="0"||(j==7 && (!offline_line || line<=offline_line)))bad("stop proof")
 }
 if(k=="RESET_STATE"){
   # A probe-time reset state may occur before the first JOB.
   if(j>0){once("RESET_STATE",j,0)}
   if(f["ip"]!="4d365359"||f["abi"]!="80000001"||f["build"]!="f6000001"||f["config"]!="f6000301")bad("reset identity")
   split("status irq enable block shape work host expect_in expect_out active in out error hi_before lo hi_after",names," ")
   for(z=1;z<=16;z++)if(f[names[z]]!="00000000")bad("reset state " names[z])
 }
 if(k=="RESET"){
   once("RESET",j,0)
   if(seen["STOP",j,0]!=1 || f["before"]!="f6000400"||f["asserted"]!="f6000401"||f["released"]!="f6000400")bad("GPIO reset")
 }
 if(k=="REACQUIRE"){
   once("REACQUIRE",j,0);tc=hx(f["tx_cr"]);rc=hx(f["rx_cr"]);ts=hx(f["tx_sr"]);rs=hx(f["rx_sr"])
   if(j==7||tok!=tokens[j]||f["same_device"]!="1"||bit(tc,1)||bit(tc,4)||bit(rc,1)||bit(rc,4)||!bit(tc,4096)||!bit(tc,16384)||!bit(rc,4096)||!bit(rc,16384)||!bit(ts,1)||!bit(rs,1)||bit(ts,8)||bit(rs,8)||int(ts/16)%128!=0||int(rs/16)%128!=0)bad("reacquire proof")
 }
 if(k=="FREE"){
   once("FREE",j,0)
   if(tok!=tokens[j]||f["count"]!="2"||f["bytes"]!="192"||f["guards"]!="1"||seen["STOP",j,0]!=1||seen["RESET",j,0]!=1)bad("free before safe stop/reset")
 }
 if(k=="CLEANUP"){
   once("CLEANUP",j,0)
   if(tok!=tokens[j]||seen["FREE",j,0]!=1)bad("cleanup identity/free")
   split("callbacks irq executor recovery timer envelopes contexts pins",names," ")
   for(z=1;z<=8;z++)if(f[names[z]]!="0")bad("cleanup " names[z])
 }
 if(k=="RELEASE"){
   # The file may outlive its cached slot, so identify it by its own token.
   owner=0;for(i=1;i<=j;i++)if(tok==tokens[i])owner=i
   if(!owner){bad("unknown release token");next}
   once("RELEASE",owner,0)
   if(f["epoch"]!=epoch[owner]||f["ns"]+0<=0)bad("release identity")
 }
 if(k=="DELIVER"){
   src=f["source"]+0
   if(j!=6||tok!=tokens[j]||src<1||src>3||seen["FREE",j,0]!=1||seen["RELEASE",j,0]!=1||f["ns"]+0<=0)bad("late delivery ordering")
   if(f["capture_ns"]+0<=0 || f["ns"]+0<f["capture_ns"]+0)bad("late timestamps")
   if((src==1 || src==2) && f["capture_ns"]+0!=cb_ns[j,0,src])bad("late DMA capture identity")
   if(src==3 && f["capture_ns"]+0!=irq_ns[j,0])bad("late IRQ capture identity")
   once("DELIVER" src,j,0)
 }
}
END{
 if(j!=7)bad("job count")
 for(x=1;x<=7;x++){
   if((x!=7 && seen["REACQUIRE",x,0]!=1)||(x==7 && seen["REACQUIRE",x,0]))bad("reacquire count")
   if(seen["JOB",x,0]!=1||seen["STOP",x,0]!=1||seen["RESET",x,0]!=1||seen["RESET_STATE",x,0]!=1||seen["FREE",x,0]!=1||seen["CLEANUP",x,0]!=1||seen["RELEASE",x,0]!=1)bad("missing job lifecycle " x)
   max=(x==1||x==3||x==5?1:0)
   for(y=0;y<=max;y++){
     if(seen["WORK",x,y]!=1||seen["ARM",x,y]!=1||seen["ISSUE2",x,y]!=1)bad("missing RX setup")
     if(x!=2 && x!=7){if(seen["START",x,y]!=1 || issue_ns[x,y,2]>start_ns[x,y])bad("missing START or RX issue timing")}
     else if(seen["START",x,y])bad("unexpected START")
     if(x==1||x==3||x==5||x==6){
       if(seen["ISSUE1",x,y]!=1||!cbseen[x SUBSEP y SUBSEP 1]||!cbseen[x SUBSEP y SUBSEP 2]||!irq[x,y]||cookie[x,y,1]!=cb_cookie[x SUBSEP y SUBSEP 1]||cookie[x,y,2]!=cb_cookie[x SUBSEP y SUBSEP 2]||issue_ns[x,y,1]<start_ns[x,y]||cb_ns[x,y,1]<issue_ns[x,y,1]||cb_ns[x,y,2]<issue_ns[x,y,2]||irq_ns[x,y]<issue_ns[x,y,1])bad("missing or mistimed real completion facts")
     } else if(seen["ISSUE1",x,y] || cbseen[x SUBSEP y SUBSEP 1] || cbseen[x SUBSEP y SUBSEP 2] || irq[x,y])bad("unexpected TX or successful fact in no-TX case")
   }
 }
 if(seen["OFFLINE",7,0]!=1||seen["DELIVER1",6,0]!=1||seen["DELIVER2",6,0]!=1||seen["DELIVER3",6,0]!=1)bad("missing offline or late delivery")
 if(errors)exit 1
 print "PASS: raw async hardware and lifecycle evidence"
}' "$tmp/markers" "$tmp/trace" || fail 'raw trace missing, conflicting or invalid'
unload_allowed=1
echo 'PASS: async probe evidence validated'
