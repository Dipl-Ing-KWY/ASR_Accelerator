`timescale 1ns/1ps
module tb_t5_control_generation;
 import m6_control_params_pkg::*;
 reg clk_compute=0,rst_compute=1;
 always #5 clk_compute=~clk_compute;
 reg [31:0] s_axi_awaddr=0,s_axi_wdata=0,s_axi_araddr=0;
 reg [2:0] s_axi_awprot=0,s_axi_arprot=0;
 reg [3:0] s_axi_wstrb=0;
 reg s_axi_awvalid=0,s_axi_wvalid=0,s_axi_bready=0,s_axi_arvalid=0,s_axi_rready=0;
 wire s_axi_awready,s_axi_wready,s_axi_bvalid,s_axi_arready,s_axi_rvalid;
 wire [1:0] s_axi_bresp,s_axi_rresp;
 wire [31:0] s_axi_rdata;
 wire work_req_valid,work_rsp_ready,cancel_req,irq;
 reg work_req_ready=0,work_rsp_valid=0,m7_fault_valid=0,m7_quiescent=1;
 wire [31:0] work_req_tag,work_req_block_id,work_req_shape_id,work_req_work_id,work_req_expect_in_bytes,work_req_expect_out_bytes;
 reg [31:0] work_rsp_tag=0,work_rsp_in_bytes=0,work_rsp_out_bytes=0,m7_fault_tag=0,m7_fault_code=0;
 reg m7_in_fire=0,m7_out_fire=0;
 reg [7:0] m7_in_keep=0,m7_out_keep=0;
 reg [31:0] val;
 integer n;
 localparam [31:0] LO=32'h50, HI=32'h54;
 reg panel_job_last=0;
 wire [63:0] panel_job_gen;
 wire panel_retire_ok, panel_invalidate;
 int retire_count=0, invalidate_count=0;
 always @(posedge clk_compute) begin
  if(panel_retire_ok) retire_count<=retire_count+1;
  if(panel_invalidate) invalidate_count<=invalidate_count+1;
 end
 accelerator_control_top #(.T5_PANEL_CACHE(1'b1)) dut(.abort_commit_active(),
     .panel_gen_lo_addr(LO), .panel_gen_hi_addr(HI), .*);
 task step; begin @(posedge clk_compute); #1; end endtask
 task check(input condition,input [8*100-1:0] msg); if(!condition) begin $display("FAIL %0s at %0t",msg,$time); $fatal(1); end endtask
 task wr(input [31:0] addr,input [31:0] data,input [3:0] strb,input [1:0] resp);
 begin
  @(negedge clk_compute); s_axi_awaddr=addr;s_axi_wdata=data;s_axi_wstrb=strb;s_axi_awvalid=1;s_axi_wvalid=1;
  do begin @(posedge clk_compute); end while(!(s_axi_awready && s_axi_wready)); #1;
  @(negedge clk_compute); s_axi_awvalid=0;s_axi_wvalid=0;
  while(!s_axi_bvalid) step;
  check(s_axi_bresp===resp,"write response");
  @(negedge clk_compute); s_axi_bready=1; step;
  @(negedge clk_compute); s_axi_bready=0;
 end endtask
 task rd(input [31:0] addr,input [1:0] resp,output [31:0] data);
 begin
  @(negedge clk_compute); s_axi_araddr=addr;s_axi_arvalid=1;
  do begin @(posedge clk_compute); end while(!s_axi_arready);
  #1; check(s_axi_rvalid && s_axi_rresp===resp,"read response"); data=s_axi_rdata;
  @(negedge clk_compute); s_axi_arvalid=0;s_axi_rready=1; step;
  @(negedge clk_compute); s_axi_rready=0;
 end endtask
 task cfg(input [31:0] tag);
 begin
  wr(REG_BLOCK_ID,WORK_SYNTH_FULL_BLOCK_ID,15,0);
  wr(REG_SHAPE_ID,WORK_SYNTH_FULL_SHAPE_ID,15,0);
  wr(REG_WORK_ID,WORK_SYNTH_FULL_WORK_ID,15,0);
  wr(REG_HOST_TAG,tag,15,0);
  wr(REG_EXPECT_IN_BYTES,WORK_SYNTH_FULL_EXPECT_IN_BYTES,15,0);
  wr(REG_EXPECT_OUT_BYTES,WORK_SYNTH_FULL_EXPECT_OUT_BYTES,15,0);
 end endtask
 task begin_work(input [31:0] tag);
 begin
  cfg(tag); wr(REG_COMMAND,1,15,0);
  n=0; while(!work_req_valid && n<30) begin step;n=n+1;end
  check(work_req_valid && work_req_tag==tag,"request and active tag");
  @(negedge clk_compute); m7_quiescent=0;work_req_ready=1;
  step; @(negedge clk_compute); work_req_ready=0;
 end endtask
 task clear_events; begin wr(REG_IRQ_STATUS,7,15,0); end endtask
 task complete_work(input [31:0] response_tag,input bit success);
  @(negedge clk_compute); m7_in_fire=1; m7_in_keep=8'hff; step; step;
  @(negedge clk_compute); m7_in_fire=0; m7_out_fire=1; m7_out_keep=8'hff;
  work_rsp_tag=response_tag; work_rsp_in_bytes=16; work_rsp_out_bytes=8; work_rsp_valid=1;
  step;
  @(negedge clk_compute); work_rsp_valid=0; m7_out_fire=0;
  rd(REG_STATUS,0,val); check(val==(success ? STATUS_BUSY : (STATUS_BUSY | STATUS_ERROR)),"success waits; error is sticky during drain");
  @(negedge clk_compute); m7_quiescent=1;
  repeat(3) step;
  rd(REG_STATUS,0,val);
  check(val==(success?STATUS_DONE:STATUS_ERROR),"correct terminal state");
  clear_events();
 endtask
 initial begin
  step; step;
  @(negedge clk_compute); rst_compute=0;
  rd(LO,0,val); check(val==0,"reset LO");
  rd(HI,0,val); check(val==0,"reset HI");
  wr(HI,1,15,2);
  wr(REG_COMMAND,CMD_START,15,2);
  wr(LO,32'h12345678,1,2);
  wr(LO,0,15,0);
  wr(HI,0,15,2);
  wr(REG_COMMAND,CMD_START,15,2);
  wr(LO,32'h12345678,15,0);
  rd(LO,0,val); check(val==0,"half-pair read returns last committed value");
  wr(HI,32'h89abcdef,15,0);
  rd(LO,0,val); check(val==32'h12345678,"committed LO");
  rd(HI,0,val); check(val==32'h89abcdef,"committed HI");
  begin_work(32'h3);
  check(panel_job_gen==64'h89abcdef12345678,"START snapshots full generation");
  wr(LO,0,15,2);
  wr(HI,0,15,2);
  complete_work(32'h3,1);
  check(retire_count==1,"normal nonlast work retires");
  begin_work(32'h4);
  panel_job_last=1;
  complete_work(32'h4,1);
  check(retire_count==2,"job_last succeeds before invalidation");
  wr(REG_COMMAND,CMD_START,15,2);

  wr(LO,32'h12345678,15,0);
  wr(HI,32'h89abcdee,15,0);
  panel_job_last=0;
  begin_work(32'h5);
  check(panel_job_gen==64'h89abcdee12345678,"same LO and distinct high generation");
  complete_work(32'hff,0);
  check(retire_count==2,"wrong tag cannot generate retirement");
  wr(REG_COMMAND,CMD_START,15,2);

  @(negedge clk_compute); rst_compute=1; step;
  @(negedge clk_compute); rst_compute=0;
  wr(LO,1,15,0);
  wr(HI,0,15,0);
  wr(REG_COMMAND,CMD_ABORT,15,0);
  wr(REG_COMMAND,CMD_START,15,2);
  check(invalidate_count>=6,"rebind, error and idle ABORT notify M7");
  $display("PASS T5 M6 generation pair, full identity, retire and invalidation");
  $finish;
 end
 initial begin
  repeat(5000) step;
  $fatal(1,"T5 M6 directed watchdog");
 end
endmodule
