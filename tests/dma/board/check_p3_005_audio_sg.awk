# P3-005 board trace oracle. Input is sanitized `ASR_P3005_SG run EVENT ...`.
# No data derive from RTL or kernel PASS; P=64, seed=epoch and explicit schedule.
function fail(s) { print "FAIL AUDIO_SG: " s; errors++ }
function parse( i,a,k) { for(k in f)delete f[k]; for(i=4;i<=NF;i++){split($i,a,"="); if(a[1] in f)fail("duplicate field " a[1]); f[a[1]]=a[2]} }
function need(k) { if(!(k in f) || f[k]=="") {fail("missing field " k " event=" event);return 0}return 1 }
function dec(k) { if(!need(k)||f[k]!~/^[0-9]+$/){fail("decimal " k);return -1} return f[k]+0 }
function str(k,v) {if(!need(k)||f[k]!=v)fail("unexpected " k "=" f[k])}
function hx(k, i,n,c,v,s) {
 if(!need(k)||f[k]!~/^0x[0-9a-fA-F]+$/){fail("hex " k);return -1}
 s=tolower(substr(f[k],3));n=0;for(i=1;i<=length(s);i++){c=substr(s,i,1);v=index("0123456789abcdef",c)-1;n=n*16+v}return n
}
function bit(n,b){return int(n/b)%2}
function unique(event,key) { if(++seen[event,key]!=1)fail("duplicate " event " " key) }
function expected_slot(ep,seq){if(ep==1){if(seq==0)return 0;if(seq==1||seq==2)return 1;if(seq==3)return 2}else if(ep==2){if(seq==0)return 1;if(seq==1)return 2}return -1}
function expected_batch(ep,seq){if(ep==1){if(seq<2)return 1;if(seq<4)return 2}else if(ep==2 && seq<2)return 3;return -1}
function valid_key( ep,seq,slot,batch){ep=dec("epoch");seq=dec("sequence");slot=dec("slot");batch=dec("batch"); if(expected_slot(ep,seq)<0||slot!=expected_slot(ep,seq)||batch!=expected_batch(ep,seq)){fail("period identity");return "bad"}return ep ":" seq}
function check_hex_data(s,ep,seq, i,b,want) {
 if(length(s)!=512 || s!~/^[0-9a-f]+$/){fail("payload hex shape");return}
 for(i=0;i<256;i++){
  if(i%4==0)want=int(i/4)
  else if(i%4==1)want=seq
  else if(i%4==2)want=ep+((int(i/4)%2)?128:0)
  else want=(int(i/4)%2)?255:0
  b=substr(s,2*i+1,2);if(b!=sprintf("%02x",want)){fail("payload byte epoch=" ep " seq=" seq " offset=" i);return}
 }
}
function check_fill(s,bytes,value, i){if(length(s)!=2*bytes||s!~/^[0-9a-f]+$/){fail("fill hex shape");return}for(i=0;i<bytes;i++)if(substr(s,2*i+1,2)!=sprintf("%02x",value)){fail("fill byte offset=" i);return}}
BEGIN { previous_release=0 }
{
 if($1!="ASR_P3005_SG" || $2!=run){fail("foreign prefix");next}
 event=$3;parse();t=dec("t_ns");if(t<=0)fail("invalid t_ns")
 if(event!="CONFIG"&&event!="RESET"&&event!="QUEUE"&&event!="ARM"&&event!="GO"&&event!="GO_ISSUE"&&event!="CALLBACK"&&event!="ACQUIRE"&&event!="BACKPRESSURE"&&event!="BARRIER"&&event!="HOLD"&&event!="QUEUE_REJECT"&&event!="RELEASE"&&event!="STOP_RAW"&&event!="STOP"&&event!="CLEANUP"&&event!="RESULT"&&event!="DATA"&&event!="GUARD"&&event!="HELD_DATA"&&event!="UNUSED"&&event!="DRAIN"&&event!="REACQUIRE"&&event!="DONE"&&event!="SOURCE_STOP")fail("unknown event " event)
 if(event=="CONFIG"){
  unique(event,"only");str("profile_sha256",profile_hash);str("provider_sha256","62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b");str("kernel","6.12.40-xilinx-g31626ef92ff1");str("provider","xilinx-vdma");str("provider_of","/dma@40410000");str("firmware_name","navigator_audio_sg_probe.bin")
  if(hx("build_id")!=4110419201 || hx("dma_base")!=1078001664 || hx("gpio_base")!=1136787456 || dec("linux_irq")<=0 || dec("dt_spi")!=32 || dec("p")!=64 || dec("n")!=4 || dec("valid_bits")!=24 || dec("metadata_hz")!=48000 || dec("allocation_bytes")!=1280)fail("CONFIG mismatch")
  config_t=t
 }
 if(event=="QUEUE"){
  key=valid_key();unique(event,key);ep=f["epoch"]+0;seq=f["sequence"]+0;slot=f["slot"]+0
  if(dec("allocation_generation")<=0 || dec("cookie")<=0 || dec("bytes")!=256)fail("QUEUE identity")
  bd=hx("bd_dma");payload=hx("payload_dma")
  if(bd<=0 || bd>=4294967296 || bd%64 || payload<32 || payload%8 || payload+288>1073741824)fail("QUEUE address")
  if((slot in payload_addr) && payload_addr[slot]!=payload)fail("slot DMA address changed")
  if((slot in generation) && generation[slot]!=f["allocation_generation"])fail("slot generation changed")
  payload_addr[slot]=payload;generation[slot]=f["allocation_generation"];q_bd[key]=bd;q_cookie[key]=f["cookie"];q_t[key]=t
  if(ep==2 && !stop[1])fail("epoch2 queue before epoch1 stop")
 }
 if(event=="ARM"){
  ep=dec("epoch");batch=dec("batch");unique(event,batch)
  if(!((ep==1&&(batch==1||batch==2))||(ep==2&&batch==3)) || dec("count")!=2)fail("ARM identity")
  k1=(batch==1?"1:0":batch==2?"1:2":"2:0");k2=(batch==1?"1:1":batch==2?"1:3":"2:1")
  cr=hx("cr");sr=hx("sr");cur=hx("curdesc");tail=hx("taildesc");head=hx("head_bd");last=hx("tail_bd");status=hx("source_status");initial=dec("initial_source")
  if(!(k1 in q_bd)||!(k2 in q_bd)||head!=q_bd[k1]||last!=q_bd[k2]||head==last||q_t[k1]>t||q_t[k2]>t||tail!=last||cur<0||!bit(cr,1)||bit(cr,4)||!bit(cr,4096)||!bit(cr,16384)||int(cr/65536)%256!=2||!bit(sr,8)||bit(sr,1)||int(sr/16)%128!=0)fail("ARM DMA proof")
  if(initial!=(batch==2?0:1) || (initial && (bit(sr,2)||bit(status,2)||bit(status,4)||bit(status,8)||bit(status,32)||!bit(status,16))))fail("ARM source/initial state")
  arm_t[batch]=t
 }
 if(event=="GO_ISSUE"){
  ep=dec("epoch"); control=hx("control"); unique(event,ep)
  if((ep!=1&&ep!=2)||control!=(ep==1?16420:32788)||!arm_t[ep==1?1:3]||t<arm_t[ep==1?1:3])fail("GO_ISSUE state/order")
  go_issue_t[ep]=t
 }
 if(event=="GO"){
  ep=dec("epoch");unique(event,ep);control=hx("control");before=hx("before");accepted=hx("accepted")
  if((ep!=1&&ep!=2)||control!=(ep==1?16420:32788)||int(before/1048576)!=3925||bit(before,128)||int(accepted/1048576)!=3925||!bit(accepted,128)||bit(accepted,8)||!arm_t[ep==1?1:3]||!go_issue_t[ep]||t<go_issue_t[ep])fail("GO state/order")
  go_t[ep]=t
 }
 if(event=="CALLBACK"){
  key=valid_key();unique(event,key);cr=hx("cr");sr=hx("sr")
  if(!(key in q_cookie)||f["cookie"]!=q_cookie[key]||dec("valid")!=1||dec("result")!=0||dec("residue")!=0||dec("actual")!=256||dec("tx_status")!=0||dec("core_rc")!=0||bit(cr,4)||!bit(sr,8)||bit(sr,1)||int(sr/16)%128!=0)fail("CALLBACK proof")
  capture=dec("capture_ns");if(capture<=0||capture>t)fail("callback capture time");cb_t[key]=capture
 }
 if(event=="ACQUIRE"){
  ep=dec("epoch");seq=dec("sequence");slot=dec("slot");key=ep ":" seq;unique(event,key)
  serial=dec("lease_serial");if(expected_slot(ep,seq)!=slot || dec("batch")!=expected_batch(ep,seq) || serial<=0 || serial in serial_seen || dec("first_sample_index")!=seq*64 || dec("sample_count")!=64 || dec("bytes")!=256 || dec("valid_bits")!=24 || dec("metadata_hz")!=48000 || dec("payload_match")!=1 || dec("guard_match")!=1 || !(key in cb_t))fail("ACQUIRE metadata")
  serial_seen[serial]=1;lease[key]=serial;acquire_t[key]=t
 }
 if(event=="DATA"){
  key=valid_key();unique(event,key);if(dec("offset")!=0||dec("bytes")!=256||dec("lease_serial")!=lease[key]||!(key in acquire_t)||t<acquire_t[key])fail("DATA ownership")
  check_hex_data(f["hex"],f["epoch"]+0,f["sequence"]+0);data_t[key]=t
 }
 if(event=="GUARD"){
  key=valid_key();side=f["side"];unique(event,key ":" side)
  if((side!="pre"&&side!="post") || dec("offset")!=(side=="pre"?0:288) || dec("bytes")!=32 || dec("lease_serial")!=lease[key] || !(key in acquire_t)||t<acquire_t[key])fail("GUARD identity")
  check_fill(f["hex"],32,160+f["slot"]);guard_t[key,side]=t
 }
 if(event=="DONE"){
  ep=dec("epoch");unique(event,ep);status=hx("status")
  if((ep!=1&&ep!=2)||status-bit(status,64)*64!=(ep==1?4116250772:4115955860))fail("source DONE status")
  done_t[ep]=t
 }
 if(event=="BACKPRESSURE"){
  ep=dec("epoch");status=hx("status");beats=dec("beats");packets=dec("packets");callbacks=dec("callbacks")
  if(ep!=1 || int(status/1048576)!=3925 || !bit(status,2)||bit(status,4)||bit(status,8)||!bit(status,32)||bit(status,64)||beats<128||beats>255||packets<2||packets>=4||int(status/256)%512!=beats||int(status/131072)%8!=packets||callbacks!=2||dec("held_slot")!=0||dec("held_match")!=1||dec("unused_slot")!=3||dec("unused_match")!=1)fail("BACKPRESSURE state")
  bk=beats ":" packets;if(bk in bp_time){if(t-bp_time[bk]>=1000000)bp_stable=1}else bp_time[bk]=t
  if(!bp_first || t<bp_first)bp_first=t; if(t>bp_last)bp_last=t
  bp_count++
 }
 if(event=="BARRIER"){
  ep=dec("epoch");batch=dec("batch");unique(event,batch);cr=hx("cr");sr=hx("sr");cur=hx("curdesc");tail=hx("taildesc")
  k2=(batch==1?"1:1":batch==2?"1:3":"2:1")
  if(!((ep==1&&(batch==1||batch==2))||(ep==2&&batch==3))||dec("callbacks")!=2||bit(cr,4)||!bit(sr,8)||!bit(sr,2)||bit(sr,1)||int(sr/16)%128!=0||int(sr/4096)%8!=0||cur<0||tail!=q_bd[k2]||dec("irq_synced")!=1||dec("callbacks_synced")!=1||dec("context_active")!=0||dec("descriptor_refs")!=0||dec("lease_refs")!=1)fail("BARRIER proof")
  barrier_t[batch]=t
 }
 if(event=="HOLD"){
  point=f["point"];unique(event,point)
  if(point!="after_e1_b"&&point!="after_e1_reset"&&point!="after_e2_data")fail("HOLD point")
  if(dec("held_epoch")!=1||dec("held_sequence")!=0||dec("slot")!=0||dec("lease_serial")!=lease["1:0"]||dec("held_match")!=1||dec("guard_match")!=1||dec("unused_match")!=1)fail("HOLD proof")
  hold_t[point]=t
 }
 if(event=="HELD_DATA"){
  point=f["point"];unique(event,point)
  if(point!="after_e1_b"&&point!="after_e1_reset"&&point!="after_e2_data")fail("HELD_DATA point")
  if(dec("epoch")!=1||dec("sequence")!=0||dec("slot")!=0||dec("lease_serial")!=lease["1:0"]||dec("offset")!=0||dec("bytes")!=256)fail("HELD_DATA identity")
  check_hex_data(f["hex"],1,0);held_data_t[point]=t
 }
 if(event=="UNUSED"){
  point=f["point"];unique(event,point)
  if((point!="initial"&&point!="final")||dec("slot")!=3||dec("offset")!=0||dec("bytes")!=320)fail("UNUSED identity")
  check_fill(f["hex"],320,163);unused_t[point]=t
 }
 if(event=="QUEUE_REJECT"){
  unique(event,"only");if(dec("epoch")!=1||dec("slot")!=0||dec("rc")!=5)fail("held lease queue reject")
  reject_t=t
 }
 if(event=="RELEASE"){
  ep=dec("epoch");seq=dec("sequence");slot=dec("slot");key=ep ":" seq;unique(event,key)
  if(expected_slot(ep,seq)!=slot||dec("lease_serial")!=lease[key]||dec("core_rc")!=0||!(key in data_t)||!(key SUBSEP "pre" in guard_t)||!(key SUBSEP "post" in guard_t)||t<data_t[key]||t<guard_t[key,"pre"]||t<guard_t[key,"post"])fail("RELEASE before verified lease data")
  release_t[key]=t
 }
 if(event=="SOURCE_STOP"){
  ep=dec("epoch");unique(event,ep);status=hx("status")
  if((ep!=1&&ep!=2)||int(status/1048576)!=3925||bit(status,2)||bit(status,8)||!bit(status,16))fail("SOURCE_STOP status")
  source_stop_t[ep]=t
 }
 if(event=="STOP_RAW"){
  ep=dec("epoch");unique(event,ep);cr=hx("cr");sr=hx("sr")
  if((ep!=1&&ep!=2)||dec("terminate_rc")!=0||bit(cr,1)||bit(cr,4)||!bit(sr,1)||!bit(sr,8)||int(sr/16)%128!=0||!source_stop_t[ep]||t<source_stop_t[ep])fail("STOP_RAW DMA proof")
  stop_raw_t[ep]=t
 }
 if(event=="RESET"){
  ep=dec("epoch");unique(event,ep);before=hx("before");asserted=hx("asserted");released=hx("released")
  if(ep<0||ep>2||dec("dma_stopped")!=1||int(before/1048576)!=3925||asserted-bit(asserted,64)*64!=4115660817||released-bit(released,64)*64!=4115660816)fail("RESET feedback")
  if(ep==0 && dec("initial")!=1)fail("initial RESET proof")
  if(ep>0 && (!stop_raw_t[ep]||t<stop_raw_t[ep]))fail("RESET before DMA stop")
  reset_t[ep]=t
 }
 if(event=="STOP"){
  ep=dec("epoch");unique(event,ep);cr=hx("cr");sr=hx("sr");source=hx("source_status")
  if((ep!=1&&ep!=2)||dec("terminate_rc")!=0||bit(cr,1)||bit(cr,4)||!bit(sr,1)||!bit(sr,8)||int(sr/16)%128!=0||int(sr/4096)%8!=0||dec("irq_synced")!=1||dec("callbacks_synced")!=1||dec("context_active")!=0||dec("proofs")!=31||dec("core_phase")!=(ep==1?0:5)||dec("lease_refs")!=(ep==1?1:0)||dec("release_allowed")!=(ep==1?0:1)||source-bit(source,64)*64!=4115660816||!reset_t[ep]||t<reset_t[ep])fail("STOP final proof")
  stop[ep]=1;stop_t[ep]=t
 }
 if(event=="REACQUIRE"){
  unique(event,"only");cr=hx("cr");sr=hx("sr")
  if(dec("same_device")!=1||bit(cr,1)||bit(cr,4)||!bit(cr,4096)||!bit(cr,16384)||!bit(sr,8)||!bit(sr,1)||int(sr/16)%128!=0||!stop_t[1]||t<stop_t[1])fail("REACQUIRE proof")
  reacquire_t=t
 }
 if(event=="CLEANUP"){
  unique(event,"only");if(dec("safe")!=1||dec("core_closed")!=1||dec("release_allowed")!=1||dec("buffers")!=0||dec("coherent_bytes")!=0||dec("descriptor_refs")!=0||dec("lease_refs")!=0||dec("context_refs")!=0||dec("executor_refs")!=0||dec("channel_refs")!=0||!stop_t[2]||t<stop_t[2])fail("CLEANUP ledger")
  cleanup_t=t
 }
 if(event=="RESULT"){
  unique(event,"only");str("result","PASS");need("stage");if(dec("error")!=0||dec("safe")!=1||dec("periods")!=6||dec("bytes")!=1536||dec("deployable")!=0||!cleanup_t||t<cleanup_t)fail("RESULT")
  result_t=t
 }
}
END {
 if(seen["CONFIG","only"]!=1||seen["RESULT","only"]!=1||seen["CLEANUP","only"]!=1||seen["RESET",0]!=1||seen["RESET",1]!=1||seen["RESET",2]!=1||seen["SOURCE_STOP",1]!=1||seen["SOURCE_STOP",2]!=1||seen["STOP_RAW",1]!=1||seen["STOP_RAW",2]!=1||seen["STOP",1]!=1||seen["STOP",2]!=1||seen["GO",1]!=1||seen["GO",2]!=1||seen["GO_ISSUE",1]!=1||seen["GO_ISSUE",2]!=1||seen["DONE",1]!=1||seen["DONE",2]!=1||bp_count<2||!bp_stable||seen["QUEUE_REJECT","only"]!=1||seen["REACQUIRE","only"]!=1)fail("missing lifecycle evidence")
 for(b=1;b<=3;b++)if(seen["ARM",b]!=1||seen["BARRIER",b]!=1)fail("missing batch " b)
 for(ep=1;ep<=2;ep++)for(seq=0;seq<(ep==1?4:2);seq++){
  key=ep ":" seq
  if(seen["QUEUE",key]!=1||seen["CALLBACK",key]!=1||seen["ACQUIRE",key]!=1||seen["DATA",key]!=1||seen["GUARD",key ":pre"]!=1||seen["GUARD",key ":post"]!=1||seen["RELEASE",key]!=1)fail("missing period " key)
 }
 split("after_e1_b after_e1_reset after_e2_data",points," ")
 for(i=1;i<=3;i++)if(seen["HOLD",points[i]]!=1||seen["HELD_DATA",points[i]]!=1)fail("missing held evidence " points[i])
 if(seen["UNUSED","initial"]!=1||seen["UNUSED","final"]!=1)fail("missing untouched slot evidence")
 if(!(config_t<=reset_t[0] && reset_t[0]<=q_t["1:0"] && arm_t[1]<=go_t[1] && go_t[1]<=bp_first && bp_first<=bp_last && bp_last<=barrier_t[1] && barrier_t[1]<=reject_t && reject_t<=q_t["1:2"] && barrier_t[1]<=arm_t[2] && arm_t[2]<=done_t[1] && done_t[1]<=barrier_t[2] && barrier_t[2]<=hold_t["after_e1_b"] && hold_t["after_e1_b"]<=stop_raw_t[1] && stop_t[1]<=hold_t["after_e1_reset"] && hold_t["after_e1_reset"]<=reacquire_t && reacquire_t<=q_t["2:0"] && arm_t[3]<=go_t[2] && go_t[2]<=done_t[2] && done_t[2]<=barrier_t[3] && barrier_t[3]<=hold_t["after_e2_data"] && hold_t["after_e2_data"]<=release_t["1:0"] && release_t["1:0"]<=stop_raw_t[2] && stop_t[2]<=cleanup_t && cleanup_t<=result_t))fail("stage chronology")
 if(!(acquire_t["1:0"]<=acquire_t["1:1"] && acquire_t["1:1"]<=acquire_t["1:2"] && acquire_t["1:2"]<=acquire_t["1:3"] && acquire_t["2:0"]<=acquire_t["2:1"]))fail("acquire ordering")
 for(ep=1;ep<=2;ep++)for(seq=0;seq<(ep==1?4:2);seq++){key=ep ":" seq;if(cb_t[key]<q_t[key] || acquire_t[key]<cb_t[key] || (expected_batch(ep,seq)!=2 && cb_t[key]<go_issue_t[ep]) || (expected_batch(ep,seq)==2 && (cb_t[key]<barrier_t[1] || cb_t[key]<q_t["1:2"] || cb_t[key]<q_t["1:3"])))fail("callback/acquire order " key)}
 if(!(unused_t["initial"]<=q_t["1:0"] && hold_t["after_e1_b"]<=held_data_t["after_e1_b"] && held_data_t["after_e1_b"]<=stop_raw_t[1] && hold_t["after_e1_reset"]<=held_data_t["after_e1_reset"] && held_data_t["after_e1_reset"]<=q_t["2:0"] && hold_t["after_e2_data"]<=held_data_t["after_e2_data"] && held_data_t["after_e2_data"]<=release_t["1:0"] && hold_t["after_e2_data"]<=unused_t["final"] && unused_t["final"]<=cleanup_t))fail("raw snapshot chronology")
 if(errors)exit 1
 print "PASS: audio SG raw trace oracle"
}
