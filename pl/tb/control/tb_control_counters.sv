`timescale 1ns/1ps
module tb_control_counters;
 reg clk_compute=0,rst_compute=1,start=0,busy=0,count_enable=1,in_fire=0,out_fire=0,read_cycles_lo=0;
 reg [7:0] in_keep=0,out_keep=0;
 wire [31:0] in_bytes,out_bytes,in_bytes_next,out_bytes_next,cycles_lo,cycles_hi_snapshot;
 wire in_overflow,out_overflow,cycle_overflow;
 integer exp_in=0,exp_out=0,exp_cycles=0,i,j;
 always #5 clk_compute=~clk_compute;
 control_counters dut(.*);
 task step;
 begin
  @(posedge clk_compute);
  if(rst_compute || start) begin exp_in=0;exp_out=0;exp_cycles=0; end
  else begin
   if(in_fire) for(j=0;j<8;j=j+1) if(in_keep[j]) exp_in=exp_in+1;
   if(out_fire) for(j=0;j<8;j=j+1) if(out_keep[j]) exp_out=exp_out+1;
   if(busy) exp_cycles=exp_cycles+1;
  end
  #1;
  if(in_bytes!==exp_in || out_bytes!==exp_out || cycles_lo!==exp_cycles || in_overflow || out_overflow || cycle_overflow) begin
   $display("FAIL counter expected %0d %0d %0d got %0d %0d %0d",exp_in,exp_out,exp_cycles,in_bytes,out_bytes,cycles_lo);$fatal(1);
  end
 end endtask
 initial begin
  step; @(negedge clk_compute);rst_compute=0;start=1;busy=0;in_fire=1;in_keep=8'hff;
  step; @(negedge clk_compute);start=0;busy=0;in_fire=0;
  for(i=0;i<32;i=i+1) begin
   @(negedge clk_compute);busy=1;in_fire=(i%3!=0);out_fire=(i%4!=0);in_keep=(8'h81 ^ i);out_keep=(8'h37 ^ (i*3));read_cycles_lo=(i==12);
   step;
  end
  @(negedge clk_compute);busy=0;in_fire=0;out_fire=0;read_cycles_lo=0;
  step; if(cycles_hi_snapshot!==0) $fatal(1,"unexpected high snapshot");
  // Inject a high counter value to exercise snapshot carry without billions of cycles.
  @(negedge clk_compute);force dut.cycles_q=64'h00000001ffffffff;read_cycles_lo=1;
  @(posedge clk_compute);#1;
  if(cycles_lo!==32'hffffffff || cycles_hi_snapshot!==1) $fatal(1,"LO captures corresponding HI");
  @(negedge clk_compute);read_cycles_lo=0;release dut.cycles_q;force dut.cycles_q=64'h0000000200000000;
  @(posedge clk_compute);#1;
  if(cycles_hi_snapshot!==1) $fatal(1,"HI changed without another LO capture");
  @(negedge clk_compute);release dut.cycles_q;
  // Reach the saturation boundary directly, including exact equality and a disabled fire.
  force dut.in_bytes=32'hfffffffc;force dut.out_bytes=32'hfffffffd;
  in_fire=1;out_fire=1;in_keep=8'h0f;out_keep=8'h11;
  #1;
  if(in_overflow!==1 || out_overflow!==0 || in_bytes_next!==32'hffffffff ||
     out_bytes_next!==32'hffffffff) $fatal(1,"KEEP saturation/equality mismatch");
  count_enable=0;
  #1;
  if(in_overflow!==0 || out_overflow!==0 || in_bytes_next!==32'hfffffffc ||
     out_bytes_next!==32'hfffffffd) $fatal(1,"disabled fire affected byte counts");
  release dut.in_bytes;release dut.out_bytes;
  rst_compute=1;step;
  $display("PASS S06: byte keep/fire scoreboard, saturation, elapsed, LO capture, reset");$finish;
 end
 initial begin #10000;$fatal(1,"watchdog");end
endmodule






