`timescale 1ns/1ps
module tb_systolic;
 parameter M_ROWS=2, N_COLS=2, MAX_SLICE_K=8, MAX_TOTAL_K=32, ACC_WIDTH=32, TEST_SEED=17, MAC_PIPELINE=0, BROADCAST_OPERANDS=0;
 reg clk_compute=0; always #5 clk_compute=~clk_compute;
 reg rst_compute=1,cancel=0;
 reg tile_req_valid=0; wire tile_req_ready; reg [31:0] tile_req_tag=32'h12345678; reg [15:0] tile_req_slice_id=0; reg tile_req_first_k=1,tile_req_last_k=0; reg [15:0] tile_req_m_valid=M_ROWS,tile_req_n_valid=N_COLS,tile_req_k_valid=3; reg [31:0] tile_req_k0=0,tile_req_batch=0,tile_req_m0=0,tile_req_n0=0,tile_req_arith_cfg=0; reg tile_req_a_signed=0,tile_req_b_signed=0; reg [7:0] tile_req_za=0,tile_req_zb=0;
 reg mac_valid=0; wire mac_ready; reg [31:0] mac_tag=32'h12345678; reg [15:0] mac_slice_id=0,mac_q=0; reg [8*M_ROWS-1:0] mac_a=0; reg [8*N_COLS-1:0] mac_b=0;
 wire result_valid; reg result_ready=0; wire [31:0] result_tag; wire [15:0] result_row,result_col; wire signed [ACC_WIDTH-1:0] result_value; wire result_last;
 wire slice_rsp_valid; reg slice_rsp_ready=0; wire [31:0] slice_rsp_tag; wire [15:0] slice_rsp_slice_id; wire slice_rsp_last_k; wire fault,quiescent; wire [15:0] accepted_count,committed_count;
 compute_engine_top #(.M_ROWS(M_ROWS),.N_COLS(N_COLS),.MAX_SLICE_K(MAX_SLICE_K),.MAX_TOTAL_K(MAX_TOTAL_K),.ACC_WIDTH(ACC_WIDTH),.MAC_PIPELINE(MAC_PIPELINE),.BROADCAST_OPERANDS(BROADCAST_OPERANDS)) dut (.*);
 integer expected[0:((M_ROWS*N_COLS<2)?2:M_ROWS*N_COLS)-1]; integer a[0:M_ROWS-1], b[0:N_COLS-1]; integer i,j,s,q,cycles,seen,got,expv; integer sa,sb,za,zb; reg [ACC_WIDTH+64:0] held; reg holding=0; integer check_enable=0;
 function integer dec8(input integer x,input integer signmode); begin dec8=(signmode && x>=128)?x-256:x; end endfunction
 task tick; begin @(posedge clk_compute); #1; end endtask
 task reset_dut; begin @(negedge clk_compute); tile_req_m_valid=M_ROWS; tile_req_n_valid=N_COLS; tile_req_arith_cfg=0; tile_req_k0=0; tile_req_slice_id=0; tile_req_first_k=1; tile_req_last_k=1; tile_req_k_valid=1; tile_req_tag=32'h12345678; mac_tag=32'h12345678; mac_slice_id=0; mac_q=0; rst_compute=1; cancel=0; tile_req_valid=0; mac_valid=0; result_ready=0; slice_rsp_ready=0; repeat(3) tick; @(negedge clk_compute); rst_compute=0; repeat(3) tick; if (!quiescent || fault) $fatal(1,"reset failed"); end endtask
 task request(input integer slice,input integer final_slice,input integer k0,input integer kv); begin
  @(negedge clk_compute); tile_req_slice_id=slice; tile_req_first_k=(slice==0); tile_req_last_k=final_slice; tile_req_k0=k0; tile_req_k_valid=kv; tile_req_valid=1; cycles=0;
  do begin @(posedge clk_compute); cycles=cycles+1; if(cycles>500) $fatal(1,"request timeout"); end while(!tile_req_ready); @(negedge clk_compute); tile_req_valid=0;
 end endtask
 task vector(input integer slice,input integer idx,input integer global_k); integer row, col, golden_index, prior, product; begin
  @(negedge clk_compute); mac_slice_id=slice; mac_q=idx;
  for(row=0;row<M_ROWS;row=row+1) begin a[row]=(global_k*73+row*97+128+TEST_SEED*(global_k+row))%256; mac_a[row*8+:8]=a[row]; end
  for(col=0;col<N_COLS;col=col+1) begin b[col]=(global_k*109+col*53+255+TEST_SEED*(global_k+2*col))%256; mac_b[col*8+:8]=b[col]; end
  for(row=0;row<M_ROWS;row=row+1) for(col=0;col<N_COLS;col=col+1) begin
   golden_index=row*N_COLS+col;
   prior=expected[golden_index];
   if ($isunknown(prior)) $fatal(1,"unknown golden before vector k=%0d index=%0d",global_k,golden_index);
   product=(dec8(a[row],sa)-dec8(za,sa))*(dec8(b[col],sb)-dec8(zb,sb));
   expected[golden_index]=prior+product;
   if ($isunknown(expected[golden_index])) $fatal(1,"unknown golden after vector k=%0d index=%0d",global_k,golden_index);
  end
  mac_valid=1; cycles=0; do begin @(posedge clk_compute); cycles=cycles+1; if(cycles>500) $fatal(1,"mac timeout"); end while(!mac_ready); #1 mac_valid=0;
 end endtask
 task response(input integer slice,input integer final_slice); begin
  cycles=0; while(!slice_rsp_valid) begin tick; cycles=cycles+1; if(result_valid && !final_slice) $fatal(1,"nonfinal result"); if(cycles>1000) $fatal(1,"response timeout slice=%0d",slice); end
  if(slice_rsp_tag!==tile_req_tag || slice_rsp_slice_id!==slice || slice_rsp_last_k!==final_slice) $fatal(1,"bad response identity");
  if(accepted_count!==tile_req_k_valid || committed_count!==tile_req_k_valid) $fatal(1,"count mismatch %0d %0d expected %0d",accepted_count,committed_count,tile_req_k_valid);
  repeat(3) begin tick; if(!slice_rsp_valid || tile_req_ready) $fatal(1,"response stall broken"); end
  @(negedge clk_compute); slice_rsp_ready=1; tick; @(negedge clk_compute); slice_rsp_ready=0;
 end endtask
 task invalid_req; begin
  @(negedge clk_compute); tile_req_valid=1; cycles=0;
  do begin @(posedge clk_compute); cycles=cycles+1; if(cycles>500) $fatal(1,"invalid request timeout"); end while(!tile_req_ready);
  @(negedge clk_compute); tile_req_valid=0; tick; if(!fault || !quiescent) $fatal(1,"invalid request accepted without fault");
 end endtask
 task invalid_mac; begin
  @(negedge clk_compute); mac_valid=1; cycles=0;
  do begin @(posedge clk_compute); cycles=cycles+1; if(cycles>500) $fatal(1,"invalid MAC timeout"); end while(!mac_ready);
  @(negedge clk_compute); mac_valid=0; tick; if(!fault || !quiescent) $fatal(1,"invalid MAC accepted without fault");
 end endtask
 task results; integer golden_index, golden_value; begin
  seen=0; cycles=0; result_ready=0;
  while(seen<tile_req_m_valid*tile_req_n_valid) begin
   @(negedge clk_compute); result_ready=(cycles%4==3); @(posedge clk_compute);
   if(slice_rsp_valid) $fatal(1,"response before final result");
   if(result_valid && result_ready) begin
    golden_index=(seen/tile_req_n_valid)*N_COLS+(seen%tile_req_n_valid);
    golden_value=expected[golden_index];
    if ($isunknown(golden_value)) $fatal(1,"unknown golden at result index=%0d",golden_index);
    if(result_tag!==tile_req_tag || result_row!==(seen/tile_req_n_valid) || result_col!==(seen%tile_req_n_valid) || result_last!==(seen==tile_req_m_valid*tile_req_n_valid-1) || $signed(result_value)!==golden_value) $fatal(1,"result %0d got (%0d,%0d) %0d last=%0d expected %0d",seen,result_row,result_col,$signed(result_value),result_last,golden_value);
    seen=seen+1;
   end
   cycles=cycles+1; if(cycles>2000) $fatal(1,"result timeout seen=%0d",seen);
  end
  @(negedge clk_compute); result_ready=0;
 end endtask
 always @(posedge clk_compute) begin
  if(!rst_compute && !cancel) begin
   if(committed_count>accepted_count) $fatal(1,"committed exceeds accepted");
   if(holding && (!result_valid || {result_tag,result_row,result_col,result_value,result_last} !== held)) $fatal(1,"result changed while stalled");
   holding <= result_valid && !result_ready;
   if(result_valid && !result_ready) held <= {result_tag,result_row,result_col,result_value,result_last};
  end else holding<=0;
 end
 // Edge ledger: the oldest accepted vector commits after the physical array delay,
 // even for a masked tile. Checks are sampled after nonblocking assignments.
 localparam D=BROADCAST_OPERANDS ? (MAC_PIPELINE ? 2 : 0) : M_ROWS+N_COLS-2+(MAC_PIPELINE ? 2 : 0);
 localparam COMMIT_DELAY=D;
 localparam LEDGER_WIDTH=(COMMIT_DELAY>0)?COMMIT_DELAY+1:1;
 reg [LEDGER_WIDTH-1:0] ledger=0;
 integer ledger_accepted=0, ledger_committed=0, edge_number=0;
 reg req_fire, mac_fire, due;
 always @(posedge clk_compute) begin
  edge_number=edge_number+1;
  req_fire=tile_req_valid && tile_req_ready;
  mac_fire=mac_valid && mac_ready;
  due=(COMMIT_DELAY==0) ? mac_fire : (ledger >> (COMMIT_DELAY-1)) & 1;
  if(rst_compute || cancel) begin ledger=0; ledger_accepted=0; ledger_committed=0; end
  else if(req_fire) begin ledger=0; ledger_accepted=0; ledger_committed=0; end
  else begin
   if(mac_fire) ledger_accepted=ledger_accepted+1;
   if(due) ledger_committed=ledger_committed+1;
   ledger=(ledger << 1) | mac_fire;
   if(mac_fire || due) $display("TRACE edge=%0d delay=%0d mac_fire=%0d commit=%0d accepted=%0d committed=%0d",edge_number,COMMIT_DELAY,mac_fire,due,ledger_accepted,ledger_committed);
  end
  #1;
  if(!fault && (accepted_count !== ledger_accepted || committed_count !== ledger_committed))
   $fatal(1,"ledger edge=%0d D=%0d observed=%0d/%0d expected=%0d/%0d",edge_number,D,accepted_count,committed_count,ledger_accepted,ledger_committed);
  if(!rst_compute && !cancel && slice_rsp_valid && committed_count!==tile_req_k_valid) $fatal(1,"response before commit");
 end
 initial begin
  for(sa=0;sa<2;sa=sa+1) for(sb=0;sb<2;sb=sb+1) begin
   reset_dut; tile_req_a_signed=sa; tile_req_b_signed=sb; za=sa?128:255; zb=sb?127:128; tile_req_za=za; tile_req_zb=zb;
   for(i=0;i<M_ROWS*N_COLS;i=i+1) expected[i]=0;
   request(0,0,0,3); for(q=0;q<3;q=q+1) begin vector(0,q,q); repeat(((TEST_SEED/4)+q*3)%4) tick; end response(0,0);
   repeat(5) begin tick; if(quiescent || result_valid) $fatal(1,"between slice context lost"); end
   request(1,1,3,2); for(q=0;q<2;q=q+1) vector(1,q,q+3); results; response(1,1);
  end
  reset_dut; tile_req_m_valid=(M_ROWS>1)?M_ROWS-1:1; tile_req_n_valid=(N_COLS>1)?N_COLS-1:1;
  sa=1; sb=0; za=128; zb=255; tile_req_a_signed=sa; tile_req_b_signed=sb; tile_req_za=za; tile_req_zb=zb;
  for(i=0;i<M_ROWS*N_COLS;i=i+1) expected[i]=0;
  request(0,1,0,3); for(q=0;q<3;q=q+1) vector(0,q,q); results; response(0,1);
  reset_dut; request(0,1,0,2); vector(0,0,0); @(negedge clk_compute); cancel=1; tick; if(!quiescent || result_valid || slice_rsp_valid || accepted_count || committed_count) $fatal(1,"cancel failed to clear in-flight MAC"); @(negedge clk_compute); cancel=0; repeat(10) begin tick; if(result_valid || slice_rsp_valid || accepted_count || committed_count) $fatal(1,"late commit after cancel"); end
  reset_dut; request(0,1,0,2); vector(0,0,0); @(negedge clk_compute); rst_compute=1; tick; if(!quiescent || result_valid || slice_rsp_valid || accepted_count || committed_count) $fatal(1,"reset failed to clear in-flight MAC"); @(negedge clk_compute); rst_compute=0; repeat(10) begin tick; if(result_valid || slice_rsp_valid || accepted_count || committed_count) $fatal(1,"late commit after reset"); end
  reset_dut; tile_req_slice_id=1; tile_req_first_k=0; @(negedge clk_compute); tile_req_valid=1; repeat(10) tick; @(negedge clk_compute); tile_req_valid=0; repeat(10) tick; if(!fault) $fatal(1,"invalid initial slice not faulted"); repeat(5) begin tick; if(!fault || result_valid || slice_rsp_valid) $fatal(1,"fault not sticky"); end
  @(negedge clk_compute); cancel=1; tick; if(!fault || !quiescent) $fatal(1,"cancel cleared sticky fault"); @(negedge clk_compute); cancel=0;
  // Small bounded parameter run independently isolates total-K overflow while
  // preserving legal slice continuity (invoke with SLICE_K=TOTAL_K=8).
  if(MAX_SLICE_K>=MAX_TOTAL_K && MAX_TOTAL_K<=64) begin
   reset_dut; for(i=0;i<M_ROWS*N_COLS;i=i+1) expected[i]=0;
   request(0,0,0,MAX_TOTAL_K); for(q=0;q<MAX_TOTAL_K;q=q+1) vector(0,q,q); response(0,0);
   tile_req_slice_id=1; tile_req_first_k=0; tile_req_k0=MAX_TOTAL_K; tile_req_k_valid=1; invalid_req;
   $display("PASS isolated MAX_TOTAL_K overflow");
  end
  reset_dut; tile_req_arith_cfg=1; invalid_req;
  reset_dut; tile_req_k_valid=0; invalid_req;
  reset_dut; tile_req_k_valid=MAX_SLICE_K+1; invalid_req;
  reset_dut; tile_req_k_valid=1; tile_req_k0=32'h80000000; invalid_req;
  reset_dut; tile_req_k0=0; tile_req_k_valid=16'h8000; invalid_req;
  reset_dut; request(0,0,0,1); vector(0,0,0); response(0,0); tile_req_slice_id=1; tile_req_first_k=0; tile_req_k0=MAX_TOTAL_K; invalid_req;
  reset_dut; request(0,0,0,1); vector(0,0,0); response(0,0); tile_req_slice_id=1; tile_req_first_k=0; tile_req_k0=2; invalid_req;
  reset_dut; request(0,0,0,1); vector(0,0,0); response(0,0); tile_req_slice_id=1; tile_req_first_k=0; tile_req_k0=1; tile_req_za=tile_req_za ^ 8'h01; invalid_req;
  reset_dut; request(0,1,0,2); mac_q=1; invalid_mac;
  reset_dut; request(0,1,0,2); mac_tag=0; invalid_mac;
  reset_dut; request(0,1,0,2); mac_slice_id=1; invalid_mac;
  reset_dut; for(i=0;i<M_ROWS*N_COLS;i=i+1) expected[i]=0;
  request(0,1,0,1); vector(0,0,0); cycles=0; while(!result_valid) begin tick; cycles=cycles+1; if(cycles>500) $fatal(1,"cancel result setup timeout"); end
  @(negedge clk_compute); cancel=1; result_ready=1; tick; if(result_valid || slice_rsp_valid || !quiescent) $fatal(1,"cancel failed at result fire"); @(negedge clk_compute); cancel=0; result_ready=0; repeat(3) tick;
  for(i=0;i<M_ROWS*N_COLS;i=i+1) expected[i]=0;
  request(0,0,0,1); vector(0,0,0); cycles=0; while(!slice_rsp_valid) begin tick; cycles=cycles+1; if(cycles>500) $fatal(1,"cancel response setup timeout"); end
  @(negedge clk_compute); cancel=1; slice_rsp_ready=1; tick; if(slice_rsp_valid || result_valid || !quiescent) $fatal(1,"cancel failed at response fire"); @(negedge clk_compute); cancel=0; slice_rsp_ready=0; repeat(3) tick;
  $display("PASS M=%0d N=%0d MAC_PIPELINE=%0d BROADCAST_OPERANDS=%0d delay=%0d: signedness, zp, two slices, stalls, counts, ordering, cancel, reset, fault",M_ROWS,N_COLS,MAC_PIPELINE,BROADCAST_OPERANDS,COMMIT_DELAY); $finish;
 end
 initial begin #2000000; $fatal(1,"global timeout"); end
endmodule

