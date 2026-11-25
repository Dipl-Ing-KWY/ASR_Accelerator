`timescale 1ns/1ps
module tb_m6_joint_axis_stub;
 import m6_control_params_pkg::*;
 reg clk_compute=0,rst_compute=1;
 always #5 clk_compute=~clk_compute;
 reg work_req_valid=0,work_rsp_ready=0,cancel_req=0;
 wire work_req_ready,work_rsp_valid,m7_fault_valid,m7_quiescent;
 reg [31:0] work_req_tag=0,work_req_block_id=0,work_req_shape_id=0,work_req_work_id=0,work_req_expect_in_bytes=0,work_req_expect_out_bytes=0;
 wire [31:0] work_rsp_tag,work_rsp_in_bytes,work_rsp_out_bytes,m7_fault_tag,m7_fault_code;
 wire m7_in_fire,m7_out_fire;
 wire [7:0] m7_in_keep,m7_out_keep;
 reg [63:0] s_axis_tdata=0;
 reg [7:0] s_axis_tkeep=0;
 reg s_axis_tlast=0,s_axis_tvalid=0,m_axis_tready=0;
 wire s_axis_tready,m_axis_tlast,m_axis_tvalid;
 wire [63:0] m_axis_tdata;
 wire [7:0] m_axis_tkeep;
 integer in_count=0,out_count=0,i;
 m6_joint_axis_stub dut(.*);
 task step; begin @(posedge clk_compute);#1;end endtask
 task ck(input condition,input [8*120-1:0] msg);if(!condition) begin $display("FAIL %0s at %0t",msg,$time);$fatal(1);end endtask
 function integer pop8(input [7:0] x);integer j;begin pop8=0;for(j=0;j<8;j=j+1)if(x[j])pop8=pop8+1;end endfunction
 always @(posedge clk_compute) begin
  if(rst_compute) begin in_count<=0;out_count<=0;end
  else begin
   if (m7_in_fire !== (s_axis_tvalid && s_axis_tready)) $fatal(1,"input monitor fire mismatch");
   if (m7_out_fire !== (m_axis_tvalid && m_axis_tready)) $fatal(1,"output monitor fire mismatch");
   if(m7_in_fire) begin if(m7_in_keep!==s_axis_tkeep)$fatal(1,"input monitor keep mismatch");in_count<=in_count+pop8(m7_in_keep);end
   if(m7_out_fire) begin if(m7_out_keep!==m_axis_tkeep)$fatal(1,"output monitor keep mismatch");out_count<=out_count+pop8(m7_out_keep);end
  end
 end
 task reset_dut;
 begin @(negedge clk_compute);rst_compute=1;work_req_valid=0;work_rsp_ready=0;cancel_req=0;s_axis_tvalid=0;m_axis_tready=0;step;
 @(negedge clk_compute);rst_compute=0;step;ck(m7_quiescent && !work_rsp_valid && !m_axis_tvalid && !m7_fault_valid,"reset clean");end endtask
 task req(input [31:0] tag,input tail);
 begin
  @(negedge clk_compute);work_req_tag=tag;
  work_req_block_id=WORK_SYNTH_FULL_BLOCK_ID;work_req_shape_id=WORK_SYNTH_FULL_SHAPE_ID;
  work_req_work_id=tail?WORK_SYNTH_TAIL_WORK_ID:WORK_SYNTH_FULL_WORK_ID;
  work_req_expect_in_bytes=tail?WORK_SYNTH_TAIL_EXPECT_IN_BYTES:WORK_SYNTH_FULL_EXPECT_IN_BYTES;
  work_req_expect_out_bytes=tail?WORK_SYNTH_TAIL_EXPECT_OUT_BYTES:WORK_SYNTH_FULL_EXPECT_OUT_BYTES;
  work_req_valid=1;
  do begin @(posedge clk_compute);end while(!work_req_ready);#1;
  @(negedge clk_compute);work_req_valid=0;
 end endtask
 task send(input [63:0] data,input [7:0] keep,input last);
 begin
  @(negedge clk_compute);s_axis_tdata=data;s_axis_tkeep=keep;s_axis_tlast=last;s_axis_tvalid=1;
  do begin @(posedge clk_compute);end while(!s_axis_tready);#1;
  @(negedge clk_compute);s_axis_tvalid=0;
 end endtask
 task getbeat(input [63:0] data,input [7:0] keep,input last);
 begin
  i=0;while(!m_axis_tvalid && i<30)begin step;i=i+1;end
  ck(m_axis_tvalid && m_axis_tdata===data && m_axis_tkeep===keep && m_axis_tlast===last,"output payload");
  repeat(3) begin step;ck(m_axis_tvalid && m_axis_tdata===data && m_axis_tkeep===keep && m_axis_tlast===last && !work_rsp_valid,"stalled output stable; no response");end
  @(negedge clk_compute);m_axis_tready=1;step;@(negedge clk_compute);m_axis_tready=0;
 end endtask
 task response(input [31:0] tag,input [31:0] ni,input [31:0] no);
 begin
  i=0;while(!work_rsp_valid && i<30)begin step;i=i+1;end
  ck(work_rsp_valid && work_rsp_tag==tag && work_rsp_in_bytes==ni && work_rsp_out_bytes==no,"response payload");
  repeat(2)begin step;ck(work_rsp_valid && work_rsp_tag==tag && work_rsp_in_bytes==ni && work_rsp_out_bytes==no && !m7_quiescent,"response stall");end
  @(negedge clk_compute);work_rsp_ready=1;step;@(negedge clk_compute);work_rsp_ready=0;
  repeat(3)step;ck(m7_quiescent && !work_rsp_valid,"response drained before quiescent");
 end endtask
 initial begin
  reset_dut();req(32'h101,0);
  send(64'h0706050403020100,8'hff,0);repeat(3)begin step;ck(!m_axis_tvalid && !work_rsp_valid,"no output before final input");end
  send(64'h0f0e0d0c0b0a0908,8'hff,1);
  getbeat(64'h0706050403020100,8'hff,1);response(32'h101,16,8);
  ck(in_count==16 && out_count==8,"full monitor bytes");
  $display("PASS JOINT full payload, stall, monitor and response");
  reset_dut();req(32'h202,1);
  send(64'h0706050403020100,8'hff,0);send(64'hffeedd0c0b0a0908,8'hff,0);
  repeat(2)begin step;ck(!m_axis_tvalid,"tail waits final input");end
  send(64'h0000001413121110,8'h1f,1);
  getbeat(64'h0706050403020100,8'hff,0);getbeat(64'h0000000c0b0a0908,8'h1f,1);
  response(32'h202,21,13);ck(in_count==21 && out_count==13,"tail monitor bytes");
  $display("PASS JOINT tail keep and payload");
  // Cancel a presented output while stalled: hold the exact beat until fire, never offer a second.
  reset_dut();req(32'h303,1);send(64'h0706050403020100,8'hff,0);send(64'h0f0e0d0c0b0a0908,8'hff,0);send(64'h0000001413121110,8'h1f,1);
  i=0;while(!m_axis_tvalid && i<30)begin step;i=i+1;end
  ck(m_axis_tvalid && m_axis_tdata==64'h0706050403020100,"cancel setup");
  @(negedge clk_compute);cancel_req=1;
  repeat(3)begin step;ck(m_axis_tvalid && m_axis_tdata==64'h0706050403020100 && m_axis_tkeep==8'hff && !m_axis_tlast && !m7_quiescent && !work_rsp_valid,"cancel holds stalled beat");end
  @(negedge clk_compute);m_axis_tready=1;step;@(negedge clk_compute);m_axis_tready=0;
  repeat(4)begin step;ck(!m_axis_tvalid && !work_rsp_valid,"cancel suppresses remaining output/response");end
  ck(m7_quiescent,"cancel quiescent after held beat");
  send(64'h0,8'h03,1);ck(in_count==23 && !m7_fault_valid && !work_rsp_valid,"drop-only input remains accepted and monitored");
  $display("PASS JOINT cancel held output");
  // Cancel in RECEIVE consumes a simultaneous input beat and suppresses all output.
  reset_dut();req(32'h313,0);
  @(negedge clk_compute);cancel_req=1;s_axis_tvalid=1;s_axis_tdata=64'h0706050403020100;s_axis_tkeep=8'hff;s_axis_tlast=0;
  step;ck(in_count==8 && !m_axis_tvalid && !work_rsp_valid,"cancel and input fire");
  @(negedge clk_compute);s_axis_tvalid=0;
  repeat(3)step;ck(m7_quiescent && !m_axis_tvalid && !work_rsp_valid,"receive cancel drains");
  $display("PASS JOINT receive cancel and drop");
  // Reset a stalled offered beat, then ensure no stale beat or response remains.
  reset_dut();req(32'h323,0);send(64'h0706050403020100,8'hff,0);send(64'h0f0e0d0c0b0a0908,8'hff,1);
  i=0;while(!m_axis_tvalid && i<30)begin step;i=i+1;end
  ck(m_axis_tvalid,"reset stall setup");reset_dut();
  repeat(3)begin step;ck(!m_axis_tvalid && !work_rsp_valid && m7_quiescent,"reset flushes stalled beat");end
  $display("PASS JOINT reset stalled output");
  // Early TLAST faults with active tag, does not return successful response.
  reset_dut();req(32'h404,0);send(64'h0706050403020100,8'hff,1);
  i=0;while(!m7_fault_valid && i<20)begin step;i=i+1;end
  ck(m7_fault_valid && m7_fault_tag==32'h404 && m7_fault_code==ERR_M7_INPUT,"early TLAST fault tag");
  repeat(3)begin step;ck(!work_rsp_valid && !m_axis_tvalid,"fault suppresses output and response");end
  $display("PASS JOINT malformed TLAST fault");
  // Missing last on the expected final beat is also an error.
  reset_dut();req(32'h414,0);send(64'h0706050403020100,8'hff,0);send(64'h0f0e0d0c0b0a0908,8'hff,0);
  i=0;while(!m7_fault_valid && i<20)begin step;i=i+1;end
  ck(m7_fault_valid && m7_fault_tag==32'h414 && m7_fault_code==ERR_M7_INPUT && !m_axis_tvalid,"missing TLAST faults");
  // Incorrect tail keep must be rejected even if TLAST is correct.
  reset_dut();req(32'h424,1);send(64'h0706050403020100,8'hff,0);send(64'h0f0e0d0c0b0a0908,8'hff,0);send(64'h0000001413121110,8'h0f,1);
  i=0;while(!m7_fault_valid && i<20)begin step;i=i+1;end
  ck(m7_fault_valid && m7_fault_tag==32'h424 && m7_fault_code==ERR_M7_INPUT && !m_axis_tvalid,"tail keep faults");
  $display("PASS JOINT final framing errors");
  // Keep holes / wrong final keep also fault; reset restores retry.
  reset_dut();req(32'h505,0);send(64'h0706050403020100,8'h7f,0);
  i=0;while(!m7_fault_valid && i<20)begin step;i=i+1;end
  ck(m7_fault_valid && m7_fault_tag==32'h505 && m7_fault_code==ERR_M7_INPUT,"invalid keep fault tag");
  reset_dut();req(32'h606,0);send(64'h0706050403020100,8'hff,0);send(64'h0f0e0d0c0b0a0908,8'hff,1);
  getbeat(64'h0706050403020100,8'hff,1);response(32'h606,16,8);
  $display("PASS JOINT reset retry");
  $display("PASS JOINT ALL");$finish;
 end
 initial begin #150000;$fatal(1,"watchdog");end
endmodule




