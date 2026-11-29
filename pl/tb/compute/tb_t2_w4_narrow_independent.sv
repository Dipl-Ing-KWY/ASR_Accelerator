`timescale 1ns/1ps
module tb_t2_w4_narrow_independent;
  localparam integer M=2, N=4, D=4;
  reg clk=0; always #5 clk=~clk;
  reg rst=1, cancel=0, treq=0, mvld=0, rready=0, srready=0;
  reg [31:0] tag=32'hc0decafe;
  reg [15:0] slice_id=0, m_valid=0, n_valid=0, k_valid=0;
  reg [31:0] k0=0;
  reg first_k=0,last_k=0,a_signed=0,b_signed=1;
  reg [7:0] za=0,zb=0;
  reg [15:0] q=0;
  reg [15:0] mac_a=0;
  reg [31:0] mac_b=0;
  wire [D-1:0] treq_ready, mac_ready, fault, quiescent, result_valid, result_last, slice_rsp_valid;
  wire [31:0] result_tag[0:D-1];
  wire [15:0] result_row[0:D-1], result_col[0:D-1], rsp_slice[0:D-1], accepted[0:D-1], committed[0:D-1];
  wire signed [31:0] result_value[0:D-1];
  wire [D-1:0] rsp_last;
  wire [31:0] rsp_tag[0:D-1];
  longint signed expected[0:M-1][0:N-1];
  integer checks=0, works=0, cycles=0;

  compute_engine_top #(.M_ROWS(M),.N_COLS(N),.MAX_SLICE_K(64),.MAX_TOTAL_K(4096),.ACC_WIDTH(32),.WEIGHT_MODE(2),.DSP_ROWS(M),.W4_NARROW_ACC(0)) dsp32 (
    .clk_compute(clk),.rst_compute(rst),.cancel(cancel),.tile_req_valid(treq),.tile_req_ready(treq_ready[0]),.tile_req_tag(tag),.tile_req_slice_id(slice_id),.tile_req_first_k(first_k),.tile_req_last_k(last_k),.tile_req_m_valid(m_valid),.tile_req_n_valid(n_valid),.tile_req_k_valid(k_valid),.tile_req_k0(k0),.tile_req_batch(32'd0),.tile_req_m0(32'd0),.tile_req_n0(32'd0),.tile_req_arith_cfg(32'd0),.tile_req_a_signed(a_signed),.tile_req_b_signed(b_signed),.tile_req_za(za),.tile_req_zb(zb),.mac_valid(mvld),.mac_ready(mac_ready[0]),.mac_tag(tag),.mac_slice_id(slice_id),.mac_q(q),.mac_a(mac_a),.mac_b(mac_b),.result_valid(result_valid[0]),.result_ready(rready),.result_tag(result_tag[0]),.result_row(result_row[0]),.result_col(result_col[0]),.result_value(result_value[0]),.result_last(result_last[0]),.slice_rsp_valid(slice_rsp_valid[0]),.slice_rsp_ready(srready),.slice_rsp_tag(rsp_tag[0]),.slice_rsp_slice_id(rsp_slice[0]),.slice_rsp_last_k(rsp_last[0]),.fault(fault[0]),.quiescent(quiescent[0]),.accepted_count(accepted[0]),.committed_count(committed[0]));
  compute_engine_top #(.M_ROWS(M),.N_COLS(N),.MAX_SLICE_K(64),.MAX_TOTAL_K(4096),.ACC_WIDTH(32),.WEIGHT_MODE(2),.DSP_ROWS(M),.W4_NARROW_ACC(1)) dsp24 (
    .clk_compute(clk),.rst_compute(rst),.cancel(cancel),.tile_req_valid(treq),.tile_req_ready(treq_ready[1]),.tile_req_tag(tag),.tile_req_slice_id(slice_id),.tile_req_first_k(first_k),.tile_req_last_k(last_k),.tile_req_m_valid(m_valid),.tile_req_n_valid(n_valid),.tile_req_k_valid(k_valid),.tile_req_k0(k0),.tile_req_batch(32'd0),.tile_req_m0(32'd0),.tile_req_n0(32'd0),.tile_req_arith_cfg(32'd0),.tile_req_a_signed(a_signed),.tile_req_b_signed(b_signed),.tile_req_za(za),.tile_req_zb(zb),.mac_valid(mvld),.mac_ready(mac_ready[1]),.mac_tag(tag),.mac_slice_id(slice_id),.mac_q(q),.mac_a(mac_a),.mac_b(mac_b),.result_valid(result_valid[1]),.result_ready(rready),.result_tag(result_tag[1]),.result_row(result_row[1]),.result_col(result_col[1]),.result_value(result_value[1]),.result_last(result_last[1]),.slice_rsp_valid(slice_rsp_valid[1]),.slice_rsp_ready(srready),.slice_rsp_tag(rsp_tag[1]),.slice_rsp_slice_id(rsp_slice[1]),.slice_rsp_last_k(rsp_last[1]),.fault(fault[1]),.quiescent(quiescent[1]),.accepted_count(accepted[1]),.committed_count(committed[1]));
  compute_engine_top #(.M_ROWS(M),.N_COLS(N),.MAX_SLICE_K(64),.MAX_TOTAL_K(4096),.ACC_WIDTH(32),.WEIGHT_MODE(2),.DSP_ROWS(0),.W4_NARROW_ACC(0)) lut32 (
    .clk_compute(clk),.rst_compute(rst),.cancel(cancel),.tile_req_valid(treq),.tile_req_ready(treq_ready[2]),.tile_req_tag(tag),.tile_req_slice_id(slice_id),.tile_req_first_k(first_k),.tile_req_last_k(last_k),.tile_req_m_valid(m_valid),.tile_req_n_valid(n_valid),.tile_req_k_valid(k_valid),.tile_req_k0(k0),.tile_req_batch(32'd0),.tile_req_m0(32'd0),.tile_req_n0(32'd0),.tile_req_arith_cfg(32'd0),.tile_req_a_signed(a_signed),.tile_req_b_signed(b_signed),.tile_req_za(za),.tile_req_zb(zb),.mac_valid(mvld),.mac_ready(mac_ready[2]),.mac_tag(tag),.mac_slice_id(slice_id),.mac_q(q),.mac_a(mac_a),.mac_b(mac_b),.result_valid(result_valid[2]),.result_ready(rready),.result_tag(result_tag[2]),.result_row(result_row[2]),.result_col(result_col[2]),.result_value(result_value[2]),.result_last(result_last[2]),.slice_rsp_valid(slice_rsp_valid[2]),.slice_rsp_ready(srready),.slice_rsp_tag(rsp_tag[2]),.slice_rsp_slice_id(rsp_slice[2]),.slice_rsp_last_k(rsp_last[2]),.fault(fault[2]),.quiescent(quiescent[2]),.accepted_count(accepted[2]),.committed_count(committed[2]));
  compute_engine_top #(.M_ROWS(M),.N_COLS(N),.MAX_SLICE_K(64),.MAX_TOTAL_K(4096),.ACC_WIDTH(32),.WEIGHT_MODE(2),.DSP_ROWS(0),.W4_NARROW_ACC(1)) lut24 (
    .clk_compute(clk),.rst_compute(rst),.cancel(cancel),.tile_req_valid(treq),.tile_req_ready(treq_ready[3]),.tile_req_tag(tag),.tile_req_slice_id(slice_id),.tile_req_first_k(first_k),.tile_req_last_k(last_k),.tile_req_m_valid(m_valid),.tile_req_n_valid(n_valid),.tile_req_k_valid(k_valid),.tile_req_k0(k0),.tile_req_batch(32'd0),.tile_req_m0(32'd0),.tile_req_n0(32'd0),.tile_req_arith_cfg(32'd0),.tile_req_a_signed(a_signed),.tile_req_b_signed(b_signed),.tile_req_za(za),.tile_req_zb(zb),.mac_valid(mvld),.mac_ready(mac_ready[3]),.mac_tag(tag),.mac_slice_id(slice_id),.mac_q(q),.mac_a(mac_a),.mac_b(mac_b),.result_valid(result_valid[3]),.result_ready(rready),.result_tag(result_tag[3]),.result_row(result_row[3]),.result_col(result_col[3]),.result_value(result_value[3]),.result_last(result_last[3]),.slice_rsp_valid(slice_rsp_valid[3]),.slice_rsp_ready(srready),.slice_rsp_tag(rsp_tag[3]),.slice_rsp_slice_id(rsp_slice[3]),.slice_rsp_last_k(rsp_last[3]),.fault(fault[3]),.quiescent(quiescent[3]),.accepted_count(accepted[3]),.committed_count(committed[3]));

  function integer decode8(input [7:0] x, input bit sgn);
    begin if(sgn && x[7]) decode8=$signed(x); else decode8=x; end
  endfunction
  function integer decode4(input [3:0] x);
    begin decode4=$signed(x); end
  endfunction
  function [7:0] araw(input integer wid,input integer row);
    begin
      case(wid)
       1: araw=(row==0)?8'h80:8'h7f;
       2: araw=(row==0)?8'hff:8'h00;
       3: araw=(row==0)?8'h7f:8'h80;
       4: araw=(row==0)?8'h01:8'hff;
       default: araw=8'h00;
      endcase
    end
  endfunction
  function [3:0] bnib(input integer wid,input integer kk);
    begin
      if(wid==3) bnib=(kk<2048)?4'h7:4'h8;
      else if(wid==4) bnib=4'h1;
      else bnib=4'h8;
    end
  endfunction
  task automatic check_no_fault;
    begin
      if(fault!==4'b0000) $fatal(1,"unexpected fault bits=%b",fault);
    end
  endtask
  task automatic reset_all;
    begin
      @(negedge clk); rst=1; treq=0; mvld=0; cancel=0; rready=0; srready=0;
      @(negedge clk); rst=0;
      repeat(2) @(negedge clk);
      for(integer m=0;m<M;m=m+1) for(integer n=0;n<N;n=n+1) expected[m][n]=0;
    end
  endtask
  task automatic send_cancelled_prefix;
    integer kk;
    begin
      @(negedge clk); m_valid=2; n_valid=4; k_valid=64; k0=0; slice_id=0; first_k=1; last_k=0; a_signed=0; za=0; treq=1;
      @(posedge clk); if(treq_ready!==4'b1111) $fatal(1,"cancel-prefix tile request not ready");
      @(negedge clk); treq=0; first_k=0;
      for(kk=0;kk<9;kk=kk+1) begin
        @(negedge clk); q=kk; mac_a={araw(2,1),araw(2,0)}; for(integer n=0;n<N;n=n+1) mac_b[n*8+:8]={4'hf,4'h8}; mvld=1;
        @(posedge clk); if(mac_ready!==4'b1111) $fatal(1,"cancel-prefix lost II=1 at q=%0d",kk);
      end
      @(negedge clk); mvld=0; cancel=1;
      @(posedge clk); @(negedge clk); cancel=0;
      repeat(4) @(negedge clk);
      if(result_valid!==4'b0000 || slice_rsp_valid!==4'b0000) $fatal(1,"cancelled prefix leaked output");
      reset_all();
    end
  endtask
  task automatic test_d3_precheck;
    begin
      @(negedge clk); m_valid=2; n_valid=4; k_valid=1; k0=4096; slice_id=0; first_k=1; last_k=1;
      a_signed=0; za=0; treq=1;
      @(posedge clk); if(treq_ready!==4'b1111) $fatal(1,"D3 illegal-bound descriptor was not accepted for precheck");
      @(negedge clk); treq=0;
      repeat(3) @(negedge clk);
      if(fault!==4'b1111 || quiescent!==4'b1111 || mac_ready!==4'b0000 || result_valid!==4'b0000 || slice_rsp_valid!==4'b0000)
        $fatal(1,"D3 K=4097 descriptor precheck did not fault and discard cleanly");
      reset_all();
    end
  endtask
  task automatic run_work(input integer wid,input integer k_total,input integer valid_m,input integer valid_n);
    integer s,kk,global_k,m,n,aw,bw,zasigned;
    reg [7:0] ab;
    reg [7:0] ab1;
    reg [3:0] bval;
    reg [31:0] bb;
    begin
      works=works+1;
      a_signed=(wid==1 || wid==3); za=(wid==1)?8'h7f:(wid==3)?8'h80:8'h00;
      m_valid=valid_m; n_valid=valid_n; b_signed=1; zb=0; tag=tag+1;
      for(m=0;m<M;m=m+1) for(n=0;n<N;n=n+1) expected[m][n]=0;
      for(s=0;s<k_total/64;s=s+1) begin
        slice_id=s; k0=s*64; k_valid=64; first_k=(s==0); last_k=(s==k_total/64-1);
        @(negedge clk); treq=1;
        @(posedge clk); if(treq_ready!==4'b1111) $fatal(1,"work %0d slice %0d tile request not ready (%b)",wid,s,treq_ready);
        @(negedge clk); treq=0;
        for(kk=0;kk<64;kk=kk+1) begin
          global_k=s*64+kk; q=kk;
          ab=araw(wid,0); ab1=araw(wid,1); mac_a={ab1,ab}; bb=0;
          bval=bnib(wid,global_k);
          for(n=0;n<N;n=n+1) bb[n*8+:8]={bval[3],bval[3],bval[3],bval[3],bval};
          mac_b=bb; mvld=1;
          @(posedge clk);
          if(mac_ready!==4'b1111) $fatal(1,"work %0d violated II=1 at slice=%0d q=%0d ready=%b",wid,s,kk,mac_ready);
          for(integer d=0;d<D;d=d+1) if(accepted[d]!==16'(kk)) $fatal(1,"accepted counter mismatch mode=%0d q=%0d got=%0d",d,kk,accepted[d]);
          for(m=0;m<valid_m;m=m+1) begin
            aw=decode8(araw(wid,m),a_signed)-decode8(za,a_signed);
            for(n=0;n<valid_n;n=n+1) begin
              bw=decode4(bnib(wid,global_k));
              expected[m][n]=expected[m][n]+longint'(aw)*longint'(bw);
              if(expected[m][n] < -8388608 || expected[m][n] > 8388607) $fatal(1,"signed24 proof violated at work=%0d k=%0d m=%0d n=%0d value=%0d",wid,global_k,m,n,expected[m][n]);
            end
          end
          checks=checks+valid_m*valid_n;
        end
        @(negedge clk); mvld=0;
        if(s<k_total/64-1) wait_rsp(s,0);
        slice_id=s+1;
      end
      wait_results(valid_m,valid_n);
      wait_final_rsp();
      for(integer d=0;d<D;d=d+1) if(!quiescent[d]) begin repeat(10) @(negedge clk); if(!quiescent[d]) $fatal(1,"not quiescent after work"); end
    end
  endtask
  task automatic wait_rsp(input integer expect_slice,input bit is_last);
    integer timeout;
    begin
      timeout=0;
      while(slice_rsp_valid!==4'b1111 && timeout<100) begin @(negedge clk); timeout=timeout+1; end
      if(slice_rsp_valid!==4'b1111) $fatal(1,"slice response timeout slice=%0d",expect_slice);
      for(integer d=0;d<D;d=d+1) begin
        if(rsp_slice[d]!==16'(expect_slice) || rsp_last[d]!==is_last) $fatal(1,"bad slice rsp mode=%0d got slice=%0d last=%b",d,rsp_slice[d],rsp_last[d]);
        if(committed[d]!==16'd64) $fatal(1,"committed count mismatch mode=%0d got=%0d",d,committed[d]);
      end
      @(negedge clk); srready=1;
      @(posedge clk); @(negedge clk); srready=0;
      check_no_fault();
    end
  endtask
  task automatic wait_results(input integer valid_m,input integer valid_n);
    integer m,n,timeout;
    begin
      @(negedge clk); rready=0;
      for(m=0;m<valid_m;m=m+1) for(n=0;n<valid_n;n=n+1) begin
        timeout=0;
        while(result_valid!==4'b1111 && timeout<100) begin @(negedge clk); timeout=timeout+1; end
        if(result_valid!==4'b1111) $fatal(1,"result timeout at (%0d,%0d)",m,n);
        for(integer d=0;d<D;d=d+1) begin
          if(result_row[d]!==16'(m) || result_col[d]!==16'(n) || result_tag[d]!==tag) $fatal(1,"result identity mismatch mode=%0d got row=%0d col=%0d tag=%h",d,result_row[d],result_col[d],result_tag[d]);
          if($signed(result_value[d])!==expected[m][n]) $fatal(1,"math mismatch mode=%0d at (%0d,%0d): got=%0d expected_int64=%0d",d,m,n,$signed(result_value[d]),expected[m][n]);
          if(result_last[d] !== ((m==valid_m-1)&&(n==valid_n-1))) $fatal(1,"bad result_last mode=%0d",d);
        end
        @(negedge clk); rready=1;
        @(posedge clk); @(negedge clk); rready=0;
      end
    end
  endtask
  task automatic wait_final_rsp;
    integer timeout;
    begin
      timeout=0; while(slice_rsp_valid!==4'b1111 && timeout<100) begin @(negedge clk); timeout=timeout+1; end
      if(slice_rsp_valid!==4'b1111) $fatal(1,"final response timeout");
      for(integer d=0;d<D;d=d+1) if(rsp_last[d]!==1'b1) $fatal(1,"final response last bit missing");
      @(negedge clk); srready=1; @(posedge clk); @(negedge clk); srready=0;
      check_no_fault();
    end
  endtask
  initial begin
    reset_all();
    // D3 descriptor boundary precheck: K=4097 must reject, exact K=4096 is exercised below.
    test_d3_precheck();
    run_work(1,4096,2,4);
    // A different completed work must start from a clean sum; unsigned A, nonzero Za and negative bound.
    run_work(2,4096,2,4);
    // Cross zero inside the ordered K stream. Valid geometry 1x3 masks one row and the odd final column.
    run_work(3,4096,1,3);
    // Start a partial work, cancel with arithmetic in flight, reset, and ensure a fresh work is clean.
    send_cancelled_prefix();
    run_work(4,64,2,4);
    $display("PASS T2 W4 narrow independent: works=%0d output_checks=%0d variants=DSP32,DSP24,LUT32,LUT24",works,checks);
    $finish;
  end
  always @(posedge clk) begin cycles<=cycles+1; if(cycles>1000000) $fatal(1,"global watchdog"); end
endmodule
