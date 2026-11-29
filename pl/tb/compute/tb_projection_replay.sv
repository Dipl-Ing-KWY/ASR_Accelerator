`timescale 1ns/1ps
module tb_projection_replay;
 parameter M_ROWS=4, N_COLS=4, MAX_SLICE_K=64, MAX_TOTAL_K=4096, ACC_WIDTH=32, DSP_ROWS=-1, MAC_PIPELINE=0, BROADCAST_OPERANDS=0, WEIGHT_MODE=0, W4_EXTRA_PIPELINE=0, W4_TILE_PIPELINE=0, W4_NARROW_ACC=0;
 localparam ARRAY_DELAY=(BROADCAST_OPERANDS || WEIGHT_MODE!=0) ? 0 : M_ROWS+N_COLS-2;
 localparam COMMIT_DELAY=ARRAY_DELAY+((MAC_PIPELINE || WEIGHT_MODE!=0) ? 2 : 0)+
                         ((WEIGHT_MODE!=0 && W4_EXTRA_PIPELINE) ? 1 : 0);
 reg clk_compute=0;
  always #5 clk_compute=~clk_compute;
 reg rst_compute=1,cancel=0;
 reg steady_mode=0;
 integer total_cycles=0, work_start_cycle=0;
 reg tile_req_valid=0;
  wire tile_req_ready;
  reg [31:0] tile_req_tag=32'h12345678;
  reg [15:0] tile_req_slice_id=0;
  reg tile_req_first_k=1,tile_req_last_k=0;
  reg [15:0] tile_req_m_valid=M_ROWS,tile_req_n_valid=N_COLS,tile_req_k_valid=3;
  reg [31:0] tile_req_k0=0,tile_req_batch=0,tile_req_m0=0,tile_req_n0=0,tile_req_arith_cfg=0;
  reg tile_req_a_signed=0,tile_req_b_signed=0;
  reg [7:0] tile_req_za=0,tile_req_zb=0;
 reg mac_valid=0;
  wire mac_ready;
  reg [31:0] mac_tag=32'h12345678;
  reg [15:0] mac_slice_id=0,mac_q=0;
  reg [8*M_ROWS-1:0] mac_a=0;
  reg [8*N_COLS-1:0] mac_b=0;
 wire result_valid;
  reg result_ready=0;
  wire [31:0] result_tag;
  wire [15:0] result_row,result_col;
  wire signed [ACC_WIDTH-1:0] result_value;
  wire result_last;
 wire slice_rsp_valid;
  reg slice_rsp_ready=0;
  wire [31:0] slice_rsp_tag;
  wire [15:0] slice_rsp_slice_id;
  wire slice_rsp_last_k;
  wire fault,quiescent;
  wire [15:0] accepted_count,committed_count;
 compute_engine_top #(.M_ROWS(M_ROWS),.N_COLS(N_COLS),.MAX_SLICE_K(MAX_SLICE_K),.MAX_TOTAL_K(MAX_TOTAL_K),.ACC_WIDTH(ACC_WIDTH),.DSP_ROWS(DSP_ROWS),.MAC_PIPELINE(MAC_PIPELINE),.BROADCAST_OPERANDS(BROADCAST_OPERANDS),.WEIGHT_MODE(WEIGHT_MODE),.W4_EXTRA_PIPELINE(W4_EXTRA_PIPELINE),.W4_TILE_PIPELINE(W4_TILE_PIPELINE), .W4_NARROW_ACC(W4_NARROW_ACC)) dut (.*);
 integer expected[0:M_ROWS*N_COLS-1];
  integer s,q,cycles,seen;
  reg [ACC_WIDTH+64:0] held;
  reg holding=0;
 task tick;
  begin @(posedge clk_compute);
  #1;
  end endtask
 task reset_dut;
  begin @(negedge clk_compute);
  tile_req_m_valid=M_ROWS;
  tile_req_n_valid=N_COLS;
  tile_req_arith_cfg=0;
  tile_req_k0=0;
  tile_req_slice_id=0;
  tile_req_first_k=1;
  tile_req_last_k=1;
  tile_req_k_valid=1;
  tile_req_tag=32'h12345678;
  mac_tag=32'h12345678;
  mac_slice_id=0;
  mac_q=0;
  rst_compute=1;
  cancel=0;
  tile_req_valid=0;
  mac_valid=0;
  result_ready=0;
  slice_rsp_ready=0;
  repeat(3) tick;
  @(negedge clk_compute);
  rst_compute=0;
  repeat(3) tick;
  if (!quiescent || fault) $fatal(1,"reset failed");
  end endtask
 task request(input integer slice,input integer final_slice,input integer k0,input integer kv);
  begin
  @(negedge clk_compute);
  tile_req_slice_id=slice;
  tile_req_first_k=(slice==0);
  tile_req_last_k=final_slice;
  tile_req_k0=k0;
  tile_req_k_valid=kv;
  tile_req_valid=1;
  cycles=0;
  do begin @(posedge clk_compute);
  cycles=cycles+1;
  if(cycles>500) $fatal(1,"request timeout");
  end while(!tile_req_ready);
  @(negedge clk_compute);
  tile_req_valid=0;
 end endtask
 task real_vector(input integer slice,input integer idx,input reg [8*M_ROWS-1:0] av,input reg [8*N_COLS-1:0] bv);
  begin
  if(!steady_mode) @(negedge clk_compute);
  mac_slice_id=slice;
  mac_q=idx;
  mac_a=av;
  mac_b=bv;
  mac_valid=1;
  cycles=0;
  do begin @(posedge clk_compute);
  cycles=cycles+1;
  if(cycles>500) $fatal(1,"mac timeout");
  end while(!mac_ready);
  @(negedge clk_compute);
  mac_valid=0;
  if(!steady_mode && idx%17==0) repeat(2) tick;
 end endtask
 task response(input integer slice,input integer final_slice);
  begin
  cycles=0;
  while(!slice_rsp_valid) begin tick;
  cycles=cycles+1;
  if(result_valid && !final_slice) $fatal(1,"nonfinal result");
  if(cycles>1000) $fatal(1,"response timeout slice=%0d",slice);
  end
  if(slice_rsp_tag!==tile_req_tag || slice_rsp_slice_id!==slice || slice_rsp_last_k!==final_slice) $fatal(1,"bad response identity");
  if(accepted_count!==tile_req_k_valid || committed_count!==tile_req_k_valid) $fatal(1,"count mismatch %0d %0d expected %0d",accepted_count,committed_count,tile_req_k_valid);
  repeat(3) begin tick;
  if(!slice_rsp_valid || tile_req_ready) $fatal(1,"response stall broken");
  end
  @(negedge clk_compute);
  slice_rsp_ready=1;
  tick;
  @(negedge clk_compute);
  slice_rsp_ready=0;
 end endtask
 task results;
  integer golden_index, golden_value, ready_period, result_count, wait_limit;
  begin
  seen=0;
  cycles=0;
  result_ready=0;
  ready_period=steady_mode ? 1 : 4;
  result_count=tile_req_m_valid*tile_req_n_valid;
  // Budget one ready slot per result plus final MAC drain and alignment.
  wait_limit=ready_period*result_count+COMMIT_DELAY+ready_period;
  if(wait_limit<2000) wait_limit=2000;
  while(seen<result_count) begin
   @(negedge clk_compute);
  result_ready=(cycles%ready_period==ready_period-1);
  @(posedge clk_compute);
   if(slice_rsp_valid) $fatal(1,"response before final result");
   if(result_valid && result_ready) begin
    golden_index=(seen/tile_req_n_valid)*N_COLS+(seen%tile_req_n_valid);
    golden_value=expected[golden_index];
    if ($isunknown(golden_value)) $fatal(1,"unknown golden at result index=%0d",golden_index);
    if(result_tag!==tile_req_tag || result_row!==(seen/tile_req_n_valid) || result_col!==(seen%tile_req_n_valid) || result_last!==(seen==result_count-1) || $signed(result_value)!==golden_value) $fatal(1,"result %0d got (%0d,%0d) %0d last=%0d expected %0d",seen,result_row,result_col,$signed(result_value),result_last,golden_value);
    seen=seen+1;
   end
   cycles=cycles+1;
  if(cycles>wait_limit) $fatal(1,"result timeout seen=%0d limit=%0d",seen,wait_limit);
  end
  @(negedge clk_compute);
  result_ready=0;
 end endtask
 always @(posedge clk_compute) begin
  if(!rst_compute && !cancel) begin
   if(committed_count>accepted_count) $fatal(1,"committed exceeds accepted");
   if(holding && (!result_valid || {result_tag,result_row,result_col,result_value,result_last} !== held)) $fatal(1,"result changed while stalled");
   holding <= result_valid && !result_ready;
   if(result_valid && !result_ready) held <= {result_tag,result_row,result_col,result_value,result_last};
  end else holding<=0;
 end
 // Independent edge ledger checks the selected M8 commit latency on every
 // accepted vector in real OUT/FFN work replay, including continuous traffic.
 localparam LEDGER_WIDTH=(COMMIT_DELAY>0)?COMMIT_DELAY+1:1;
 reg [LEDGER_WIDTH-1:0] commit_ledger=0;
 integer ledger_accepted=0, ledger_committed=0, edge_id=0;
 integer previous_mac_edge=-2;
 reg saw_mac_in_slice=0;
 reg req_fire, mac_fire, due;
 always @(posedge clk_compute) begin
  edge_id=edge_id+1;
  req_fire=tile_req_valid && tile_req_ready;
  mac_fire=mac_valid && mac_ready;
  due=(COMMIT_DELAY==0) ? mac_fire : (commit_ledger >> (COMMIT_DELAY-1)) & 1;
  if(rst_compute || cancel) begin commit_ledger=0; ledger_accepted=0; ledger_committed=0; saw_mac_in_slice=0; end
  else if(req_fire) begin commit_ledger=0; ledger_accepted=0; ledger_committed=0; saw_mac_in_slice=0; end
  else begin
   if(mac_fire && steady_mode && BROADCAST_OPERANDS) begin
    if(saw_mac_in_slice && edge_id!=previous_mac_edge+1)
     $fatal(1,"broadcast steady throughput gap edge=%0d previous=%0d",edge_id,previous_mac_edge);
    previous_mac_edge=edge_id;
    saw_mac_in_slice=1;
   end
   if(mac_fire) ledger_accepted=ledger_accepted+1;
   if(due) ledger_committed=ledger_committed+1;
   commit_ledger=(commit_ledger << 1) | mac_fire;
  end
  #1;
  if(!fault && !rst_compute && !cancel &&
     (accepted_count !== ledger_accepted || committed_count !== ledger_committed))
   $fatal(1,"projection edge ledger edge=%0d delay=%0d observed=%0d/%0d expected=%0d/%0d",edge_id,COMMIT_DELAY,accepted_count,committed_count,ledger_accepted,ledger_committed);
 end
 integer fd, code, work_count, work, m0, n0, z, slices, sid, k0, kv, last, v, tag;
 always @(posedge clk_compute) total_cycles=total_cycles+1;
  reg [8*M_ROWS-1:0] av; reg [8*N_COLS-1:0] bv;
  reg [2047:0] path;
 initial begin
  steady_mode=$test$plusargs("STEADY");
  if(!$value$plusargs("STIM=%s",path)) $fatal(1,"missing stimulus");
  fd=$fopen(path,"r");
  if(!fd) $fatal(1,"open stimulus");
  code=$fscanf(fd,"%d\n",work_count);
  if(code!=1) $fatal(1,"bad header");
  reset_dut;
  for(work=0;work<work_count;work=work+1) begin
   work_start_cycle=total_cycles;
   code=$fscanf(fd,"%d %d %d %d %d\n",tag,m0,n0,z,slices);
  if(code!=5) $fatal(1,"bad work");
   tile_req_tag=tag;
  mac_tag=tag;
  tile_req_m0=m0;
  tile_req_n0=n0;
  tile_req_za=z;
  tile_req_zb=0;
  tile_req_a_signed=0;
  tile_req_b_signed=1;
   for(v=0;v<M_ROWS*N_COLS;v=v+1) begin code=$fscanf(fd,"%d\n",expected[v]);
  if(code!=1) $fatal(1,"bad expected");
  end
   for(s=0;s<slices;s=s+1) begin
    code=$fscanf(fd,"%d %d %d %d\n",sid,k0,kv,last);
  if(code!=4 || sid!=s) $fatal(1,"bad slice");
    request(sid,last,k0,kv);
    for(q=0;q<kv;q=q+1) begin code=$fscanf(fd,"%h %h\n",av,bv);
  if(code!=2) $fatal(1,"bad vector");
  real_vector(sid,q,av,bv);
  end
    if(last) results;
    response(sid,last);
  if(fault) $fatal(1,"fault work %d",work);
   end
   $display("PASS work tag=%0d m0=%0d n0=%0d za=%0d slices=%0d",tag,m0,n0,z,slices);
   $display("CYCLE_METRIC work=%0d cycles=%0d mode=%s",work,total_cycles-work_start_cycle,steady_mode?"steady_io_fixed_rsp_stall3":"stressed");
  end
  $fclose(fd);
  $display("PASS projection replay works=%0d MAC_PIPELINE=%0d BROADCAST_OPERANDS=%0d delay=%0d",work_count,MAC_PIPELINE,BROADCAST_OPERANDS,COMMIT_DELAY);
  $finish;
 end
 initial begin #100000000;
  $fatal(1,"global timeout");
  end
endmodule
