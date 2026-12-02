`timescale 1ns/1ps
`default_nettype none
// Independent focused T1 checks for the 4x4 output-stationary array.
module tb_m8_throughput_t1;
  localparam integer R=4, C=4, D=R+C-2;
  reg clk=0; always #5 clk=~clk;
  integer cycle=0; always @(posedge clk) cycle<=cycle+1;
  reg rst=1, cancel=0;
  reg req=0, req_last=1;
  reg [31:0] req_tag=0;
  reg [15:0] req_slice=0, req_kv=0;
  reg [31:0] req_k0=0;
  wire req_ready;
  reg mac_valid=0;
  reg [31:0] mac_tag=0;
  reg [15:0] mac_slice=0, mac_q=0;
  reg [31:0] mac_a=0, mac_b=0;
  wire mac_ready;
  wire result_valid; reg result_ready=0;
  wire [31:0] result_tag; wire [15:0] result_row,result_col;
  wire signed [31:0] result_value; wire result_last;
  wire rsp_valid; reg rsp_ready=0;
  wire [31:0] rsp_tag; wire [15:0] rsp_slice; wire rsp_last;
  wire fault,quiescent; wire [15:0] accepted_count,committed_count;
  integer expected[0:R-1][0:C-1];
  integer checks=0;

  compute_engine_top #(.M_ROWS(R),.N_COLS(C),.MAX_SLICE_K(64),
    .MAX_TOTAL_K(130),.ACC_WIDTH(32),.DSP_ROWS(0)) dut (
    .clk_compute(clk),.rst_compute(rst),.cancel(cancel),
    .tile_req_valid(req),.tile_req_ready(req_ready),.tile_req_tag(req_tag),
    .tile_req_slice_id(req_slice),.tile_req_first_k(req_slice==0),
    .tile_req_last_k(req_last),.tile_req_m_valid(16'd4),.tile_req_n_valid(16'd4),
    .tile_req_k_valid(req_kv),.tile_req_k0(req_k0),.tile_req_batch(32'd0),
    .tile_req_m0(32'd0),.tile_req_n0(32'd0),.tile_req_arith_cfg(32'd0),
    .tile_req_a_signed(1'b0),.tile_req_b_signed(1'b1),
    .tile_req_za(8'd17),.tile_req_zb(8'hfd),
    .mac_valid(mac_valid),.mac_ready(mac_ready),.mac_tag(mac_tag),
    .mac_slice_id(mac_slice),.mac_q(mac_q),.mac_a(mac_a),.mac_b(mac_b),
    .result_valid(result_valid),.result_ready(result_ready),.result_tag(result_tag),
    .result_row(result_row),.result_col(result_col),.result_value(result_value),
    .result_last(result_last),.slice_rsp_valid(rsp_valid),.slice_rsp_ready(rsp_ready),
    .slice_rsp_tag(rsp_tag),.slice_rsp_slice_id(rsp_slice),.slice_rsp_last_k(rsp_last),
    .fault(fault),.quiescent(quiescent),.accepted_count(accepted_count),
    .committed_count(committed_count));

  function automatic integer avec(input integer row,input integer k);
    avec=(row*53+k*29+11)%256;
  endfunction
  // Signed two's-complement byte, deliberately varied across extrema and signs.
  function automatic integer bval(input integer col,input integer k);
    integer u; begin
      u=(col*47+k*31+7)%256;
      bval=(u>=128)?u-256:u;
    end
  endfunction
  function automatic [7:0] bbyte(input integer col,input integer k);
    integer v; begin v=bval(col,k); bbyte=v[7:0]; end
  endfunction

  task automatic tick; begin @(posedge clk); #1; end endtask
  task automatic reset_dut;
    begin
      @(negedge clk); rst=1; cancel=0; req=0; mac_valid=0;
      result_ready=0; rsp_ready=0; repeat(2) tick();
      @(negedge clk); rst=0; tick();
      if(fault || !quiescent) $fatal(1,"reset did not establish idle");
    end
  endtask
  task automatic start_slice(input [31:0] tag,input integer sid,input integer k0,
                             input integer kv,input bit last);
    begin
      @(negedge clk); req_tag=tag; req_slice=sid; req_k0=k0; req_kv=kv;
      req_last=last; req=1;
      @(posedge clk); if(!req_ready) $fatal(1,"request blocked tag=%h slice=%0d",tag,sid);
      #1; @(negedge clk); req=0;
      if(!mac_ready) $fatal(1,"MAC not enabled after request");
    end
  endtask
  task automatic send_vec(input [31:0] tag,input integer sid,input integer q,
                          input integer kglobal,output integer accepted_cycle);
    begin
      mac_tag=tag; mac_slice=sid; mac_q=q;
      for(integer m=0;m<R;m=m+1) mac_a[m*8 +: 8]=avec(m,kglobal);
      for(integer n=0;n<C;n=n+1) mac_b[n*8 +: 8]=bbyte(n,kglobal);
      mac_valid=1; @(posedge clk);
      if(!mac_ready) $fatal(1,"MAC rejected tag=%h slice=%0d q=%0d",tag,sid,q);
      #1; accepted_cycle=cycle;
      for(integer m=0;m<R;m=m+1) for(integer n=0;n<C;n=n+1)
        expected[m][n] += (avec(m,kglobal)-17)*(bval(n,kglobal)+3);
    end
  endtask
  task automatic finish_input;
    begin @(negedge clk); mac_valid=0; end
  endtask
  task automatic wait_commits(input integer count);
    integer timeout; begin
      timeout=0; while(committed_count!=count && timeout<40) begin tick(); timeout=timeout+1; end
      if(committed_count!=count) $fatal(1,"commit timeout got=%0d wanted=%0d",committed_count,count);
    end
  endtask
  task automatic consume_nonfinal(input [31:0] tag,input integer sid);
    integer j; begin
      wait_commits(req_kv);
      if(!rsp_valid || rsp_tag!=tag || rsp_slice!=sid || rsp_last)
        $fatal(1,"nonfinal response mismatch tag=%h slice=%0d",rsp_tag,rsp_slice);
      repeat(3) begin
        tick(); if(!rsp_valid || rsp_tag!=tag || rsp_slice!=sid || rsp_last)
          $fatal(1,"response changed during backpressure");
      end
      rsp_ready=1; tick(); rsp_ready=0;
    end
  endtask
  task automatic consume_final(input [31:0] tag);
    integer idx,timeout; begin
      wait_commits(req_kv); idx=0; timeout=0;
      // Hold the first result under backpressure and check payload stability.
      while(!result_valid && timeout<30) begin tick(); timeout=timeout+1; end
      if(!result_valid) $fatal(1,"first result timeout");
      repeat(3) begin
        tick(); if(!result_valid || result_tag!=tag || result_row!=0 || result_col!=0 ||
          $signed(result_value)!==expected[0][0] || result_last)
          $fatal(1,"result payload changed under backpressure tag=%h/%h row=%0d col=%0d value=%0d/%0d last=%b valid=%b",
            result_tag,tag,result_row,result_col,$signed(result_value),expected[0][0],result_last,result_valid);
      end
      result_ready=1;
      while(idx<R*C && timeout<100) begin
        if(result_valid) begin
          if(result_tag!=tag || result_row!=idx/C || result_col!=idx%C ||
             $signed(result_value)!==expected[idx/C][idx%C] || result_last!=(idx==R*C-1))
            $fatal(1,"oracle mismatch tag=%h idx=%0d got=%0d expected=%0d",
              tag,idx,$signed(result_value),expected[idx/C][idx%C]);
          checks=checks+1; idx=idx+1; @(posedge clk); #1;
        end else begin tick(); timeout=timeout+1; end
      end
      result_ready=0;
      if(idx!=R*C) $fatal(1,"result timeout count=%0d",idx);
      if(!rsp_valid || rsp_tag!=tag || !rsp_last) $fatal(1,"final response absent");
      rsp_ready=1; tick(); rsp_ready=0;
      if(!quiescent || fault) $fatal(1,"completion state fault=%b quiet=%b",fault,quiescent);
    end
  endtask
  task automatic clear_expected; begin
    for(integer m=0;m<R;m=m+1) for(integer n=0;n<C;n=n+1) expected[m][n]=0;
  end endtask
  task automatic run_single(input integer klen,input [31:0] tag);
    integer accepted; begin
      clear_expected(); start_slice(tag,0,0,klen,1);
      for(integer q=0;q<klen;q=q+1) send_vec(tag,0,q,q,accepted);
      finish_input(); consume_final(tag);
      $display("PASS oracle K=%0d tag=%h",klen,tag);
    end
  endtask

  integer ac,e,idx;
  reg [R*C*32-1:0] acc_before;
  initial begin
    reset_dut();
    run_single(1,32'h71000001);
    reset_dut(); run_single(63,32'h7100003f);
    reset_dut(); run_single(64,32'h71000040);
    reset_dut(); clear_expected();
    start_slice(32'h71000041,0,0,64,0);
    for(integer q=0;q<64;q=q+1) send_vec(32'h71000041,0,q,q,ac);
    finish_input(); consume_nonfinal(32'h71000041,0);
    start_slice(32'h71000041,1,64,1,1);
    send_vec(32'h71000041,1,0,64,ac); finish_input(); consume_final(32'h71000041);
    $display("PASS oracle K=65 split 64+1");

    // Cancel on the far-corner contribution edge; every physical PE must hold.
    reset_dut(); clear_expected(); start_slice(32'h72000001,0,0,2,1);
    send_vec(32'h72000001,0,0,0,ac); finish_input(); e=ac;
    while(cycle<e+D-1) tick();
    @(negedge clk); acc_before=dut.acc_values; cancel=1;
    @(posedge clk); #1;
    if(dut.acc_values!==acc_before) $fatal(1,"cancel edge changed physical PE accumulators before=%h after=%h",acc_before,dut.acc_values);
    cancel=0;
    if(result_valid || rsp_valid || fault || !quiescent) $fatal(1,"cancel terminal behavior mismatch");
    // Fresh identity may begin immediately after synchronous cancel.
    clear_expected();
    @(negedge clk); req_tag=32'h72f00002; req_slice=0; req_k0=0; req_kv=1; req_last=1; req=1;
    @(posedge clk); if(!req_ready) $fatal(1,"fresh tag not accepted after cancel");
    #1; @(negedge clk); req=0;
    send_vec(32'h72f00002,0,0,0,ac); finish_input(); consume_final(32'h72f00002);
    $display("PASS cancel edge all-PE hold and immediate fresh tag");

    // Wrong q arrives on a due-commit edge and must suppress every PE update.
    reset_dut(); clear_expected(); start_slice(32'h73000001,0,0,2,1);
    send_vec(32'h73000001,0,0,0,ac); finish_input(); e=ac;
    while(cycle<e+D-1) tick();
    @(negedge clk); mac_tag=32'h73000001; mac_slice=0; mac_q=7; mac_valid=1;
    acc_before=dut.acc_values; @(posedge clk); #1; mac_valid=0;
    if(dut.acc_values!==acc_before) $fatal(1,"bad-MAC due edge changed physical PEs before=%h after=%h",acc_before,dut.acc_values);
    if(!fault || result_valid || rsp_valid || !quiescent) $fatal(1,"bad-MAC did not flush/fault");
    $display("PASS bad MAC due edge all-PE hold and fault flush");

    // Fault is sticky until reset; reset then permits an unrelated fresh tag.
    reset_dut(); clear_expected(); start_slice(32'h73f00002,0,0,1,1);
    send_vec(32'h73f00002,0,0,0,ac); finish_input(); consume_final(32'h73f00002);
    $display("PASS reset recovery after fault; oracle_results=%0d",checks);
    $finish;
  end
  initial #2000000 $fatal(1,"watchdog cycle=%0d",cycle);
endmodule
`default_nettype wire
