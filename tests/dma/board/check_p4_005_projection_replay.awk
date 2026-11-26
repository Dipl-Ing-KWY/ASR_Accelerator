# Independent P4-005 terminal and raw-trace oracle. Input is extracted from one dmesg snapshot.
function bad(s) { print "FAIL: " s > "/dev/stderr"; errors++ }
function fields( i,a) { delete f; for (i=4;i<=NF;i++) { split($i,a,"="); f[a[1]]=a[2] } }
function one(kind,tag) { if (++seen[kind,tag] != 1) bad("duplicate " kind " tag=" tag) }
function hx(s, i,n,c,v) {
    if (s !~ /^[0-9a-fA-F]+$/) return -1
    n=0; s=tolower(s)
    for(i=1;i<=length(s);i++) { c=substr(s,i,1); v=index("0123456789abcdef",c)-1; n=n*16+v }
    return n
}
function bit(v,b) { return int(v/b)%2 }
BEGIN {
    if (array_side == "") array_side=8
    if (array_side == 16) {
        out_len=77832; ffn3_len=20488; result_len=1024; btt_width=17
        fixture_id="f6001000"; build_id="f6000010"; config_id="f6000310"
        firmware="asr/navigator_16x16_projection_replay_v1.bin"
    } else if (array_side == 8) {
        out_len=38920; ffn3_len=10248; result_len=256; btt_width=16
        fixture_id="f6000500"; build_id="f6000004"; config_id="f6000304"
        firmware="asr/p4_005_projection_replay_v1.bin"
    } else bad("unexpected array side")
    fw_len=out_len+ffn3_len+2*result_len
    passed_suffix=" out=" result_len " actual=" result_len " armed=1 start=1 tx=1 rx=1 m6=1 golden=1 guards=1 pass=1"
}
function expected_terminal(which) {
    if (which==1) return "ASR_P4_005_REPLAY " run_id " OUT block=1 shape=1 work=0 in=" out_len passed_suffix
    if (which==2) return "ASR_P4_005_REPLAY " run_id " FFN3 block=2 shape=1 work=0 in=" ffn3_len passed_suffix
    if (which==3) return "ASR_P4_005_REPLAY " run_id " ABORT projection=ffn3 armed=1 start=1 tx_issued=0 aborted=1 halted=1 local_reset=1 poison=1 pass=1"
    if (which==4) return "ASR_P4_005_REPLAY " run_id " RETRY projection=ffn3 block=2 shape=1 work=0 in=" ffn3_len passed_suffix
    if (which==5) return "ASR_P4_005_REPLAY " run_id " FINAL_STOP halted=1 local_reset=1 callbacks_drained=1 buffers_freed=1 pass=1"
    return "ASR_P4_005_REPLAY " run_id " PASS"
}
NR==FNR {
    line=$0
    if (line != expected_terminal(++terminal_count)) bad("terminal line/field/order mismatch at " terminal_count)
    next
}
{
    if ($1 != "ASR_P4_005_REPLAY_TRACE" || $2 != run_id) { bad("foreign trace record"); next }
    kind=$3; fields()
    if (kind=="VECTOR") {
        vectors++
        if (f["firmware"]!=firmware || f["bytes"]!=fw_len ||
            f["sha256"]!=expected_vectors || f["manifest_sha256"]!=expected_manifest ||
            f["sha256_impl"]!~/^kernel_private:[0-9a-f]{64}$/ ||
            f["validation_sha256"]!=expected_validation || f["out_tx_sha256"]!=out_tx ||
            f["out_golden_sha256"]!=out_gold || f["ffn3_tx_sha256"]!=ffn3_tx ||
            f["ffn3_golden_sha256"]!=ffn3_gold) bad("vector package/segment hash identity")
    } else if (kind=="IDENTITY") {
        identities++
        fixture=hx(f["fixture"]); ip=f["ip"]; abi=f["abi"]; build=f["build"]; config=f["config"]
        if (fixture!=hx(fixture_id) || f["reset_state"]!="1" || ip!="4d365359" ||
            abi!="80000001" || build!=build_id || config!=config_id) bad("fixture/M6 identity")
    } else if (kind=="CASE" || kind=="CONFIG" || kind=="ARM" || kind=="START" || kind=="TX_BEGIN" || kind=="TX_ISSUE" || kind=="DEADLINE") {
        tag=f["tag"]+0; epoch=f["epoch"]+0
        if (tag<1 || tag>4 || epoch!=(tag==4?2:1)) { bad("invalid work epoch/tag " kind); next }
        one(kind,tag)
        if (kind=="CASE") {
            if (f["in"]!=(tag==1?out_len:ffn3_len) || f["out"]!=result_len || f["budget_ms"]!=(tag==3?"50":"2000")) bad("case size/budget")
            begin_ns[tag]=f["begin_ns"]+0
        } else if (kind=="CONFIG") {
            if (f["in"]!=(tag==1?out_len:ffn3_len) || f["out"]!=result_len || f["irq_enable"]!="7" ||
                f["block"]!=(tag==1?"00000001":"00000002") || f["shape"]!="00000001" || f["work"]!="00000000") bad("M6 config identity")
            config_ns[tag]=f["ns"]+0
        } else if (kind=="ARM") {
            cr=hx(f["cr"]); sr=hx(f["sr"])
            cap=result_len+32
            if (!bit(cr,1) || bit(cr,4) || !(bit(cr,4096)&&bit(cr,16384)) || bit(sr,1)||bit(sr,2)||bit(sr,8)||
                (sr%16)>0 || int(sr/16)%128!=0 || f["btt"]!=cap || f["btt"]!=f["expected_btt"] || f["addr"]!=f["expected_addr"]) bad("RX armed readback")
            arm_ns[tag]=f["ns"]+0
        } else if (kind=="START") {
            if (hx(f["active"])!=tag || hx(f["status"])!=1) bad("START acceptance witness")
            start_ns[tag]=f["ns"]+0
        } else if (kind=="TX_BEGIN") tx_ns[tag]=f["ns"]+0
        else if (kind=="TX_ISSUE") { issue_ns[tag]=f["ns"]+0; cookie[tag]=f["cookie"]+0; if(cookie[tag]<=0)bad("TX cookie") }
        else if (kind=="DEADLINE") { deadline_ns=f["ns"]+0; if(tag!=3 || f["tx_issued"]!="0")bad("abort deadline") }
    } else if (kind=="EVENT") {
        tag=f["tag"]+0; epoch=f["epoch"]+0; event=f["kind"]
        if ((tag!=1&&tag!=2&&tag!=4) || epoch!=(tag==4?2:1) || f["seq"]!~/^[0-9]+$/ || f["ns"]!~/^[0-9]+$/ || f["ns"]+0<=0) bad("event identity")
        one("EVENT_" event,tag)
        seq=f["seq"]+0; if(++sequences[seq]!=1)bad("duplicate event sequence")
        if (event=="TX" || event=="RX") {
            if(f["valid"]!="1" || f["result"]!="0" || f["duplicate"]!="0" || f["cookie"]+0<=0)bad("DMA callback evidence")
            if(event=="TX")event_cookie[tag]=f["cookie"]+0
        } else if (event=="PL") {
            if(f["irq"]!="00000001" || f["status"]!="00000002" || f["error"]!="00000000" ||
               f["in"]!=(tag==1?out_len:ffn3_len) || f["out"]!=result_len)bad("M6 IRQ evidence")
        } else bad("unexpected event kind")
    } else if (kind=="COMPLETE") {
        tag=f["tag"]+0; epoch=f["epoch"]+0; complete_count++
        if (tag!=(complete_count==1?1:complete_count==2?2:4) || epoch!=(tag==4?2:1))bad("completion identity/order")
        tx=hx(f["tx_sr"]); rx=hx(f["rx_sr"])
        if(!bit(tx,2)||bit(tx,1)||bit(tx,8)||!bit(rx,2)||bit(rx,1)||bit(rx,8)||
           int(tx/16)%128!=0 || int(rx/16)%128!=0 || f["actual"]!=result_len ||
           f["irq"]!="00000001" || hx(f["irq_tag"])!=tag || f["irq_state"]!="00000002" ||
           f["status"]!="00000002" || f["in"]!=(tag==1?out_len:ffn3_len) || f["out"]!=result_len)bad("completion registers/counts")
    } else if (kind=="RESET_STATE") {
        reset_states++
        if (f["ip"]!~/^[0-9a-f]{8}$/ || f["abi"]!~/^[0-9a-f]{8}$/ ||
            f["build"]!~/^[0-9a-f]{8}$/ || f["config"]!~/^[0-9a-f]{8}$/) bad("invalid reset IDs")
        if (reset_states==1) { reset_ip=f["ip"]; reset_abi=f["abi"]; reset_build=f["build"]; reset_config=f["config"] }
        if (f["ip"]!=reset_ip || f["abi"]!=reset_abi || f["build"]!=reset_build || f["config"]!=reset_config)bad("reset M6 IDs changed")
        if (identities && (f["ip"]!=ip || f["abi"]!=abi || f["build"]!=build || f["config"]!=config))bad("reset identity differs from initial identity")
        split("status irq enable block shape work host expect_in expect_out active in out error hi_before lo hi_after",names," ")
        for(i=1;i<=16;i++)if(f[names[i]]!="00000000")bad("nonzero reset register " names[i])
    } else if (kind=="READY") {
        readies++; tc=hx(f["tx_cr"]); rc=hx(f["rx_cr"]); ts=hx(f["tx_sr"]); rs=hx(f["rx_sr"])
        if(bit(tc,1)||bit(tc,4)||bit(rc,1)||bit(rc,4)||!bit(tc,4096)||!bit(tc,16384)||!bit(rc,4096)||!bit(rc,16384)||
           !bit(ts,1)||!bit(rs,1)||bit(ts,8)||bit(rs,8)||int(ts/16)%128!=0||int(rs/16)%128!=0)bad("DMA ready state")
    } else if (kind=="RESET") {
        resets++
        if(f["before"]!=fixture_id || hx(f["asserted"])!=hx(fixture_id)+1 || f["released"]!=fixture_id)bad("fixture reset feedback")
    } else if (kind=="STOP") {
        stops++; tc=hx(f["tx_cr"]);rc=hx(f["rx_cr"]);ts=hx(f["tx_sr"]);rs=hx(f["rx_sr"])
        if(bit(tc,1)||bit(tc,4)||bit(rc,1)||bit(rc,4)||!bit(ts,1)||!bit(rs,1)||
           f["terminate_tx"]!="0"||f["terminate_rx"]!="0")bad("DMA stop proof")
    } else if (kind=="ABORT") {
        aborts++; tag=f["tag"]+0
        if(tag!=3 || f["status"]!="00000008" || f["rx_callback"]!="0")bad("expected FFN3 abort")
    } else if (kind=="DT") {
        if ("child" in f) {
            if (f["width"]!="0/64" || f["dre"]!="0" ||
                !((f["tx"]=="1"&&f["rx"]=="0") || (f["tx"]=="0"&&f["rx"]=="1"))) bad("DMA child DT trace")
            if (f["tx"]=="1")dt_tx_child++; else dt_rx_child++
        } else {
            if (index(f["tx"],"dma@40400000/")==0 || index(f["rx"],"dma@40400000/")==0 ||
                f["names"]!="0,1" || f["compatible"]!="1" || f["resource_ret"]!="0" ||
                f["addrwidth"]!="0/32" || f["lengthwidth"]!=("0/" btt_width) || f["sg"]!="0") bad("DMA provider DT trace")
            dt_provider++
        }
    } else if (kind=="DT_FAIL" || kind=="VECTOR_FAIL" || kind=="IRQ_BAD" || kind=="IRQ_DUP") {
        bad("unexpected failure/diagnostic record " kind)
    }
}
END {
    if(terminal_count!=6)bad("expected exactly six terminal records")
    if(vectors!=1 || identities!=1 || dt_provider!=1 || dt_tx_child!=1 || dt_rx_child!=1)bad("missing/duplicate package, DT or identity record")
    for(t=1;t<=4;t++) {
        if(seen["CASE",t]!=1||seen["CONFIG",t]!=1||seen["ARM",t]!=1||seen["START",t]!=1)bad("missing work stage tag=" t)
        if(!(begin_ns[t]<=config_ns[t]&&config_ns[t]<=arm_ns[t]&&arm_ns[t]<=start_ns[t]))bad("work stage order tag=" t)
        if(t!=3 && (seen["TX_BEGIN",t]!=1||seen["TX_ISSUE",t]!=1||seen["EVENT_TX",t]!=1||seen["EVENT_RX",t]!=1||seen["EVENT_PL",t]!=1||cookie[t]!=event_cookie[t]||!(start_ns[t]<=tx_ns[t]&&tx_ns[t]<=issue_ns[t])))bad("tripartite completion/issue order tag=" t)
    }
    for(i=1;i<=9;i++)if(sequences[i]!=1)bad("missing tripartite event sequence " i)
    if(seen["DEADLINE",3]!=1||seen["TX_BEGIN",3]||seen["TX_ISSUE",3]||deadline_ns<start_ns[3]||complete_count!=3||
       resets!=2||stops!=2||readies!=2||reset_states!=3||aborts!=1)bad("missing recovery/final stop evidence")
    if(errors)exit 1
    print "PASS: P4-005 independent marker and tripartite trace checks"
}
