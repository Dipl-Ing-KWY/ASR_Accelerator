`timescale 1ns/1ps
module tb_audio_sg_source;
 import audio_sg_board_params_pkg::*;
 reg clk_audio=0,rst_audio=1,m_axis_tready=0;
 reg [31:0] probe_control=0;
 wire [31:0] probe_status,m_axis_tdata;
 wire [3:0] m_axis_tkeep;
 wire m_axis_tlast,m_axis_tvalid;
 integer received=0,expected_total=0,first_seq=0,seed=0,monitor_on=0,cycles=0;
 reg [31:0] held_data;reg held_last;
 always #5 clk_audio=~clk_audio;
 audio_sg_synthetic_source dut(.*);
 task step;begin @(posedge clk_audio);#1;end endtask
 task ck(input condition,input [8*120-1:0] msg);if(!condition)begin $display("FAIL %0s at %0t",msg,$time);$fatal(1);end endtask
 function [31:0] sample(input integer n,input integer first,input integer es);
  reg [23:0] raw;integer seq,i;
  begin seq=first+n/64;i=n%64;raw=((es<<16)|(seq<<8)|i)^((i&1)?24'h800000:24'h000000);sample={{8{raw[23]}},raw};end
 endfunction
 always @(posedge clk_audio) begin
  if(!rst_audio && !probe_control[0] && m_axis_tvalid && m_axis_tready && monitor_on) begin
   if(received>=expected_total || m_axis_tdata!==sample(received,first_seq,seed) || m_axis_tkeep!==4'hf || m_axis_tlast!==((received%64)==63)) begin
    $display("FAIL scoreboard beat=%0d data=%h expected=%h keep=%h last=%b",received,m_axis_tdata,sample(received,first_seq,seed),m_axis_tkeep,m_axis_tlast);$fatal(1);
   end
   received=received+1;
  end
 end
 task reset_all;
 begin
  @(negedge clk_audio);probe_control=1;rst_audio=0;m_axis_tready=0;monitor_on=0;
  #1;ck(probe_status[0],"reset feedback assertion");step;
  ck(!m_axis_tvalid && !probe_status[1] && !probe_status[2] && !probe_status[3] && probe_status[4] && !probe_status[7] && probe_status[19:8]==0,"synchronous reset state");
  @(negedge clk_audio);probe_control=0;#1;ck(!probe_status[0],"reset feedback release");step;
 end endtask
 function [31:0] command(input integer count,input integer first,input integer es,input bit go);
  command=(count<<3)|(first<<6)|(es<<14)|(go?4:0);
 endfunction
 task launch(input integer count,input integer first,input integer es,input bit go);
 begin
  received=0;expected_total=count*PERIOD_SAMPLES;first_seq=first;seed=es;monitor_on=1;
  @(negedge clk_audio);probe_control=command(count,first,es,go);m_axis_tready=0;step;
  ck(m_axis_tvalid && probe_status[1] && !probe_status[2] && !probe_status[3] && probe_status[7]==go && probe_status[19:8]==0,"GO acceptance and first beat");
 end endtask
 task drain_with_stalls;
 begin
  cycles=0;
  while(received<expected_total && cycles<4000) begin
   @(negedge clk_audio);m_axis_tready=(cycles%5!=1 && cycles%5!=2);
   if(m_axis_tvalid && !m_axis_tready)begin
    held_data=m_axis_tdata;held_last=m_axis_tlast;step;
    ck(m_axis_tvalid && m_axis_tdata===held_data && m_axis_tlast===held_last && m_axis_tkeep==4'hf && !probe_status[2],"stalled beat held without DONE");
   end else step;
   cycles=cycles+1;
  end
  ck(received==expected_total,"all expected beats received");
  ck(!m_axis_tvalid && !probe_status[1] && probe_status[2] && probe_status[4],"done follows final fire");
  ck(probe_status[16:8]==expected_total && probe_status[19:17]==expected_total/64,"accepted beat/packet counters");
  @(negedge clk_audio);m_axis_tready=0;monitor_on=0;
 end endtask
 initial begin
  reset_all();launch(3,253,8'ha5,1);drain_with_stalls();
  $display("PASS audio source packets");$display("PASS audio source backpressure");
  // GO is a toggle: stable value after DONE cannot silently relaunch.
  repeat(3)begin step;ck(!m_axis_tvalid && probe_status[2] && probe_status[7],"stable GO does not relaunch");end
  launch(1,9,1,0);drain_with_stalls();
  ck(!probe_status[7],"GO acknowledgement toggles back");
  launch(4,252,8'hff,1);drain_with_stalls();ck(probe_status[16:8]==9'd256 && probe_status[19:17]==4,"four packet counter boundary");
  // Configuration changes with no GO edge cannot tear the active snapshot.
  launch(1,21,8'h31,0);
  @(negedge clk_audio);probe_control=command(4,100,8'h77,0);
  drain_with_stalls();
  // STOP while output stalled: exactly the previously offered beat survives.
  reset_all();launch(2,2,8'h27,1);
  @(negedge clk_audio);m_axis_tready=1;repeat(5)step;
  @(negedge clk_audio);m_axis_tready=0;#1;ck(m_axis_tvalid,"stop setup held beat");held_data=m_axis_tdata;held_last=m_axis_tlast;
  probe_control=command(2,2,8'h27,1)|2;step;
  ck(!probe_status[1] && !probe_status[2] && probe_status[4] && !probe_status[3],"stop state");
  repeat(3)begin step;ck(m_axis_tvalid && m_axis_tdata===held_data && m_axis_tlast===held_last && !probe_status[3],"STOP holds offered beat");end
  @(negedge clk_audio);m_axis_tready=1;step;
  ck(!m_axis_tvalid && probe_status[16:8]==6 && !probe_status[2],"held stop beat counted exactly once");
  @(negedge clk_audio);probe_control=command(2,2,8'h27,1);m_axis_tready=1;
  repeat(3)begin step;ck(!m_axis_tvalid && !probe_status[1],"sticky STOP forbids restart");end
  monitor_on=0;
  // STOP arriving on an already accepted beat counts it, but creates no next beat.
  reset_all();launch(1,5,3,1);
  @(negedge clk_audio);m_axis_tready=1;probe_control=command(1,5,3,1)|2;step;
  ck(received==1 && probe_status[16:8]==1 && !m_axis_tvalid && probe_status[4] && !probe_status[2],"STOP plus fire exact edge");
  @(negedge clk_audio);monitor_on=0;m_axis_tready=0;
  // STOP dominates a simultaneous new GO toggle and remains sticky after release.
  reset_all();launch(1,5,3,1);held_data=m_axis_tdata;
  @(negedge clk_audio);probe_control=command(1,5,3,0)|2;step;
  ck(!probe_status[3] && probe_status[7] && probe_status[4] && m_axis_tvalid && m_axis_tdata===held_data,"STOP wins new GO");
  @(negedge clk_audio);probe_control=command(1,5,3,0);m_axis_tready=1;step;
  ck(!m_axis_tvalid && !probe_status[3] && probe_status[7],"sticky STOP blocks changed GO");
  @(negedge clk_audio);monitor_on=0;m_axis_tready=0;
  $display("PASS audio source stop");
  // Invalid packet count, seed, range and reserved bits each latch fault.
  reset_all();@(negedge clk_audio);probe_control=command(0,0,1,1);step;ck(probe_status[3] && !m_axis_tvalid && !probe_status[7],"zero count fault");
  reset_all();@(negedge clk_audio);probe_control=command(5,0,1,1);step;ck(probe_status[3] && !m_axis_tvalid && !probe_status[7],"too many packets fault");
  reset_all();@(negedge clk_audio);probe_control=command(1,0,0,1);step;ck(probe_status[3] && !m_axis_tvalid && !probe_status[7],"zero seed fault");
  reset_all();@(negedge clk_audio);probe_control=command(2,255,1,1);step;ck(probe_status[3] && !m_axis_tvalid && !probe_status[7],"sequence range fault");
  reset_all();@(negedge clk_audio);probe_control=command(1,0,1,1)|32'h00400000;step;ck(probe_status[3] && !m_axis_tvalid && !probe_status[7],"reserved bit fault");
  // A new GO while busy is rejected, preserving a stalled offered beat.
  reset_all();launch(1,11,2,1);held_data=m_axis_tdata;held_last=m_axis_tlast;
  @(negedge clk_audio);probe_control=command(1,11,2,0);step;
  ck(probe_status[3] && m_axis_tvalid && m_axis_tdata===held_data && m_axis_tlast===held_last && probe_status[7],"busy GO fault preserves offered beat");
  @(negedge clk_audio);m_axis_tready=1;step;ck(!m_axis_tvalid && !probe_status[2],"busy GO fault ends after held beat");
  // Fault on a concurrent handshake still accounts for the already offered beat.
  reset_all();launch(1,12,4,1);
  @(negedge clk_audio);m_axis_tready=1;probe_control=command(1,12,4,0);step;
  ck(received==1 && probe_status[16:8]==1 && probe_status[3] && !m_axis_tvalid && !probe_status[2],"busy GO plus fire");
  @(negedge clk_audio);monitor_on=0;m_axis_tready=0;
  $display("PASS audio source commands");
  // Reset asserted while an external beat is stalled clears it at the reset edge.
  reset_all();launch(1,13,5,1);ck(m_axis_tvalid,"reset stall setup");
  @(negedge clk_audio);probe_control=1;step;ck(!m_axis_tvalid && !probe_status[1] && !probe_status[2] && !probe_status[3],"reset clears stalled work");
  reset_all();ck(probe_status[31:20]==12'hf55 && probe_status[19:8]==0 && !probe_status[3],"reset clears fault/counters and retains ID");
  $display("PASS audio source reset");$display("PASS audio source ALL");$finish;
 end
 initial begin #200000;$fatal(1,"watchdog");end
endmodule
