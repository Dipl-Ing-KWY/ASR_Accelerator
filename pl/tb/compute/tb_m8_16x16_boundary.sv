`timescale 1ns/1ps
module tb_m8_16x16_boundary;
  parameter DSP_ROWS=12;
  reg clk=0;
  always #5 clk=~clk;
  reg rst=1, cancel=0;
  reg req_valid=0, mac_valid=0, result_ready=0, rsp_ready=0;
  wire req_ready, mac_ready, result_valid, rsp_valid, fault, quiescent;
  reg [31:0] req_tag=0, req_k0=0, req_m0=0, req_n0=0, req_batch=0, req_cfg=0;
  reg [15:0] req_sid=0, req_mv=1, req_nv=1, req_kv=1;
  reg req_first=1, req_last=1, req_as=0, req_bs=1;
  reg [7:0] req_za=0, req_zb=0;
  reg [31:0] mac_tag=0;
  reg [15:0] mac_sid=0, mac_q=0;
  reg [127:0] mac_a=0, mac_b=0;
  wire [31:0] result_tag, rsp_tag;
  wire [15:0] result_row, result_col, rsp_sid;
  wire signed [31:0] result_value;
  wire result_last, rsp_last;
  wire [15:0] accepted_count, committed_count;
  compute_engine_top #(.M_ROWS(16), .N_COLS(16), .MAX_SLICE_K(64),
    .MAX_TOTAL_K(4096), .ACC_WIDTH(32), .DSP_ROWS(DSP_ROWS)) dut (
    .clk_compute(clk), .rst_compute(rst), .cancel(cancel),
    .tile_req_valid(req_valid), .tile_req_ready(req_ready),
    .tile_req_tag(req_tag), .tile_req_slice_id(req_sid),
    .tile_req_first_k(req_first), .tile_req_last_k(req_last),
    .tile_req_m_valid(req_mv), .tile_req_n_valid(req_nv), .tile_req_k_valid(req_kv),
    .tile_req_k0(req_k0), .tile_req_batch(req_batch), .tile_req_m0(req_m0),
    .tile_req_n0(req_n0), .tile_req_arith_cfg(req_cfg), .tile_req_a_signed(req_as),
    .tile_req_b_signed(req_bs), .tile_req_za(req_za), .tile_req_zb(req_zb),
    .mac_valid(mac_valid), .mac_ready(mac_ready), .mac_tag(mac_tag),
    .mac_slice_id(mac_sid), .mac_q(mac_q), .mac_a(mac_a), .mac_b(mac_b),
    .result_valid(result_valid), .result_ready(result_ready), .result_tag(result_tag),
    .result_row(result_row), .result_col(result_col), .result_value(result_value),
    .result_last(result_last), .slice_rsp_valid(rsp_valid), .slice_rsp_ready(rsp_ready),
    .slice_rsp_tag(rsp_tag), .slice_rsp_slice_id(rsp_sid),
    .slice_rsp_last_k(rsp_last), .fault(fault), .quiescent(quiescent),
    .accepted_count(accepted_count), .committed_count(committed_count));

  integer gold[0:16*16-1];
  integer r,c,q,cycles,seen,ai,bi,val;
  reg [96:0] held_result;
  reg held_valid=0;
  task tick; begin @(posedge clk); #1; end endtask
  task request_tile(input integer tag, input integer mv, input integer nv,
                    input integer kv, input integer za);
    begin
      @(negedge clk);
      req_tag=tag; req_sid=0; req_first=1; req_last=1; req_k0=0;
      req_mv=mv; req_nv=nv; req_kv=kv; req_za=za; req_zb=0;
      req_as=0; req_bs=1; req_cfg=0; req_valid=1;
      cycles=0;
      do begin @(posedge clk); cycles=cycles+1; if(cycles>50) $fatal(1,"request timeout"); end while(!req_ready);
      @(negedge clk); req_valid=0;
    end
  endtask
  task send_vec(input integer tag, input integer qidx,
                input integer active_rows, input integer active_cols,
                input integer a_bias, input integer b_bias);
    reg [127:0] av,bv;
    integer rr,cc,aa,bb;
    begin
      av=0; bv=0;
      for(rr=0;rr<16;rr=rr+1) begin
        aa=(rr*13+qidx*17+a_bias)&255;
        av[rr*8 +: 8]=aa[7:0];
      end
      for(cc=0;cc<16;cc=cc+1) begin
        bb=((cc*7+qidx*11+b_bias)%101)-50;
        bv[cc*8 +: 8]=bb[7:0];
      end
      @(negedge clk); mac_tag=tag; mac_sid=0; mac_q=qidx; mac_a=av; mac_b=bv; mac_valid=1;
      cycles=0;
      do begin @(posedge clk); cycles=cycles+1; if(cycles>50) $fatal(1,"mac timeout"); end while(!mac_ready);
      @(negedge clk); mac_valid=0;
      $display("VECTOR q=%0d A0=%0d B0=%0d Za=%0d",qidx,av[7:0],$signed(bv[7:0]),req_za);
      if(qidx==0) begin
        for(rr=0;rr<active_rows;rr=rr+1) for(cc=0;cc<active_cols;cc=cc+1) begin
          aa=(rr*13+qidx*17+a_bias)&255;
          bb=((cc*7+qidx*11+b_bias)%101)-50;
          gold[rr*active_cols+cc]=0;
        end
      end
      for(rr=0;rr<active_rows;rr=rr+1) for(cc=0;cc<active_cols;cc=cc+1) begin
        aa=(rr*13+qidx*17+a_bias)&255;
        bb=((cc*7+qidx*11+b_bias)%101)-50;
        gold[rr*active_cols+cc]=gold[rr*active_cols+cc]+(aa-req_za)*bb;
      end
    end
  endtask
  task drain_results(input integer tag, input integer mv, input integer nv);
    integer rr,cc,idx;
    begin
      seen=0; cycles=0; result_ready=0; held_valid=0;
      while(seen<mv*nv) begin
        @(negedge clk);
        if(cycles==0) begin
          cycles=cycles+1;
        end else if(cycles<3) cycles=cycles+1;
        else result_ready=1;
        // Observe valid/payload at the acceptance edge before the DUT's NBA
        // update advances the row/column cursor.
        @(posedge clk);
        if(result_valid && !result_ready) begin
          if(held_valid && {result_tag,result_row,result_col,result_value,result_last}!==held_result)
            $fatal(1,"tail result payload changed under backpressure");
          held_result={result_tag,result_row,result_col,result_value,result_last};
          held_valid=1;
        end
        if(result_valid && result_ready) begin
          rr=seen/nv; cc=seen%nv; idx=rr*nv+cc;
          if(result_tag!==tag || result_row!==rr || result_col!==cc ||
             $signed(result_value)!==gold[idx] || result_last!==(seen==mv*nv-1))
            $fatal(1,"tail result mismatch idx=%0d row=%0d col=%0d got=%0d expected=%0d",seen,result_row,result_col,$signed(result_value),gold[idx]);
          seen=seen+1;
          held_valid=0;
        end
        cycles=cycles+1; if(cycles>3000) $fatal(1,"result timeout");
      end
      @(negedge clk); result_ready=0;
    end
  endtask
  initial begin
    repeat(3) tick; @(negedge clk); rst=0; repeat(3) tick;
    if(!quiescent || fault) $fatal(1,"reset failed");
    // U8 activations with nonzero Za, S8 weights, 13x11 valid tail, K=3.
    request_tile(32'h16001601,13,11,3,97);
    for(q=0;q<3;q=q+1) send_vec(32'h16001601,q,13,11,23,5);
    if(accepted_count!=3 || committed_count!=3) begin
      while(committed_count!=3) tick;
    end
    repeat(3) begin
      tick;
      if(!result_valid || rsp_valid) $fatal(1,"expected stalled tail output");
    end
    drain_results(32'h16001601,13,11);
    repeat(3) tick;
    if(!rsp_valid || rsp_tag!=32'h16001601 || rsp_sid!=0 || !rsp_last)
      $fatal(1,"tail response identity");
    @(negedge clk); rsp_ready=1; tick; @(negedge clk); rsp_ready=0;

    // Cancel after accepting one vector; no old result or response may survive.
    request_tile(32'h16001602,16,16,4,0);
    send_vec(32'h16001602,0,16,16,7,3);
    @(negedge clk); cancel=1; tick; @(negedge clk); cancel=0;
    repeat(40) begin tick; if(result_valid || rsp_valid) $fatal(1,"cancel leaked output"); end
    if(!quiescent || fault) $fatal(1,"cancel did not quiesce");

    // A new 1x1 work after cancel proves the accumulator and identity reset.
    request_tile(32'h16001603,1,1,1,1);
    send_vec(32'h16001603,0,1,1,9,1);
    wait(result_valid); #1;
    if(result_tag!=32'h16001603 || result_row!=0 || result_col!=0 ||
       $signed(result_value)!==(((9-1)*(-49))) || !result_last)
      $fatal(1,"post-cancel 1x1 mismatch got=%0d",$signed(result_value));
    result_ready=1; tick; @(negedge clk); result_ready=0;
    wait(rsp_valid); #1;
    if(rsp_tag!=32'h16001603 || rsp_sid!=0 || !rsp_last) $fatal(1,"post-cancel response");
    rsp_ready=1; tick;
    $display("PASS m8 16x16 tail=13x11 K=3 cancel=flush post_cancel=1x1 DSP_ROWS=%0d",DSP_ROWS);
    $finish;
  end
  initial begin #1000000; $fatal(1,"boundary timeout"); end
endmodule
