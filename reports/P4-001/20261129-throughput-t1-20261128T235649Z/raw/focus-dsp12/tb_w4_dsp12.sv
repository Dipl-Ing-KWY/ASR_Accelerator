`timescale 1ns/1ps
`default_nettype none
// T1 W4 candidate fixture: 16x32 physical array, 4x8 accumulator banks.
module tb_m8_t1_w4_bank;
  localparam integer R=16,C=32,D=3;
  reg clk=0; always #5 clk=~clk;
  integer cycle=0; always @(posedge clk) cycle<=cycle+1;
  reg rst=1,cancel=0,req=0,req_last=1;
  reg [31:0] req_tag=0; reg [15:0] req_slice=0,req_kv=0; reg [31:0] req_k0=0;
  wire req_ready;
  reg mac_valid=0; reg [31:0] mac_tag=0; reg [15:0] mac_slice=0,mac_q=0;
  reg [127:0] mac_a=0; reg [255:0] mac_b=0;
  wire mac_ready,result_valid; reg result_ready=0;
  wire [31:0] result_tag; wire [15:0] result_row,result_col;
  wire signed [31:0] result_value; wire result_last;
  wire rsp_valid; reg rsp_ready=0;
  wire [31:0] rsp_tag; wire [15:0] rsp_slice; wire rsp_last;
  wire fault,quiescent; wire [15:0] accepted_count,committed_count;
  integer checks=0,m_it=0,n_it=0,gold=0,oracle_q=0,a_oracle=0,w_oracle=0;

  compute_engine_top #(.M_ROWS(R),.N_COLS(C),.MAX_SLICE_K(64),.MAX_TOTAL_K(4096),
    .ACC_WIDTH(32),.DSP_ROWS(12),.WEIGHT_MODE(2),.W4_EXTRA_PIPELINE(1'b1),
    .W4_TILE_PIPELINE(1'b1),.W4_CTRL_BANK_ROWS(4),.W4_CTRL_BANK_COLS(8)) dut (
    .clk_compute(clk),.rst_compute(rst),.cancel(cancel),
    .tile_req_valid(req),.tile_req_ready(req_ready),.tile_req_tag(req_tag),
    .tile_req_slice_id(req_slice),.tile_req_first_k(req_slice==0),.tile_req_last_k(req_last),
    .tile_req_m_valid(req_m),.tile_req_n_valid(req_n),.tile_req_k_valid(req_kv),
    .tile_req_k0(req_k0),.tile_req_batch(32'd0),.tile_req_m0(32'd0),.tile_req_n0(32'd0),
    .tile_req_arith_cfg(32'd0),.tile_req_a_signed(1'b0),.tile_req_b_signed(1'b1),
    .tile_req_za(8'd17),.tile_req_zb(8'd0),
    .mac_valid(mac_valid),.mac_ready(mac_ready),.mac_tag(mac_tag),.mac_slice_id(mac_slice),
    .mac_q(mac_q),.mac_a(mac_a),.mac_b(mac_b),
    .result_valid(result_valid),.result_ready(result_ready),.result_tag(result_tag),
    .result_row(result_row),.result_col(result_col),.result_value(result_value),.result_last(result_last),
    .slice_rsp_valid(rsp_valid),.slice_rsp_ready(rsp_ready),.slice_rsp_tag(rsp_tag),
    .slice_rsp_slice_id(rsp_slice),.slice_rsp_last_k(rsp_last),.fault(fault),.quiescent(quiescent),
    .accepted_count(accepted_count),.committed_count(committed_count));
  reg [15:0] req_m=16'd5,req_n=16'd9;

  function automatic integer avec(input integer m,input integer k);
    avec=(m*37+k*23+193)%256;
  endfunction
  function automatic integer wval(input integer n,input integer k);
    integer x; begin x=(n*11+k*5+3)%16; wval=(x>=8)?x-16:x; end
  endfunction
  function automatic [7:0] wbyte(input integer n,input integer k);
    integer x; begin x=wval(n,k); wbyte={ {4{x[3]}},x[3:0]}; end
  endfunction
  task calc_oracle(input integer m,input integer n,input integer total_k);
    begin
      gold=0;
      for(oracle_q=0;oracle_q<total_k;oracle_q=oracle_q+1) begin
        a_oracle=(m*37+oracle_q*23+193)%256;
        w_oracle=(n*11+oracle_q*5+3)%16;
        if(w_oracle>=8) w_oracle=w_oracle-16;
        gold=gold+(a_oracle-17)*w_oracle;
      end
    end
  endtask
  task automatic tick; begin @(posedge clk); #1; end endtask
  task automatic reset_dut; begin
    @(negedge clk); rst=1; cancel=0; req=0; mac_valid=0; result_ready=0; rsp_ready=0;
    repeat(2) tick(); @(negedge clk); rst=0; tick();
    if(fault || !quiescent) $fatal(1,"reset failed to idle");
  end endtask
  task automatic start_slice(input [31:0] tag,input integer sid,input integer k0,
      input integer kv,input bit last,input integer mv,input integer nv);
    integer timeout; begin
      @(negedge clk); req_tag=tag; req_slice=sid; req_k0=k0; req_kv=kv;
      req_last=last; req_m=mv; req_n=nv; req=1; timeout=0;
      while(timeout<6) begin
        @(posedge clk);
        if(req_ready) begin #1; @(negedge clk); req=0; timeout=6; end
        else begin #1; timeout=timeout+1; end
      end
      if(req || !mac_ready) $fatal(1,"prechecked request failed tag=%h slice=%0d",tag,sid);
    end
  endtask
  task automatic drive_vec(input [31:0] tag,input integer sid,input integer q,input integer kg,
      input integer mv,input integer nv,output integer accepted_at);
    begin
      mac_tag=tag; mac_slice=sid; mac_q=q;
      for(m_it=0;m_it<R;m_it=m_it+1) mac_a[m_it*8 +: 8]=avec(m_it,kg);
      for(n_it=0;n_it<C;n_it=n_it+1) mac_b[n_it*8 +: 8]=wbyte(n_it,kg);
      mac_valid=1; @(posedge clk); if(!mac_ready) $fatal(1,"MAC rejected tag=%h sid=%0d q=%0d",tag,sid,q);
      #1; accepted_at=cycle;
    end
  endtask
  task automatic stop_vec; begin @(negedge clk); mac_valid=0; end endtask
  task automatic wait_count(input integer k); integer timeout; begin
    timeout=0; while(committed_count!=k && timeout<30) begin tick(); timeout=timeout+1; end
    if(committed_count!=k) $fatal(1,"commit count timeout got=%0d want=%0d",committed_count,k);
  end endtask
  task automatic drain_nonfinal(input [31:0] tag,input integer sid,input integer k);
    begin
      wait_count(k);
      if(!rsp_valid || rsp_tag!=tag || rsp_slice!=sid || rsp_last) $fatal(1,"slice response mismatch");
      repeat(3) begin tick(); if(!rsp_valid || rsp_tag!=tag || rsp_slice!=sid || rsp_last)
        $fatal(1,"slice response unstable under stall"); end
      rsp_ready=1; tick(); rsp_ready=0;
    end
  endtask
  task automatic drain_final(input [31:0] tag,input integer mv,input integer nv,input integer k,input integer total_k);
    integer idx,timeout; begin
      wait_count(k); idx=0; timeout=0;
      while(!result_valid && timeout<30) begin tick(); timeout=timeout+1; end
      if(!result_valid) $fatal(1,"first result timeout");
      calc_oracle(0,0,total_k);
      repeat(3) begin tick(); if(!result_valid || result_tag!=tag || result_row!=0 || result_col!=0 ||
        $signed(result_value)!==gold || result_last!=(mv==1 && nv==1))
        $fatal(1,"result unstable tag=%h value=%0d expected=%0d",result_tag,$signed(result_value),gold); end
      result_ready=1;
      while(idx<mv*nv && timeout<2000) begin
        if(result_valid) begin
          calc_oracle(idx/nv,idx%nv,total_k);
          if(result_tag!=tag || result_row!=idx/nv || result_col!=idx%nv ||
             $signed(result_value)!==gold || result_last!=(idx==mv*nv-1))
            $fatal(1,"W4 oracle mismatch tag=%h index=%0d value=%0d expected=%0d",tag,idx,$signed(result_value),gold);
          checks=checks+1; idx=idx+1; @(posedge clk); #1;
        end else begin tick(); timeout=timeout+1; end
      end
      result_ready=0; if(idx!=mv*nv) $fatal(1,"result count %0d/%0d",idx,mv*nv);
      if(!rsp_valid || rsp_tag!=tag || !rsp_last) $fatal(1,"last response absent");
      rsp_ready=1; tick(); rsp_ready=0;
      if(fault || !quiescent) $fatal(1,"final state fault=%b quiet=%b",fault,quiescent);
    end
  endtask
  task automatic run_single(input integer k,input [31:0] tag,input integer mv,input integer nv);
    integer ac; begin
      start_slice(tag,0,0,k,1,mv,nv);
      for(integer q=0;q<k;q=q+1) drive_vec(tag,0,q,q,mv,nv,ac);
      stop_vec(); drain_final(tag,mv,nv,k,k);
      $display("PASS W4 oracle K=%0d extent=%0dx%0d",k,mv,nv);
    end
  endtask
  task automatic arm_first_vector(input [31:0] tag,output integer e,input integer k);
    integer ac; begin
      start_slice(tag,0,0,k,1,5,9);
      drive_vec(tag,0,0,0,5,9,ac); stop_vec(); e=ac;
      while(cycle<e+D-1) tick();
    end
  endtask
  task automatic assert_all_pe_held(input [31:0] before_acc,input [255:0] label);
    begin
      if(dut.acc_values!==before_acc) $fatal(1,"W4 all-PE hold failed %0s",label);
      if(!fault || result_valid || rsp_valid || !quiescent) $fatal(1,"W4 flush/fault terminal mismatch %0s",label);
    end
  endtask

  integer ac,e; reg [R*C*32-1:0] acc_before;
  initial begin
    reset_dut(); run_single(1,32'h81000001,16,32); // all 16 x 4x8 banks exercised
    reset_dut(); run_single(63,32'h8100003f,5,9);
    reset_dut(); run_single(64,32'h81000040,5,9);
    reset_dut();
    start_slice(32'h81000041,0,0,64,0,5,9);
    for(integer q=0;q<64;q=q+1) drive_vec(32'h81000041,0,q,q,5,9,ac);
    stop_vec(); drain_nonfinal(32'h81000041,0,64);
    start_slice(32'h81000041,1,64,1,1,5,9);
    drive_vec(32'h81000041,1,0,64,5,9,ac); stop_vec(); drain_final(32'h81000041,5,9,1,65);
    $display("PASS W4 oracle K=65 split 64+1");

    // cancel at E+3, simultaneous with the oldest W4 contribution due edge
    reset_dut(); arm_first_vector(32'h82000001,e,2);
    @(negedge clk); acc_before=dut.acc_values; cancel=1; @(posedge clk); #1;
    if(dut.acc_values!==acc_before) $fatal(1,"cancel due edge altered W4 physical accumulators");
    cancel=0; if(fault || result_valid || rsp_valid || !quiescent) $fatal(1,"cancel flush invalid");
    start_slice(32'h82f00002,0,0,1,1,5,9);
    drive_vec(32'h82f00002,0,0,0,5,9,ac); stop_vec(); drain_final(32'h82f00002,5,9,1,1);
    $display("PASS W4 due cancel all-PE hold and fresh tag");

    // A separate high-bit/tag/slice/lane fault is injected at the same due edge.
    reset_dut(); arm_first_vector(32'h83000001,e,2);
    @(negedge clk); acc_before=dut.acc_values; mac_tag=32'h83000101; mac_slice=0; mac_q=1; mac_valid=1;
    @(posedge clk); #1; mac_valid=0; assert_all_pe_held(acc_before,"tag high bits");
    $display("PASS W4 due-edge tag high-bit fault");
    reset_dut(); arm_first_vector(32'h84000001,e,2);
    @(negedge clk); acc_before=dut.acc_values; mac_tag=32'h84000001; mac_slice=16'h0100; mac_q=1; mac_valid=1;
    @(posedge clk); #1; mac_valid=0; assert_all_pe_held(acc_before,"slice high bits");
    $display("PASS W4 due-edge slice high-bit fault");
    reset_dut(); arm_first_vector(32'h85000001,e,2);
    @(negedge clk); acc_before=dut.acc_values; mac_tag=32'h85000001; mac_slice=0; mac_q=16'h0100; mac_valid=1;
    @(posedge clk); #1; mac_valid=0; assert_all_pe_held(acc_before,"q high bits");
    $display("PASS W4 due-edge q high-bit fault");
    reset_dut(); arm_first_vector(32'h86000001,e,2);
    @(negedge clk); acc_before=dut.acc_values; mac_tag=32'h86000001; mac_slice=0; mac_q=1; mac_b[7:0]=8'h08; mac_valid=1;
    @(posedge clk); #1; mac_valid=0; assert_all_pe_held(acc_before,"W4 lane sign extension");
    $display("PASS W4 due-edge malformed nibble lane fault");

    reset_dut(); run_single(1,32'h87f00002,5,9);
    $display("PASS W4 reset recovery after due-edge faults; checked_results=%0d",checks);
    $finish;
  end
  initial #50000000 $fatal(1,"watchdog cycle=%0d",cycle);
endmodule
`default_nettype wire
