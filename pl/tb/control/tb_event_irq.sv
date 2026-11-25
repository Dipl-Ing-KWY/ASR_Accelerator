`timescale 1ns/1ps
module tb_event_irq;
 reg clk_compute=0,rst_compute=1,start=0,done_set=0,error_set=0,aborted_set=0;
 reg [2:0] clear_mask=0,irq_enable=0;
 reg [31:0] fault_code=0,fault_tag=0;
 wire [2:0] irq_status;
 wire [31:0] error_code,error_tag;
 wire irq;
 always #5 clk_compute=~clk_compute;
 event_irq dut(.*);
 task step; begin @(posedge clk_compute); #1; end endtask
 task check(input condition,input [8*90-1:0] msg); if(!condition) begin $display("FAIL %0s",msg); $fatal(1); end endtask
 initial begin
  step; @(negedge clk_compute); rst_compute=0; done_set=1;
  step; check(irq_status==1 && !irq,"masked event retained");
  @(negedge clk_compute); done_set=0; irq_enable=1;
  #1; check(irq,"unmask raises level IRQ");
  @(negedge clk_compute); clear_mask=1; done_set=1;
  step; check(irq_status==1 && irq,"set wins simultaneous clear");
  @(negedge clk_compute); done_set=0; step; check(irq_status==0 && !irq,"clear deasserts IRQ");
  @(negedge clk_compute); clear_mask=0; error_set=1; fault_code=32'h12; fault_tag=32'h345;
  step; check(irq_status==2 && error_code==32'h12 && error_tag==32'h345,"first error captured");
  @(negedge clk_compute); fault_code=32'h99; fault_tag=32'h987;
  step; check(error_code==32'h12 && error_tag==32'h345,"first error held");
  @(negedge clk_compute); error_set=0; clear_mask=2; step;
  @(negedge clk_compute); clear_mask=0; start=1; step;
  check(error_code==0 && error_tag==0,"start resets first error");
  @(negedge clk_compute); start=0; aborted_set=1; step;
  check(irq_status==4,"aborted event");
  @(negedge clk_compute); rst_compute=1; step;
  check(irq_status==0 && !irq && error_code==0,"reset clears event");
  $display("PASS S05: T-CTRL-02 sticky, set priority, mask, first fault, reset"); $finish;
 end
 initial begin #10000; $fatal(1,"watchdog"); end
endmodule
