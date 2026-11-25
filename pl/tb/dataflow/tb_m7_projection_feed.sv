`timescale 1ns/1ps
module tb_m7_projection_feed;
  import p1006_reference_constants::*;
  reg clk_compute=0; always #5 clk_compute=~clk_compute;
  reg rst_compute=1,cancel=0,work_valid=0,s_axis_tvalid=0,s_axis_tlast=0,feed_done_ready=0;
  reg [31:0] work_tag=0,work_m0=0,work_n0=0;
  reg [15:0] work_m_valid=8,work_n_valid=8,work_k_total=0;
  reg [63:0] s_axis_tdata=0; reg [7:0] s_axis_tkeep=8'hff;
  wire work_ready,s_axis_tready,feed_done_valid,fault,quiescent;
  wire [31:0] feed_done_tag;
  wire tile_req_valid,tile_req_ready,tile_req_first_k,tile_req_last_k,tile_req_a_signed,tile_req_b_signed;
  wire [31:0] tile_req_tag,tile_req_k0,tile_req_batch,tile_req_m0,tile_req_n0,tile_req_arith_cfg;
  wire [15:0] tile_req_slice_id,tile_req_m_valid,tile_req_n_valid,tile_req_k_valid;
  wire [7:0] tile_req_za,tile_req_zb;
  wire mac_valid,mac_ready; wire [31:0] mac_tag; wire [15:0] mac_slice_id,mac_q; wire [63:0] mac_a,mac_b;
  wire slice_rsp_valid,slice_rsp_ready,slice_rsp_last_k; wire [31:0] slice_rsp_tag; wire [15:0] slice_rsp_slice_id;
  wire m8_tile_ready,m8_mac_ready,m8_fault,m8_quiet;
  wire m8_rsp_valid,m8_rsp_last; wire [31:0] m8_rsp_tag; wire [15:0] m8_rsp_slice;
  reg inject=0, inject_valid=0, inject_last=0; reg [31:0] inject_tag=0; reg [15:0] inject_slice=0;
  assign slice_rsp_valid=inject ? inject_valid : m8_rsp_valid;
  assign slice_rsp_tag=inject ? inject_tag : m8_rsp_tag;
  assign slice_rsp_slice_id=inject ? inject_slice : m8_rsp_slice;
  assign slice_rsp_last_k=inject ? inject_last : m8_rsp_last;
  reg check_enable=1, force_stall=0;
  wire result_valid,result_last; reg result_ready=1; wire [31:0] result_tag; wire [15:0] result_row,result_col;
  wire signed [31:0] result_value; wire [15:0] accepted_count,committed_count;
  reg gate_tile=1,gate_mac=1;
  assign tile_req_ready=m8_tile_ready && gate_tile;
  assign mac_ready=m8_mac_ready && gate_mac;
  m7_projection_feed dut(.*);
  compute_engine_top #(.M_ROWS(TILE_M),.N_COLS(TILE_N),.MAX_SLICE_K(TILE_K),.MAX_TOTAL_K(4096)) m8 (
    .clk_compute(clk_compute),.rst_compute(rst_compute),.cancel(cancel),
    .tile_req_valid(tile_req_valid && gate_tile),.tile_req_ready(m8_tile_ready),.tile_req_tag(tile_req_tag),
    .tile_req_slice_id(tile_req_slice_id),.tile_req_first_k(tile_req_first_k),.tile_req_last_k(tile_req_last_k),
    .tile_req_m_valid(tile_req_m_valid),.tile_req_n_valid(tile_req_n_valid),.tile_req_k_valid(tile_req_k_valid),
    .tile_req_k0(tile_req_k0),.tile_req_batch(tile_req_batch),.tile_req_m0(tile_req_m0),.tile_req_n0(tile_req_n0),
    .tile_req_arith_cfg(tile_req_arith_cfg),.tile_req_a_signed(tile_req_a_signed),.tile_req_b_signed(tile_req_b_signed),.tile_req_za(tile_req_za),.tile_req_zb(tile_req_zb),
    .mac_valid(mac_valid && gate_mac),.mac_ready(m8_mac_ready),.mac_tag(mac_tag),.mac_slice_id(mac_slice_id),.mac_q(mac_q),.mac_a(mac_a),.mac_b(mac_b),
    .result_valid(result_valid),.result_ready(result_ready),.result_tag(result_tag),.result_row(result_row),.result_col(result_col),.result_value(result_value),.result_last(result_last),
    .slice_rsp_valid(m8_rsp_valid),.slice_rsp_ready(slice_rsp_ready && !inject),.slice_rsp_tag(m8_rsp_tag),.slice_rsp_slice_id(m8_rsp_slice),.slice_rsp_last_k(m8_rsp_last),
    .fault(m8_fault),.quiescent(m8_quiet),.accepted_count(accepted_count),.committed_count(committed_count));
  reg [7:0] packet[0:119863]; reg [31:0] golden[0:223];
  string filename; integer job=0,cycle=0,base=0,bytes=0,mv=8,nv=8,k=0,goldbase=0;
  integer packet_index=0,slice=0,q=0,results=0,last_load=-1,last_axis=-1,request_time=-1,prev_mac=-1, i; reg stress=0;
  reg prev_mac_stall=0,prev_tile_stall=0; reg [191:0] held_mac; reg [275:0] held_tile;
  wire [191:0] mac_payload={mac_tag,mac_slice_id,mac_q,mac_a,mac_b};
  wire [275:0] tile_payload={tile_req_tag,tile_req_slice_id,tile_req_first_k,tile_req_last_k,tile_req_m_valid,tile_req_n_valid,tile_req_k_valid,tile_req_k0,tile_req_batch,tile_req_m0,tile_req_n0,tile_req_arith_cfg,tile_req_a_signed,tile_req_b_signed,tile_req_za,tile_req_zb};
  always @(posedge clk_compute) begin
    cycle=cycle+1;
    if(!rst_compute && !cancel && check_enable) begin
      if (fault || m8_fault) $fatal(1,"fault cycle %0d job %0d",cycle,job);
      if(prev_mac_stall && (!mac_valid || mac_payload !== held_mac)) $fatal(1,"MAC changed under stall");
      if(prev_tile_stall && (!tile_req_valid || tile_payload !== held_tile)) $fatal(1,"tile changed under stall");
      prev_mac_stall=mac_valid && !mac_ready; held_mac=mac_payload;
      prev_tile_stall=tile_req_valid && !tile_req_ready; held_tile=tile_payload;
      if(s_axis_tvalid && s_axis_tready) begin
        if(packet_index>1 && ((packet_index-1)%128)!=0 && cycle!=last_axis+1) $fatal(1,"load throughput gap at beat %0d",packet_index);
        last_axis=cycle;
        if(packet_index>0 && ((packet_index-1)%128)==127) last_load=cycle;
        packet_index=packet_index+1;
      end
      if(tile_req_valid && tile_req_ready) begin
        if(tile_req_tag!==work_tag || tile_req_slice_id!==slice || tile_req_k0!==slice*64 || tile_req_k_valid!==((k-slice*64>64)?64:k-slice*64) || tile_req_first_k!==(slice==0) || tile_req_last_k!==((slice+1)*64>=k) || tile_req_m_valid!==mv || tile_req_n_valid!==nv || tile_req_za!==packet[base] || tile_req_zb!==0 || tile_req_a_signed!==0 || tile_req_b_signed!==1 || tile_req_batch!==0 || tile_req_m0!==work_m0 || tile_req_n0!==work_n0 || tile_req_arith_cfg!==0) $fatal(1,"bad request job %0d slice %0d",job,slice);
        if(cycle<=last_load || (!stress && cycle!=last_load+1)) $fatal(1,"request latency %0d",cycle-last_load);
        request_time=cycle; q=0; prev_mac=-1;
      end
      if(mac_valid && mac_ready) begin
        if(mac_tag!==work_tag || mac_slice_id!==slice || mac_q!==q) $fatal(1,"MAC identity job %0d slice %0d q %0d",job,slice,q);
        for(i=0;i<8;i=i+1) begin
          if(mac_a[i*8+:8] !== ((i<mv)?packet[base+8+slice*1024+i*64+q]:8'b0)) $fatal(1,"A lane %0d slice %0d q %0d got %h",i,slice,q,mac_a[i*8+:8]);
          if(mac_b[i*8+:8] !== ((i<nv)?packet[base+8+slice*1024+512+q*8+i]:8'b0)) $fatal(1,"B lane %0d slice %0d q %0d",i,slice,q);
        end
        if(!stress && q==0 && cycle!=request_time+3) $fatal(1,"first MAC latency %0d",cycle-request_time);
        if(!stress && q>0 && cycle!=prev_mac+1) $fatal(1,"MAC throughput gap");
        q=q+1; prev_mac=cycle;
      end
      if(result_valid && result_ready) begin
        if(result_tag!==work_tag || result_row!==results/nv || result_col!==results%nv || result_value!==$signed(golden[goldbase+results]) || result_last!==(results==mv*nv-1)) $fatal(1,"result job %0d idx %0d got %0d expected %0d",job,results,result_value,$signed(golden[goldbase+results]));
        results=results+1;
      end
      if(slice_rsp_valid && slice_rsp_ready) begin
        if(q!=((k-slice*64>64)?64:k-slice*64) || slice_rsp_tag!==work_tag || slice_rsp_slice_id!==slice || slice_rsp_last_k!==((slice+1)*64>=k)) $fatal(1,"bad response");
        slice=slice+1;
      end
    end else begin prev_mac_stall=0;prev_tile_stall=0; end
  end
  task runjob(input integer j,input integer off,input integer nbytes,input integer total,input integer rows,input integer cols,input integer gb,input integer stall);
    integer b,lane;
    begin
      @(negedge clk_compute); job=j;base=off;bytes=nbytes;k=total;mv=rows;nv=cols;goldbase=gb;stress=stall;packet_index=0;slice=0;q=0;results=0;last_load=-1;request_time=-1;
      work_tag=32'h100+j;work_m0=(j==2)?8:0;work_n0=(j==2)?8:0;work_m_valid=rows;work_n_valid=cols;work_k_total=total;work_valid=1;feed_done_ready=0;
      do @(posedge clk_compute); while(!work_ready);
      @(negedge clk_compute); work_valid=0;
      for(b=0;b<nbytes/8;b=b+1) begin
        s_axis_tvalid=1;s_axis_tlast=(b==nbytes/8-1);
        for(lane=0;lane<8;lane=lane+1) s_axis_tdata[lane*8+:8]=packet[off+b*8+lane];
        do @(posedge clk_compute); while(!s_axis_tready);
        @(negedge clk_compute);
      end
      s_axis_tvalid=0;s_axis_tlast=0;
      wait(feed_done_valid); if(feed_done_tag!==work_tag || results!=rows*cols || slice!=(total+63)/64) $fatal(1,"bad done");
      repeat(5) begin @(negedge clk_compute); if(!feed_done_valid || feed_done_tag!==work_tag || work_ready) $fatal(1,"done hold"); end
      feed_done_ready=1; @(posedge clk_compute); @(negedge clk_compute);feed_done_ready=0;
      $display("PASS job=%0d K=%0d vectors=%0d results=%0d",j,total,total,results);
    end
  endtask
  always @(negedge clk_compute) if(force_stall) begin gate_mac=0;gate_tile=1;end else if(stress && !rst_compute) begin gate_mac=((cycle%29)<18);gate_tile=((cycle%17)<12);end else begin gate_mac=1;gate_tile=1;end
  task reset_both;
    begin
      @(negedge clk_compute); rst_compute=1; cancel=0; work_valid=0; s_axis_tvalid=0; inject=0; inject_valid=0; force_stall=0; feed_done_ready=0;
      repeat(3) @(negedge clk_compute); rst_compute=0;
      repeat(2) @(negedge clk_compute);
    end
  endtask
  task descriptor(input integer rows,input integer cols,input integer total);
    begin
      @(negedge clk_compute);work_m_valid=rows;work_n_valid=cols;work_k_total=total;work_tag=32'h9876;work_m0=0;work_n0=0;work_valid=1;
      do @(posedge clk_compute); while(!work_ready);
      @(negedge clk_compute);work_valid=0;
    end
  endtask
  task sendbeat(input [63:0] data,input [7:0] keep,input bit last);
    begin
      @(negedge clk_compute);s_axis_tdata=data;s_axis_tkeep=keep;s_axis_tlast=last;s_axis_tvalid=1;
      do @(posedge clk_compute); while(!s_axis_tready);
      @(negedge clk_compute);s_axis_tvalid=0;s_axis_tlast=0;s_axis_tkeep=8'hff;
    end
  endtask
  task expect_fault;
    begin
      repeat(2) @(negedge clk_compute); if(!fault || work_ready || tile_req_valid || mac_valid || feed_done_valid) $fatal(1,"fault/stop expected");
      repeat(3) @(negedge clk_compute); if(!fault) $fatal(1,"fault not sticky");
    end
  endtask
  task cancel_check(input bit pending_read);
    begin
      @(negedge clk_compute); cancel=1; s_axis_tvalid=1; #1;
      if(tile_req_valid || mac_valid || feed_done_valid || work_ready || !s_axis_tready) $fatal(1,"cancel combinational suppression");
      @(negedge clk_compute);
      if(pending_read && quiescent) $fatal(1,"quiescent before outstanding read drains");
      repeat(3) @(negedge clk_compute);
      cancel=0;s_axis_tvalid=0;
      repeat(4) @(negedge clk_compute);
      if(!quiescent || work_ready || tile_req_valid || mac_valid || feed_done_valid) $fatal(1,"cancel drain or stale transaction");
    end
  endtask
  // Independent response producer: valid is held from before the packet starts.
  // Only external handshakes are observed; no feeder internals are sampled.
  reg early_guard=0, early_received=0;
  time last_mac_at=0;
  always @(posedge clk_compute) if(early_guard && !rst_compute && !cancel) begin
    if(!inject_valid) $fatal(1,"early response did not remain valid");
    if(slice_rsp_ready && last_mac_at==0) $fatal(1,"accepted response before final MAC");
    if(mac_valid && mac_ready) begin
      if(mac_q!=0 || last_mac_at!=0) $fatal(1,"unexpected K=1 MAC");
      last_mac_at=$time;
    end
    if(last_mac_at!=0 && $time==last_mac_at+10) begin
      if(!slice_rsp_ready || !slice_rsp_valid) $fatal(1,"response not accepted directly after MAC");
      early_received=1;
    end
  end
  task start_stub_work(input bit early);
    integer x;
    begin
      reset_both(); descriptor(8,8,1);
      @(negedge clk_compute); inject=1;inject_tag=32'h9876;inject_slice=0;inject_last=1;
      inject_valid=early;early_guard=early;early_received=0;last_mac_at=0;
      // sendbeat leaves an entire AXIS-valid low cycle between successive beats.
      sendbeat(0,8'hff,0);
      for(x=0;x<128;x=x+1) sendbeat(0,8'hff,x==127);
    end
  endtask
  task stub_complete;
    begin
      wait(slice_rsp_ready); @(negedge clk_compute); inject_valid=1;
      @(posedge clk_compute); @(negedge clk_compute); inject_valid=0;
      wait(feed_done_valid); #1;
      if(feed_done_tag!==32'h9876 || quiescent || work_ready || fault) $fatal(1,"stub DONE identity or state");
    end
  endtask
  task channel_edge_tests;
    begin
      check_enable=0;stress=0;
      start_stub_work(1);
      wait(early_received); @(negedge clk_compute); early_guard=0;inject_valid=0;
      wait(feed_done_valid); #1;
      if(feed_done_tag!==32'h9876 || quiescent || fault) $fatal(1,"early stub completion");
      $display("PASS AXIS valid bubbles, early response and adjacent MAC/response");
      cancel_check(0);
      start_stub_work(0); wait(slice_rsp_ready); cancel_check(0);
      start_stub_work(0); wait(slice_rsp_ready); reset_both();
      if(!work_ready || !quiescent || fault || feed_done_valid || mac_valid) $fatal(1,"WAIT_RSP reset");
      start_stub_work(0); stub_complete(); cancel_check(0);
      start_stub_work(0); stub_complete(); reset_both();
      if(!work_ready || !quiescent || fault || feed_done_valid || mac_valid) $fatal(1,"DONE reset");
      $display("PASS WAIT_RSP and DONE cancel/reset");
      check_enable=1;
    end
  endtask
  task negative_tests;
    integer x;
    begin
      check_enable=0; stress=0;
      @(negedge clk_compute); rst_compute=1; work_valid=1; work_m_valid=8;work_n_valid=8;work_k_total=1;
      repeat(2) @(negedge clk_compute); rst_compute=0; #1;
      if(work_ready) $fatal(1,"work ready before reset release edge");
      @(posedge clk_compute); if(work_ready) $fatal(1,"work accepted on reset release edge");
      @(negedge clk_compute); work_valid=0;
      if(!work_ready) $fatal(1,"work not ready after reset release edge");
      reset_both(); descriptor(0,8,1); expect_fault();
      reset_both(); descriptor(8,9,1); expect_fault();
      reset_both(); descriptor(8,8,0); expect_fault();
      reset_both(); descriptor(8,8,4097); expect_fault();
      reset_both(); descriptor(8,8,1); sendbeat(64'h100,8'hff,0); expect_fault();
      reset_both(); descriptor(8,8,1); sendbeat(0,8'hfe,0); expect_fault();
      reset_both(); descriptor(8,8,1); sendbeat(0,8'hff,1); expect_fault();
      reset_both(); descriptor(8,8,1); sendbeat(0,8'hff,0);
      for(x=0;x<128;x=x+1) sendbeat(0,8'hff,0);
      expect_fault();
      reset_both(); descriptor(8,8,1); sendbeat(0,8'hff,0);
      for(x=0;x<10;x=x+1) sendbeat(0,8'hff,0);
      cancel_check(0);
      reset_both(); descriptor(8,8,1); sendbeat(0,8'hff,0);force_stall=1;
      for(x=0;x<128;x=x+1) sendbeat(0,8'hff,x==127);
      wait(mac_valid); cancel_check(0);
      // Cancel immediately after the first scheduled RAM read edge (T+1).
      reset_both(); descriptor(8,8,1); sendbeat(0,8'hff,0);force_stall=1;
      for(x=0;x<128;x=x+1) sendbeat(0,8'hff,x==127);
      do @(posedge clk_compute); while(!(tile_req_valid && tile_req_ready));
      @(posedge clk_compute); cancel_check(1);
      reset_both(); descriptor(8,8,1); inject=1;sendbeat(0,8'hff,0);
      for(x=0;x<128;x=x+1) sendbeat(0,8'hff,x==127);
      wait(slice_rsp_ready); @(negedge clk_compute); inject_tag=32'h9877;inject_slice=0;inject_last=1;inject_valid=1;
      @(posedge clk_compute); @(negedge clk_compute); inject_valid=0; expect_fault();
      $display("PASS malformed descriptor, keep, TLAST, PARAM, response and cancel cases");
      reset_both(); check_enable=1;
    end
  endtask
  initial begin
    if(!$value$plusargs("packet=%s",filename)) $fatal(1,"packet path"); $readmemh(filename,packet);
    if(!$value$plusargs("gold=%s",filename)) $fatal(1,"gold path"); $readmemh(filename,golden);
    repeat(4) @(negedge clk_compute);rst_compute=0;
    runjob(0,0,38920,2432,8,8,0,0);
    runjob(1,38920,10248,640,8,8,64,1);
    runjob(2,49168,2056,65,1,2,128,1);
    runjob(3,51224,1032,1,3,5,130,0);
    runjob(4,52256,1032,63,7,1,145,1);
    runjob(5,53288,1032,64,2,8,152,0);
    runjob(6,54320,65544,4096,8,7,168,1);
    negative_tests();
    channel_edge_tests();
    runjob(2,49168,2056,65,1,2,128,1);
    $display("PASS M7 projection feed"); $finish;
  end
  initial begin #10000000; $fatal(1,"timeout");end
endmodule

