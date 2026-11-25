`timescale 1ns/1ps
module tb_navigator_m6_joint_probe;
 import m6_control_params_pkg::*;
 localparam [31:0] BASE=32'h43c00000, FIXTURE=32'hf6000400;
 reg clk_compute=0,rst_compute=1,local_reset=0;
 always #5 clk_compute=~clk_compute;
 wire [31:0] probe_status;
 wire irq;
 reg [31:0] s_axi_awaddr=0,s_axi_wdata=0,s_axi_araddr=0;
 reg [2:0] s_axi_awprot=0,s_axi_arprot=0;
 reg [3:0] s_axi_wstrb=0;
 reg s_axi_awvalid=0,s_axi_wvalid=0,s_axi_bready=0,s_axi_arvalid=0,s_axi_rready=0;
 wire s_axi_awready,s_axi_wready,s_axi_bvalid,s_axi_arready,s_axi_rvalid;
 wire [1:0] s_axi_bresp,s_axi_rresp;
 wire [31:0] s_axi_rdata;
 reg [63:0] s_axis_tdata=0;
 reg [7:0] s_axis_tkeep=0;
 reg s_axis_tvalid=0,s_axis_tlast=0,m_axis_tready=0;
 wire s_axis_tready,m_axis_tvalid,m_axis_tlast;
 wire [63:0] m_axis_tdata;
 wire [7:0] m_axis_tkeep;
 integer n;
 reg [31:0] val;
 navigator_m6_joint_probe #(.AXIL_BASE_ADDR(BASE), .FIXTURE_ID(FIXTURE)) dut(.*);
 task step; begin @(posedge clk_compute);#1;end endtask
 task ck(input condition,input [8*100-1:0] msg);if(!condition)begin $display("FAIL %0s at %0t",msg,$time);$fatal(1);end endtask
 task wr(input [31:0] addr,input [31:0] data,input [1:0] response);
 begin
  @(negedge clk_compute);s_axi_awaddr=addr;s_axi_wdata=data;s_axi_wstrb=15;s_axi_awvalid=1;s_axi_wvalid=1;
  do begin @(posedge clk_compute);end while(!(s_axi_awready && s_axi_wready));#1;
  @(negedge clk_compute);s_axi_awvalid=0;s_axi_wvalid=0;
  while(!s_axi_bvalid)step;ck(s_axi_bresp===response,"AXIL write response");
  @(negedge clk_compute);s_axi_bready=1;step;@(negedge clk_compute);s_axi_bready=0;
 end endtask
 task rd(input [31:0] addr,input [1:0] response,output [31:0] data);
 begin
  @(negedge clk_compute);s_axi_araddr=addr;s_axi_arvalid=1;
  do begin @(posedge clk_compute);end while(!s_axi_arready);#1;
  ck(s_axi_rvalid && s_axi_rresp===response,"AXIL read response");data=s_axi_rdata;
  @(negedge clk_compute);s_axi_arvalid=0;s_axi_rready=1;step;@(negedge clk_compute);s_axi_rready=0;
 end endtask
 task send(input [63:0] data,input [7:0] keep,input last);
 begin
  @(negedge clk_compute);s_axis_tvalid=1;s_axis_tdata=data;s_axis_tkeep=keep;s_axis_tlast=last;
  do begin @(posedge clk_compute);end while(!s_axis_tready);#1;
  @(negedge clk_compute);s_axis_tvalid=0;
 end endtask
 task receive(input [63:0] data,input [7:0] keep,input last);
 begin
  n=0;while(!m_axis_tvalid && n<100)begin step;n=n+1;end
  ck(m_axis_tvalid && m_axis_tdata===data && m_axis_tkeep===keep && m_axis_tlast===last,"AXIS output prefix");
  repeat(2)begin step;ck(m_axis_tvalid && m_axis_tdata===data && m_axis_tkeep===keep && m_axis_tlast===last && !irq,"output stall/no early IRQ");end
  @(negedge clk_compute);m_axis_tready=1;step;@(negedge clk_compute);m_axis_tready=0;
 end endtask
 initial begin
  step;step;@(negedge clk_compute);rst_compute=0;step;
  ck(probe_status==FIXTURE && !irq,"identity and reset released");
  rd(BASE+REG_IP_ID,0,val);ck(val==IP_ID,"physical IP_ID mapping");
  rd(BASE+REG_CONFIG_ID,0,val);ck(val==CONFIG_ID,"physical CONFIG_ID mapping");
  rd(BASE+32'h10000+REG_IP_ID,2,val);ck(val==0,"high address does not alias");
  rd(REG_IP_ID,2,val);ck(val==0,"unbased address does not alias");
  wr(BASE+REG_BLOCK_ID,WORK_SYNTH_TAIL_BLOCK_ID,0);
  wr(BASE+REG_SHAPE_ID,WORK_SYNTH_TAIL_SHAPE_ID,0);
  wr(BASE+REG_WORK_ID,WORK_SYNTH_TAIL_WORK_ID,0);
  wr(BASE+REG_HOST_TAG,32'habc123,0);
  wr(BASE+REG_EXPECT_IN_BYTES,WORK_SYNTH_TAIL_EXPECT_IN_BYTES,0);
  wr(BASE+REG_EXPECT_OUT_BYTES,WORK_SYNTH_TAIL_EXPECT_OUT_BYTES,0);
  wr(BASE+REG_IRQ_ENABLE,7,0);wr(BASE+REG_COMMAND,1,0);
  rd(BASE+REG_ACTIVE_TAG,0,val);ck(val==32'habc123,"accepted tag");
  send(64'h0706050403020100,8'hff,0);
  send(64'hffeedd0c0b0a0908,8'hff,0);
  repeat(3)begin step;ck(!m_axis_tvalid && !irq,"no output before input TLAST");end
  send(64'h0000001413121110,8'h1f,1);
  receive(64'h0706050403020100,8'hff,0);
  receive(64'h0000000c0b0a0908,8'h1f,1);
  n=0;while(!irq && n<100)begin step;n=n+1;end
  ck(irq,"DONE IRQ observed");
  rd(BASE+REG_STATUS,0,val);ck(val==2,"DONE terminal");
  rd(BASE+REG_IRQ_STATUS,0,val);ck(val==1,"DONE sticky");
  rd(BASE+REG_IN_BYTES_ACCEPTED,0,val);ck(val==21,"input count");
  rd(BASE+REG_OUT_BYTES_ACCEPTED,0,val);ck(val==13,"output count");
  $display("PASS WRAPPER physical AXIL and tail IRQ");
  @(negedge clk_compute);local_reset=1;#1;ck(probe_status==(FIXTURE|1),"GPIO asserted feedback");
  step;ck(!irq && !m_axis_tvalid,"local reset clears outputs");
  @(negedge clk_compute);local_reset=0;#1;ck(probe_status==FIXTURE,"GPIO released feedback");
  repeat(2)step;
  rd(BASE+REG_STATUS,0,val);ck(val==0,"reset clears status");
  rd(BASE+REG_IRQ_STATUS,0,val);ck(val==0,"reset clears IRQ sticky");
  rd(BASE+REG_IRQ_ENABLE,0,val);ck(val==0,"reset clears IRQ mask");
  rd(BASE+REG_ACTIVE_TAG,0,val);ck(val==0,"reset clears tag");
  rd(BASE+REG_IN_BYTES_ACCEPTED,0,val);ck(val==0,"reset clears input count");
  rd(BASE+REG_OUT_BYTES_ACCEPTED,0,val);ck(val==0,"reset clears output count");
  rd(BASE+REG_BLOCK_ID,0,val);ck(val==0,"reset clears configuration");
  rd(BASE+REG_IP_ID,0,val);ck(val==IP_ID,"ID persists across reset");
  $display("PASS WRAPPER reset feedback and clean registers");
  $display("PASS WRAPPER ALL");$finish;
 end
 initial begin #150000;$fatal(1,"watchdog");end
endmodule
