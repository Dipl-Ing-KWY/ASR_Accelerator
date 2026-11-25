`timescale 1ns/1ps
module tb_axil_frontend;
  reg clk_compute=0, rst_compute=1;
  always #5 clk_compute=~clk_compute;
  reg [31:0] s_axi_awaddr=0, s_axi_wdata=0, s_axi_araddr=0;
  reg [3:0] s_axi_wstrb=0;
  reg [2:0] s_axi_awprot=0, s_axi_arprot=0;
  reg s_axi_awvalid=0,s_axi_wvalid=0,s_axi_bready=0,s_axi_arvalid=0,s_axi_rready=0;
  wire s_axi_awready,s_axi_wready,s_axi_bvalid,s_axi_arready,s_axi_rvalid;
  wire [1:0] s_axi_bresp,s_axi_rresp;
  wire [31:0] s_axi_rdata;
  wire wr_commit,rd_capture;
  wire [31:0] wr_addr,wr_data,rd_addr;
  wire [3:0] wr_strb;
  reg [1:0] wr_resp=0,rd_resp=0;
  reg [31:0] rd_data=0;
  integer commits=0, captures=0;
  axil_frontend dut(.*);
  always @(posedge clk_compute) begin
    if (!rst_compute) begin
      if (wr_commit) commits <= commits+1;
      if (rd_capture) captures <= captures+1;
    end
  end
  task check(input condition, input [8*100-1:0] msg);
    if (!condition) begin $display("FAIL: %0s at %0t", msg, $time); $fatal(1); end
  endtask
  task step; begin @(posedge clk_compute); #1; end endtask
  initial begin
    step; step; @(negedge clk_compute); rst_compute=0;
    // AW then W. The backend sees exactly one commit, never on either capture edge.
    s_axi_awaddr=32'h12345678; s_axi_awvalid=1;
    step; check(commits==0 && !s_axi_bvalid,"AW capture is not a commit");
    @(negedge clk_compute); s_axi_awvalid=0;
    step; check(commits==0,"AW waits for W");
    @(negedge clk_compute); s_axi_wdata=32'h89abcdef; s_axi_wstrb=4'b0101; s_axi_wvalid=1;
    step; check(commits==0 && !s_axi_bvalid,"W capture is not a commit");
    @(negedge clk_compute); s_axi_wvalid=0; wr_resp=2'b10;
    #1; check(wr_commit && wr_addr==32'h12345678 && wr_data==32'h89abcdef && wr_strb==5,"paired payload");
    step; check(commits==1 && s_axi_bvalid && s_axi_bresp==2'b10,"commit and response");
    @(negedge clk_compute); wr_resp=0; s_axi_awvalid=1; s_axi_wvalid=1;
    repeat(3) begin step; check(s_axi_bvalid && s_axi_bresp==2'b10 && !s_axi_awready && !s_axi_wready && commits==1,"B stall stable and blocks slots"); end
    @(negedge clk_compute); s_axi_bready=1;
    step; check(commits==1 && !s_axi_bvalid,"B handshake cannot accept next request");
    @(negedge clk_compute); s_axi_bready=0;
    step; check(commits==1 && !s_axi_bvalid,"simultaneous AW W capture");
    @(negedge clk_compute); s_axi_awvalid=0; s_axi_wvalid=0;
    step; check(commits==2 && s_axi_bvalid,"second commit exactly once");
    @(negedge clk_compute); s_axi_bready=1; step;
    @(negedge clk_compute); s_axi_bready=0;
    // W before AW, with full-width address preservation.
    s_axi_wdata=32'h11223344; s_axi_wstrb=4'hf; s_axi_wvalid=1;
    step; @(negedge clk_compute); s_axi_wvalid=0;
    step; check(commits==2,"W waits for AW");
    @(negedge clk_compute); s_axi_awaddr=32'hffff0010; s_axi_awvalid=1;
    step; @(negedge clk_compute); s_axi_awvalid=0;
    #1; check(wr_commit && wr_addr==32'hffff0010 && wr_data==32'h11223344,"W-before-AW pairing");
    step; check(commits==3,"third commit");
    @(negedge clk_compute); s_axi_bready=1; step;
    @(negedge clk_compute); s_axi_bready=0;
    // Read capture holds the sampled backend value and response under backpressure.
    rd_data=32'hca55face; rd_resp=2'b10; s_axi_araddr=32'hfedcba98; s_axi_arvalid=1;
    #1; check(rd_capture && rd_addr==32'hfedcba98,"read capture address");
    step; check(captures==1 && s_axi_rvalid && s_axi_rdata==32'hca55face && s_axi_rresp==2'b10,"read sample");
    @(negedge clk_compute); rd_data=0; rd_resp=0;
    repeat(3) begin step; check(!s_axi_arready && s_axi_rvalid && s_axi_rdata==32'hca55face && s_axi_rresp==2'b10 && captures==1,"R stall stable"); end
    @(negedge clk_compute); s_axi_rready=1;
    step; check(captures==1 && !s_axi_rvalid,"no AR reuse on R handshake");
    @(negedge clk_compute); s_axi_arvalid=0; s_axi_rready=0;
    // Reset flushes incomplete write and outstanding read/response.
    s_axi_awvalid=1; step; @(negedge clk_compute); s_axi_awvalid=0; rst_compute=1;
    step; @(negedge clk_compute); rst_compute=0; s_axi_wvalid=1;
    step; @(negedge clk_compute); s_axi_wvalid=0;
    repeat(2) step;
    check(commits==3 && !s_axi_bvalid,"reset discards partial write");
    $display("PASS S01: T-CTRL-01/03 AW/W ordering, no bypass, backpressure, reset");
    $finish;
  end
  initial begin #20000; $fatal(1,"watchdog"); end
endmodule

