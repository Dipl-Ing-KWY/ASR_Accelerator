`timescale 1ns/1ps
module tb_control_top;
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
 accelerator_control_top dut(.abort_commit_active(), .panel_gen_lo_addr(32'b0), .panel_gen_hi_addr(32'b0),
     .panel_job_last(1'b0), .panel_job_gen(), .panel_retire_ok(), .panel_invalidate(), .*);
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
 initial begin
  step;step;@(negedge clk_compute);rst_compute=0;
  rd(REG_STATUS,0,val);check(val==0,"reset status");
  rd(32'h10000000,2,val);check(val==0,"high address does not alias");
  wr(REG_IP_ID,0,0,2); wr(REG_COMMAND,1,0,2);
  // Partial byte writes merge independently; simultaneous read sees the old word.
  wr(REG_HOST_TAG,32'h11223344,15,0);wr(REG_HOST_TAG,32'h00aa00bb,5,0);
  rd(REG_HOST_TAG,0,val);check(val==32'h11aa33bb,"WSTRB merge");
  @(negedge clk_compute);s_axi_awaddr=REG_HOST_TAG;s_axi_wdata=32'h55667788;s_axi_wstrb=15;s_axi_awvalid=1;s_axi_wvalid=1;
  do begin @(posedge clk_compute); end while(!(s_axi_awready && s_axi_wready));#1;
  @(negedge clk_compute);s_axi_awvalid=0;s_axi_wvalid=0;s_axi_araddr=REG_HOST_TAG;s_axi_arvalid=1;
  step;check(s_axi_bvalid && s_axi_rvalid && s_axi_rdata==32'h11aa33bb,"read/write same edge samples old value");
  @(negedge clk_compute);s_axi_arvalid=0;s_axi_bready=1;s_axi_rready=1;step;
  @(negedge clk_compute);s_axi_bready=0;s_axi_rready=0;
  rd(REG_HOST_TAG,0,val);check(val==32'h55667788,"write committed after read snapshot");
  wr(REG_IRQ_ENABLE,7,15,0);
  begin_work(32'h1234);
  wr(REG_HOST_TAG,32'h9999,0,0); wr(REG_HOST_TAG,32'h9999,15,2); wr(REG_COMMAND,1,15,2);
  rd(REG_ACTIVE_TAG,0,val);check(val==32'h1234,"busy writes do not change active tag");
  // Count two input beats and one output beat, then matched response waits for quiescence.
  @(negedge clk_compute);m7_in_fire=1;m7_in_keep=8'hff;step;step;
  @(negedge clk_compute);m7_in_fire=0;m7_out_fire=1;m7_out_keep=8'hff;work_rsp_tag=32'h1234;work_rsp_in_bytes=16;work_rsp_out_bytes=8;work_rsp_valid=1;
  n=0;while(!work_rsp_ready && n<20) begin step;n=n+1;end
  check(work_rsp_ready,"ready for response");step;
  @(negedge clk_compute);work_rsp_valid=0;m7_out_fire=0;
  rd(REG_STATUS,0,val);check(val[0] && !val[1],"DONE gated by quiescence");
  @(negedge clk_compute);m7_quiescent=1;
  repeat(3) step;
  rd(REG_STATUS,0,val);check(!val[0] && val[1] && irq,"DONE and IRQ");
  rd(REG_IN_BYTES_ACCEPTED,0,val);check(val==16,"input byte count");
  rd(REG_OUT_BYTES_ACCEPTED,0,val);check(val==8,"output byte count");
  rd(REG_ELAPSED_CYCLES_LO,0,val);check(val>0,"elapsed cycles");
  rd(REG_ELAPSED_CYCLES_HI,0,val);check(val==0,"snapshot high");
  wr(REG_COMMAND,1,15,2);clear_events();
  // A contradictory late fire while a successful response awaits quiescence faults immediately.
  begin_work(32'h1717);
  @(negedge clk_compute);m7_in_fire=1;m7_in_keep=8'hff;step;step;
  @(negedge clk_compute);m7_in_fire=0;m7_out_fire=1;m7_out_keep=8'hff;step;
  @(negedge clk_compute);m7_out_fire=0;work_rsp_valid=1;work_rsp_tag=32'h1717;work_rsp_in_bytes=16;work_rsp_out_bytes=8;step;
  @(negedge clk_compute);work_rsp_valid=0;m7_in_fire=1;m7_in_keep=1;step;
  @(negedge clk_compute);m7_in_fire=0;
  rd(REG_STATUS,0,val);check(val[0] && val[2] && !val[1],"late beat raises busy error");
  rd(REG_ERROR_CODE,0,val);check(val==ERR_RSP_IN,"late input count mismatch");
  @(negedge clk_compute);m7_quiescent=1;repeat(3)step;
  rd(REG_STATUS,0,val);check(val[2] && !val[1],"late beat cannot succeed");clear_events();
  // Fault must be observable while busy, and W1C rejected until quiescent.
  begin_work(32'h2222);
  @(negedge clk_compute);m7_fault_valid=1;m7_fault_tag=32'h2222;m7_fault_code=ERR_M7_INPUT;step;
  rd(REG_STATUS,0,val);check(val[0] && val[2] && irq && cancel_req,"busy fault immediately visible");
  wr(REG_IRQ_STATUS,2,15,2);rd(REG_ERROR_CODE,0,val);check(val==ERR_M7_INPUT,"first fault code");
  @(negedge clk_compute);m7_fault_valid=0;m7_quiescent=1;
  repeat(3) step; rd(REG_STATUS,0,val);check(!val[0] && val[2] && !val[1],"error terminal");
  @(negedge clk_compute);m7_in_keep=8'h07;m7_in_fire=1;step;
  @(negedge clk_compute);m7_in_fire=0;
  rd(REG_IN_BYTES_ACCEPTED,0,val);check(val==3,"terminal discarded bytes remain diagnostic");
  rd(REG_ERROR_CODE,0,val);check(val==ERR_M7_INPUT,"terminal drop preserves first fault");clear_events();
  // A wrong response tag is an error and cannot publish DONE.
  begin_work(32'h2525);
  @(negedge clk_compute);work_rsp_valid=1;work_rsp_tag=32'h2526;work_rsp_in_bytes=16;work_rsp_out_bytes=8;
  step;@(negedge clk_compute);work_rsp_valid=0;m7_out_fire=0;
  rd(REG_STATUS,0,val);check(val[0] && val[2] && cancel_req,"wrong response tag faults");
  rd(REG_ERROR_CODE,0,val);check(val==ERR_RSP_TAG,"tag error code");
  @(negedge clk_compute);m7_quiescent=1;repeat(3)step;clear_events();
  // Selection response and M7 fault coincide at START+3; configuration has priority.
  cfg(32'h2600);wr(REG_BLOCK_ID,32'hdeaddead,15,0);wr(REG_COMMAND,1,15,0);
  step;
  @(negedge clk_compute);m7_fault_valid=1;m7_fault_tag=32'h2600;m7_fault_code=ERR_M7_INPUT;step;
  @(negedge clk_compute);m7_fault_valid=0;repeat(3)step;
  rd(REG_ERROR_CODE,0,val);check(val==ERR_SELECTION,"selection error wins simultaneous M7 fault");
  rd(REG_STATUS,0,val);check(val[2] && !val[1],"selection fault terminal");clear_events();
  // Invalid table length must never issue a work request.
  cfg(32'h2626);wr(REG_EXPECT_IN_BYTES,15,15,0);wr(REG_COMMAND,1,15,0);
  repeat(12) begin step;check(!work_req_valid,"invalid length must not issue");end
  rd(REG_STATUS,0,val);check(val[2] && !val[1],"invalid length terminal error");
  rd(REG_ERROR_CODE,0,val);check(val==ERR_EXPECT_IN,"input length validation");clear_events();
  // ABORT does not publish terminal until quiescent.
  begin_work(32'h3333); wr(REG_COMMAND,2,15,0);
  rd(REG_STATUS,0,val);check(val[0] && !val[3] && cancel_req,"abort waits quiescence");
  @(negedge clk_compute);m7_quiescent=1;repeat(3) step;
  rd(REG_STATUS,0,val);check(!val[0] && val[3] && !val[1],"aborted terminal");clear_events();
  // Commit ABORT on the same edge as a matching response: cancellation wins.
  begin_work(32'h3737);
  @(negedge clk_compute);m7_in_fire=1;m7_in_keep=8'hff;step;step;
  @(negedge clk_compute);m7_in_fire=0;m7_out_fire=1;m7_out_keep=8'hff;step;
  @(negedge clk_compute);m7_out_fire=0;
  @(negedge clk_compute);s_axi_awaddr=REG_COMMAND;s_axi_wdata=2;s_axi_wstrb=15;s_axi_awvalid=1;s_axi_wvalid=1;
  do begin @(posedge clk_compute); end while(!(s_axi_awready && s_axi_wready));#1;
  @(negedge clk_compute);s_axi_awvalid=0;s_axi_wvalid=0;work_rsp_valid=1;work_rsp_tag=32'h3737;work_rsp_in_bytes=16;work_rsp_out_bytes=8;
  step;check(s_axi_bvalid && s_axi_bresp==0,"abort commit response");
  @(negedge clk_compute);work_rsp_valid=0;s_axi_bready=1;step;
  @(negedge clk_compute);s_axi_bready=0;
  rd(REG_STATUS,0,val);check(val[0] && !val[1] && cancel_req,"abort wins response");
  @(negedge clk_compute);m7_quiescent=1;repeat(3)step;
  rd(REG_STATUS,0,val);check(val[3] && !val[1],"abort plus response terminal");clear_events();
  // Reset during an in-flight work must eliminate prior event and IRQ.
  begin_work(32'h4444);@(negedge clk_compute);rst_compute=1;step;
  @(negedge clk_compute);rst_compute=0;m7_quiescent=1;repeat(3)step;
  rd(REG_STATUS,0,val);check(val==0 && !irq,"reset while active");
  $display("PASS T-CTRL integrated: permissions, busy, tag, byte count, fault, abort, quiescence, IRQ, reset");$finish;
 end
 initial begin #200000; $fatal(1,"watchdog"); end
endmodule









