`timescale 1ns/1ps
`default_nettype none
module tb_focused_t3_16x16;
  localparam integer M=16, N=16, K=64;
  reg clk=0; always #5 clk=~clk;
  reg rst=1, cancel=0, work_valid=0;
  wire work_ready;
  reg [31:0] work_tag=32'h1601, work_m0=0, work_n0=0;
  reg [15:0] work_m_valid=16, work_n_valid=16, work_k_total=64;
  reg axis_valid=0; reg [63:0] axis_data=0; reg [7:0] axis_keep=8'hff; reg axis_last=0;
  wire axis_ready;
  wire tile_valid; reg tile_ready=1;
  wire [31:0] tile_tag,tile_k0,tile_batch,tile_m0,tile_n0,tile_cfg;
  wire [15:0] tile_slice,tile_mv,tile_nv,tile_kv;
  wire tile_first,tile_last,tile_as,tile_bs; wire [7:0] tile_za,tile_zb;
  wire mac_valid; reg mac_ready=1;
  wire [31:0] mac_tag; wire [15:0] mac_slice,mac_q;
  wire [127:0] mac_a,mac_b;
  reg rsp_valid=0; wire rsp_ready; reg [31:0] rsp_tag=0;
  reg [15:0] rsp_slice=0; reg rsp_last=0;
  wire done_valid; reg done_ready=0; wire [31:0] done_tag;
  wire fault,quiet;

  m7_projection_feed_overlap #(.MAX_TOTAL_K(4096),.M_ROWS(M),.N_COLS(N)) dut (
    .clk_compute(clk),.rst_compute(rst),.cancel(cancel),.work_valid(work_valid),.work_ready(work_ready),
    .work_tag(work_tag),.work_m0(work_m0),.work_n0(work_n0),.work_m_valid(work_m_valid),
    .work_n_valid(work_n_valid),.work_k_total(work_k_total),.s_axis_tvalid(axis_valid),
    .s_axis_tdata(axis_data),.s_axis_tkeep(axis_keep),.s_axis_tlast(axis_last),.s_axis_tready(axis_ready),
    .tile_req_valid(tile_valid),.tile_req_ready(tile_ready),.tile_req_tag(tile_tag),
    .tile_req_slice_id(tile_slice),.tile_req_first_k(tile_first),.tile_req_last_k(tile_last),
    .tile_req_m_valid(tile_mv),.tile_req_n_valid(tile_nv),.tile_req_k_valid(tile_kv),.tile_req_k0(tile_k0),
    .tile_req_batch(tile_batch),.tile_req_m0(tile_m0),.tile_req_n0(tile_n0),.tile_req_arith_cfg(tile_cfg),
    .tile_req_a_signed(tile_as),.tile_req_b_signed(tile_bs),.tile_req_za(tile_za),.tile_req_zb(tile_zb),
    .mac_valid(mac_valid),.mac_ready(mac_ready),.mac_tag(mac_tag),.mac_slice_id(mac_slice),.mac_q(mac_q),
    .mac_a(mac_a),.mac_b(mac_b),.slice_rsp_valid(rsp_valid),.slice_rsp_tag(rsp_tag),
    .slice_rsp_slice_id(rsp_slice),.slice_rsp_last_k(rsp_last),.slice_rsp_ready(rsp_ready),
    .feed_done_valid(done_valid),.feed_done_tag(done_tag),.feed_done_ready(done_ready),.fault(fault),.quiescent(quiet));

  integer errors=0, accepted=0, response_edges=0, last_response_accepts=0;
  reg observe_response_race=0;
  always @(posedge clk) if (!rst) begin
    if (axis_valid && axis_ready) begin
      accepted=accepted+1;
      if (observe_response_race && response_edges>0 && accepted==last_response_accepts+1) begin end
    end
    if (rsp_valid && rsp_ready) begin response_edges=response_edges+1; last_response_accepts=accepted; end
  end

  function automatic [7:0] aval(input integer row,input integer q);
    aval=(row*13+q*3+1)&255;
  endfunction
  function automatic [7:0] bval(input integer q,input integer col);
    bval=(q*7+col*11+5)&255;
  endfunction
  function automatic [63:0] packet_word(input integer segment,input integer index);
    integer lane,byte_index,row,q,col; reg [63:0] v;
    begin
      v=0;
      for(lane=0;lane<8;lane=lane+1) begin
        byte_index=index*8+lane;
        if(segment==1) begin row=byte_index/64; q=byte_index%64; v[lane*8+:8]=aval(row,q); end
        else begin q=byte_index/16; col=byte_index%16; v[lane*8+:8]=bval(q,col); end
      end
      packet_word=v;
    end
  endfunction

  task automatic reset_case;
    begin
      @(negedge clk); rst=1; cancel=0; work_valid=0; axis_valid=0; rsp_valid=0;
      mac_ready=1; tile_ready=1; done_ready=0; accepted=0; response_edges=0; last_response_accepts=0;
      repeat(3) @(negedge clk); rst=0; repeat(2) @(negedge clk);
      if(!quiet || fault || !work_ready) begin $display("FAIL reset state"); errors=errors+1; end
    end
  endtask
  task automatic begin_work(input integer kval,input [31:0] tag);
    begin
      @(negedge clk); work_k_total=kval; work_tag=tag; work_valid=1;
      do @(posedge clk); while(!work_ready);
      @(negedge clk); work_valid=0;
    end
  endtask
  task automatic send_word(input integer segment,input integer index,input bit last);
    begin
      @(negedge clk); axis_valid=1; axis_data=(segment==0)?64'h000000000000005a:packet_word(segment,index);
      axis_keep=8'hff; axis_last=last;
      do @(posedge clk); while(!axis_ready);
      @(negedge clk); axis_valid=0; axis_last=0;
    end
  endtask
  task automatic send_slice(input integer slice_no,input bit final_slice);
    integer i;
    begin
      if(slice_no==0) send_word(0,0,0);
      for(i=0;i<128;i=i+1) send_word(1,i,0);
      for(i=0;i<128;i=i+1) send_word(2,i,final_slice && i==127);
    end
  endtask
  task automatic respond(input [31:0] tag,input [15:0] sid,input bit last_k);
    begin
      @(negedge clk); rsp_valid=1; rsp_tag=tag; rsp_slice=sid; rsp_last=last_k;
      do @(posedge clk); while(!rsp_ready);
      @(negedge clk); rsp_valid=0;
    end
  endtask
  task automatic check_q0(input integer expected_slice);
    integer r,c;
    begin
      wait(mac_valid);
      if(mac_q!==0 || mac_tag!==work_tag || mac_slice!==expected_slice) begin $display("FAIL q0 identity q=%0d tag=%h slice=%0d expected_slice=%0d",mac_q,mac_tag,mac_slice,expected_slice); errors=errors+1; end
      for(r=0;r<M;r=r+1) if(mac_a[r*8+:8]!==aval(r,0)) begin $display("FAIL A16 row=%0d expected=%02x got=%02x",r,aval(r,0),mac_a[r*8+:8]); errors=errors+1; end
      for(c=0;c<N;c=c+1) if(mac_b[c*8+:8]!==bval(0,c)) begin $display("FAIL B16 col=%0d expected=%02x got=%02x",c,bval(0,c),mac_b[c*8+:8]); errors=errors+1; end
      if(errors==0) $display("PASS first K vector: all 16 A rows and 16 B columns match independent oracle");
    end
  endtask

  integer i, before_rsp;
  initial begin
    reset_case();
    begin_work(64,32'h1601); send_slice(0,1); check_q0(0);
    mac_ready=1;
    repeat(64) begin wait(mac_valid); @(posedge clk); @(negedge clk); end
    wait(rsp_ready); respond(32'h1601,0,1); wait(done_valid); done_ready=1;
    @(negedge clk); done_ready=0;
    if(fault) begin $display("FAIL basic 16x16 slice fault"); errors=errors+1; end

    // Fill both banks; the third slice's first A beat must wait for a matching response.
    reset_case(); begin_work(192,32'h1602);
    send_slice(0,0); wait(rsp_ready);
    send_slice(1,0);
    if(axis_ready || !rsp_ready) begin $display("FAIL two full banks not backpressuring third slice"); errors=errors+1; end
    @(negedge clk); axis_valid=1; axis_data=packet_word(1,0); axis_keep=8'hff; axis_last=0;
    repeat(3) begin @(posedge clk); if(axis_ready) begin $display("FAIL third slice accepted before response"); errors=errors+1; end end
    @(negedge clk); rsp_valid=1; rsp_tag=32'h1602; rsp_slice=0; rsp_last=0; before_rsp=accepted;
    @(posedge clk); if(!(rsp_ready && axis_valid && !axis_ready)) begin $display("FAIL response edge race precondition"); errors=errors+1; end
    @(negedge clk); rsp_valid=0;
    if(axis_ready) begin end
    @(posedge clk); if(!axis_ready) begin $display("FAIL bank not released for following-edge write"); errors=errors+1; end
    @(negedge clk);
    if(accepted!=before_rsp+1) begin $display("FAIL write did not commit exactly next edge accepted=%0d before=%0d",accepted,before_rsp); errors=errors+1; end
    axis_valid=0;
    wait(mac_valid); check_q0(1);
    $display("PASS full banks hold third slice until authenticated response; write commits next edge");

    // Bad response and an otherwise valid A beat on the same edge: no RAM write.
    reset_case(); begin_work(192,32'h1603); send_slice(0,0); wait(rsp_ready);
    send_word(1,0,0); send_word(1,1,0); send_word(1,2,0); send_word(1,3,0);
    @(negedge clk); axis_valid=1; axis_data=packet_word(1,4); axis_keep=8'hff; axis_last=0;
    rsp_valid=1; rsp_tag=32'hffff1603; rsp_slice=0; rsp_last=0; #1;
    if(!axis_ready || !rsp_ready || dut.wr_a || dut.wr_b) begin $display("FAIL bad response same-edge suppression setup axis=%b rsp=%b wa=%b wb=%b",axis_ready,rsp_ready,dut.wr_a,dut.wr_b); errors=errors+1; end
    @(posedge clk); @(negedge clk); axis_valid=0; rsp_valid=0;
    if(!fault || dut.wr_a || dut.wr_b || done_valid) begin $display("FAIL bad response same-edge stop"); errors=errors+1; end
    else $display("PASS bad response plus valid input inhibits write and completion");

    // Cancel while a synchronous read is outstanding, drain it, reset and retry.
    reset_case(); begin_work(64,32'h1604); send_slice(0,1); wait(tile_valid); @(posedge clk);
    wait(dut.reader.rd_pending); @(negedge clk); cancel=1; @(negedge clk); cancel=0;
    repeat(4) @(negedge clk);
    if(!quiet || done_valid) begin $display("FAIL cancel pending read did not drain/quiesce"); errors=errors+1; end
    reset_case(); begin_work(64,32'h1605); send_slice(0,1); check_q0(0);
    if(fault) begin $display("FAIL reset retry work fault"); errors=errors+1; end
    else $display("PASS cancel pending read, coordinated reset, and clean retry");

    if(errors) $fatal(1,"focused T3 checks failed: %0d",errors);
    $display("PASS tb_focused_t3_16x16"); $finish;
  end
endmodule
`default_nettype wire
