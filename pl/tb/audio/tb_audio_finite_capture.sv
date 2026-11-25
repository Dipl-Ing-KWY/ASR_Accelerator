`timescale 1ns/1ps
// Functional FIFO stand-in for Icarus only. It does not model metastability,
// Gray-pointer synchronization latency, or XPM implementation timing.
`ifndef P2_FINITE_VENDOR_XPM
module xpm_fifo_async #(
 parameter FIFO_MEMORY_TYPE="auto", parameter FIFO_WRITE_DEPTH=16,
 parameter WRITE_DATA_WIDTH=96, READ_DATA_WIDTH=96,
 parameter READ_MODE="std", parameter FIFO_READ_LATENCY=1,
 parameter CDC_SYNC_STAGES=2, FULL_RESET_VALUE=1,
 parameter USE_ADV_FEATURES="1000", SIM_ASSERT_CHK=1
)(input sleep,rst,wr_clk,rd_clk,wr_en,rd_en,
 input [WRITE_DATA_WIDTH-1:0] din,
 input injectsbiterr,injectdbiterr,
 output wire full,empty,wr_rst_busy,rd_rst_busy,
 output reg [READ_DATA_WIDTH-1:0] dout,
 output reg data_valid,
 output wire prog_full,prog_empty,wr_data_count,rd_data_count,
 output wire overflow,underflow,almost_full,almost_empty,wr_ack,sbiterr,dbiterr);
 reg [WRITE_DATA_WIDTH-1:0] memory [0:FIFO_WRITE_DEPTH-1];
 integer wp=0,rp=0;
 assign wr_rst_busy=rst; assign rd_rst_busy=rst;
 assign full=(wp-rp>=FIFO_WRITE_DEPTH); assign empty=(wp==rp);
 assign prog_full=full,prog_empty=empty,wr_data_count=0,rd_data_count=0;
 assign overflow=0,underflow=0,almost_full=full,almost_empty=empty;
 assign wr_ack=0,sbiterr=0,dbiterr=0;
 always @(posedge wr_clk) begin
   if(rst) wp<=0;
   else if(wr_en && !full) begin memory[wp % FIFO_WRITE_DEPTH]<=din; wp<=wp+1; end
 end
 always @(posedge rd_clk) begin
   if(rst) begin rp<=0; data_valid<=0; dout<=0; end
   else begin
     data_valid<=rd_en && !empty;
     if(rd_en && !empty) begin dout<=memory[rp % FIFO_WRITE_DEPTH]; rp<=rp+1; end
   end
 end
endmodule
`endif

module tb_audio_finite_capture #(parameter integer SAMPLE_HALF=13, AUDIO_HALF=5, SAMPLE_PHASE=0);
  localparam P=4, N=2, L=P*N;
  reg clk_sample=0, clk_audio=0, sample_clock_on=1, rst_n=0;
  always #(AUDIO_HALF) clk_audio=~clk_audio;
  initial begin #(SAMPLE_PHASE); forever #(SAMPLE_HALF) if(sample_clock_on) clk_sample=~clk_sample; end
  reg lrck=1, sd=0;
  integer slot_edge=31, left_sample=0;
  always @(negedge clk_sample) begin
    if(slot_edge==31) begin
      slot_edge=0; lrck=~lrck;
      if(!lrck) left_sample=left_sample+1;
    end else slot_edge=slot_edge+1;
    sd=(slot_edge>0 && slot_edge<=24) ?
       (((lrck ? 24'h71a53c : left_sample) >> (24-slot_edge)) & 1) : 0;
  end
  reg start_valid=0, abort=0, clock_error=0, ready=1;
  reg [63:0] start_epoch=7;
  reg [31:0] start_periods=N;
  wire start_ready,reset_ready,busy,source_closed,drained,aborted,fault_valid;
  wire [7:0] fault_code;
  wire [63:0] active_epoch,limit_samples,source_count,fifo_push_count,drop_count,first_gap_index,axis_count;
  wire [31:0] source_crc32,fifo_high_water,axis_packets,axis_crc32;
  wire snapshot_valid,source_sample_toggle,valid,last;
  wire [31:0] data;
  wire [3:0] keep;
  mic_finite_capture #(.PERIOD_SAMPLES(P),.FIFO_DEPTH(16),.MAX_PERIODS(64)) dut (
    .clk_sample(clk_sample),.clk_audio(clk_audio),.rst_n(rst_n),.lrck(lrck),.sd(sd),
    .start_valid(start_valid),.start_epoch(start_epoch),.start_periods(start_periods),
    .abort(abort),.clock_error(clock_error),.m_axis_tready(ready),
    .start_ready(start_ready),.reset_ready(reset_ready),.busy(busy),.source_closed(source_closed),
    .drained(drained),.aborted(aborted),.fault_valid(fault_valid),.fault_code(fault_code),
    .active_epoch(active_epoch),.limit_samples(limit_samples),.snapshot_valid(snapshot_valid),
    .source_count(source_count),.fifo_push_count(fifo_push_count),.drop_count(drop_count),
    .first_gap_index(first_gap_index),.source_crc32(source_crc32),.fifo_high_water(fifo_high_water),
    .source_sample_toggle(source_sample_toggle),.m_axis_tvalid(valid),.m_axis_tdata(data),
    .m_axis_tkeep(keep),.m_axis_tlast(last),.axis_count(axis_count),.axis_packets(axis_packets),.axis_crc32(axis_crc32));
  reg [31:0] expected[0:1023];
  integer source_seen=0, sent=0, check_data=1, first_expected;
  reg toggle_old=0;
  reg [31:0] expected_crc=32'hffffffff;
  function automatic [31:0] crc_word(input [31:0] old,input [31:0] word);
    reg [31:0] c; integer i,j;
    begin
      c=old;
      for(i=0;i<4;i=i+1) begin
        c=c ^ ((word >> (8*i)) & 8'hff);
        for(j=0;j<8;j=j+1) c=(c>>1) ^ ((c&1)?32'hedb88320:0);
      end
      crc_word=c;
    end
  endfunction
  always @(posedge clk_sample) begin
    #1;
    if(!rst_n) toggle_old=0;
    else if(source_sample_toggle!==toggle_old) begin
      toggle_old=source_sample_toggle;
      expected[source_seen]=left_sample;
      expected_crc=crc_word(expected_crc,left_sample);
      source_seen=source_seen+1;
    end
  end
  always @(posedge clk_audio) begin
    if(rst_n && valid && ready) begin
      if(check_data) begin
        if(sent>=source_seen || data!==expected[sent])
          $fatal(1,"PCM mismatch beat=%0d observed=%h expected=%h source_seen=%0d",sent,data,expected[sent],source_seen);
        if(keep!==4'hf || last!==(sent%P==P-1)) $fatal(1,"AXIS framing beat=%0d",sent);
      end
      sent=sent+1;
    end
  end
  task reset_case;
    begin
      @(negedge clk_audio); rst_n=0; abort=0; clock_error=0; ready=1; start_valid=0;
      repeat(8) @(negedge clk_audio);
      sample_clock_on=1; rst_n=1; source_seen=0; sent=0; expected_crc=32'hffffffff; check_data=1;
      wait(reset_ready && start_ready);
    end
  endtask
  task launch(input integer periods);
    begin
      start_periods=periods;
      // Launch deliberately in a selected half-slot; first complete slot only.
      wait(!lrck && slot_edge==13);
      @(negedge clk_audio); if(!start_ready) $fatal(1,"START not ready"); first_expected=left_sample+1; start_valid=1;
      @(negedge clk_audio); start_valid=0;
    end
  endtask
  task wait_source(input integer count);
    begin wait(source_seen>=count); #1; end
  endtask
  reg [31:0] held_data, snapshot_crc; reg held_last;
  reg [63:0] snapshot_count,snapshot_push,snapshot_drops,snapshot_gap;
  initial begin
    @(negedge clk_sample); sample_clock_on=0;
    #100; rst_n=1; repeat(20) @(negedge clk_audio);
    if(reset_ready || start_ready) $fatal(1,"reset became ready without sample clock");
    sample_clock_on=1; wait(reset_ready && start_ready);
    reset_case(); launch(N);
    wait_source(L-1);
    if(source_closed || drained) $fatal(1,"closed before final sample");
    wait_source(L); wait(source_closed && snapshot_valid); #1;
    if(expected[0]!=first_expected) $fatal(1,"partial starting slot accepted: got=%0d expected=%0d",expected[0],first_expected);
    if(source_seen!=L || source_count!=L || fifo_push_count!=L || drop_count!=0 || first_gap_index!=0 || source_crc32!==(expected_crc^32'hffffffff))
      $fatal(1,"source boundary/snapshot/CRC error count=%0d pushes=%0d drops=%0d",source_count,fifo_push_count,drop_count);
    wait(drained); #1;
    if(sent!=L || axis_count!=L || axis_packets!=N || axis_crc32!==(expected_crc^32'hffffffff) || fault_valid || aborted)
      $fatal(1,"drain count/CRC error sent=%0d",sent);
    repeat(200) @(posedge clk_sample);
    if(source_seen!=L || source_count!=L) $fatal(1,"accepted L+1");
    $display("PASS finite boundary");

    reset_case(); launch(N);
    wait(sent==L-1); @(negedge clk_audio); ready=0;
    wait(valid && last); held_data=data; held_last=last;
    wait(source_closed); repeat(10) begin @(negedge clk_audio); if(!valid || data!==held_data || last!==held_last || drained || axis_count!=L-1) $fatal(1,"last beat not held"); end
    ready=1; wait(drained); #1;
    if(axis_count!=L || axis_crc32!==(expected_crc^32'hffffffff)) $fatal(1,"stalled final CRC");
    $display("PASS finite stall");

    reset_case(); launch(N);
    wait(sent==L-1); @(negedge clk_audio); ready=0; wait(valid && last);
    held_data=data; @(negedge clk_audio); abort=1;
    repeat(8) begin @(negedge clk_audio); if(!valid || data!==held_data || drained) $fatal(1,"abort lost stalled beat"); end
    ready=1; wait(aborted); repeat(5) @(negedge clk_audio);
    if(drained || axis_count!=L) $fatal(1,"abort/fire priority");
    reset_case(); launch(N);
    wait(sent==L-1); @(negedge clk_audio); ready=0; wait(valid && last);
    @(negedge clk_audio); abort=1; ready=1;
    wait(aborted); repeat(5) @(negedge clk_audio);
    if(drained || axis_count!=L || axis_packets!=N || axis_crc32!==(expected_crc^32'hffffffff))
      $fatal(1,"same-edge abort/final fire count/CRC priority");
    wait(source_closed && snapshot_valid);
    snapshot_count=source_count; snapshot_push=fifo_push_count; snapshot_crc=source_crc32;
    repeat(30) begin @(negedge clk_audio); if(!snapshot_valid || source_count!=snapshot_count || fifo_push_count!=snapshot_push || source_crc32!=snapshot_crc || !aborted || drained)
      $fatal(1,"abort snapshot changed"); end
    reset_case(); launch(N);
    wait(sent==L-1); @(negedge clk_audio); ready=0; wait(valid && last);
    @(negedge clk_audio); clock_error=1; ready=1;
    wait(fault_valid); repeat(5) @(negedge clk_audio);
    if(drained || axis_count!=L || !(fault_code & 8'h02)) $fatal(1,"same-edge clock fault/final fire priority");
    $display("PASS finite abort");

    reset_case(); launch(8); @(negedge clk_audio); ready=0; check_data=0;
    wait(fault_valid); #1;
    if(!(fault_code & 8'h08) || drained) $fatal(1,"missing full FIFO fault");
    wait(source_closed && snapshot_valid); #1;
    snapshot_count=source_count; snapshot_push=fifo_push_count; snapshot_drops=drop_count;
    snapshot_gap=first_gap_index; snapshot_crc=source_crc32;
    if(snapshot_drops!=1 || snapshot_gap!=snapshot_push || snapshot_count!=snapshot_push+1)
      $fatal(1,"overflow snapshot count=%0d push=%0d drop=%0d gap=%0d",snapshot_count,snapshot_push,snapshot_drops,snapshot_gap);
    repeat(30) begin @(negedge clk_audio);
      if(!snapshot_valid || !fault_valid || !(fault_code & 8'h08) || drained || source_count!=snapshot_count || fifo_push_count!=snapshot_push || drop_count!=snapshot_drops || first_gap_index!=snapshot_gap || source_crc32!=snapshot_crc)
        $fatal(1,"fault snapshot changed");
    end
    $display("overflow at source_seen=%0d axis_count=%0d",source_seen,axis_count);
    $display("PASS finite overflow");

    reset_case(); launch(N); wait_source(2);
    @(negedge clk_sample); sample_clock_on=0;
    repeat(20) @(negedge clk_audio);
    if(source_closed || drained || snapshot_valid) $fatal(1,"stopped sample clock fabricated completion");
    clock_error=1; wait(fault_valid); #1;
    if(!(fault_code & 8'h02) || drained) $fatal(1,"clock fault missing");
    sample_clock_on=1;
    wait(source_closed && snapshot_valid); #1;
    snapshot_count=source_count; snapshot_push=fifo_push_count; snapshot_crc=source_crc32;
    repeat(30) begin @(negedge clk_audio);
      if(!fault_valid || !(fault_code & 8'h02) || drained || !snapshot_valid || source_count!=snapshot_count || fifo_push_count!=snapshot_push || source_crc32!=snapshot_crc)
        $fatal(1,"clock-fault snapshot changed");
    end
    reset_case(); launch(N); wait_source(2);
    @(negedge clk_sample); sample_clock_on=0;
    @(negedge clk_audio); rst_n=0; repeat(8) @(negedge clk_audio);
    rst_n=1; repeat(20) @(negedge clk_audio);
    if(reset_ready || start_ready) $fatal(1,"in-flight stopped clock reset falsely ready");
    sample_clock_on=1; wait(reset_ready && start_ready);
    reset_case();
    @(negedge clk_audio); abort=1;
    @(negedge clk_audio); abort=0;
    repeat(4) @(negedge clk_audio);
    if(!aborted || start_ready) $fatal(1,"pre-start abort failed to inhibit restart");
    reset_case();
    @(negedge clk_audio); start_periods=0; start_valid=1;
    @(negedge clk_audio); start_valid=0;
    repeat(6) @(negedge clk_audio);
    if(!fault_valid || !(fault_code & 8'h80) || busy || drained) $fatal(1,"invalid START accepted");
    $display("PASS finite clock");
    $display("PASS finite ALL"); $finish;
  end
  initial begin #5000000; $fatal(1,"timeout"); end
endmodule

// Exact queue boundary depends on the functional stand-in; run separately from vendor XPM.
module tb_finite_final_full #(parameter integer FINITE_LIMIT=19);
 reg cs=0,ca=0,rst_n=0,lrck=1,sd=0,start=0;
 always #13 cs=~cs; always #5 ca=~ca;
 integer edge_index=31, sample=0, toggles=0;
 always @(negedge cs) begin
   if(edge_index==31) begin edge_index=0; lrck=~lrck; if(!lrck) sample=sample+1; end
   else edge_index=edge_index+1;
   sd=(edge_index>0 && edge_index<=24) ? ((sample >> (24-edge_index)) & 1) : 0;
 end
 wire start_ready,reset_ready,busy,closed,drained,aborted,fault,snap,toggle,valid,last;
 wire [7:0] code; wire [63:0] epoch,limit,count,push,drop,gap,axis_count;
 wire [31:0] source_crc,hwm,data,packets,axis_crc; wire [3:0] keep;
 mic_finite_capture #(.PERIOD_SAMPLES(FINITE_LIMIT),.FIFO_DEPTH(16)) dut (
   .clk_sample(cs),.clk_audio(ca),.rst_n(rst_n),.lrck(lrck),.sd(sd),
   .start_valid(start),.start_epoch(64'd9),.start_periods(32'd1),.abort(1'b0),.clock_error(1'b0),.m_axis_tready(1'b0),
   .start_ready(start_ready),.reset_ready(reset_ready),.busy(busy),.source_closed(closed),.drained(drained),
   .aborted(aborted),.fault_valid(fault),.fault_code(code),.active_epoch(epoch),.limit_samples(limit),
   .snapshot_valid(snap),.source_count(count),.fifo_push_count(push),.drop_count(drop),.first_gap_index(gap),
   .source_crc32(source_crc),.fifo_high_water(hwm),.source_sample_toggle(toggle),
   .m_axis_tvalid(valid),.m_axis_tdata(data),.m_axis_tkeep(keep),.m_axis_tlast(last),
   .axis_count(axis_count),.axis_packets(packets),.axis_crc32(axis_crc));
 reg previous=0;
 always @(posedge cs) begin #1; if(!rst_n) previous=0; else if(toggle!=previous) begin previous=toggle; toggles=toggles+1; end end
 initial begin
   #80; rst_n=1; wait(start_ready); @(negedge ca); start=1; @(negedge ca); start=0;
   wait(snap); #1;
   if(FINITE_LIMIT==19) begin
     if(!fault || !(code & 8'h08) || drained || count!=19 || push!=18 || drop!=1 || gap!=18 || toggles!=19 || axis_count!=0)
       $fatal(1,"final full count=%0d push=%0d drop=%0d gap=%0d toggle=%0d fault=%h",count,push,drop,gap,toggles,code);
     $display("PASS finite final-full");
   end else begin
     if(fault || drained || count!=18 || push!=18 || drop!=0 || toggles!=18 || axis_count!=0)
       $fatal(1,"last free slot count=%0d push=%0d drop=%0d toggle=%0d fault=%h",count,push,drop,toggles,code);
     $display("PASS finite last-free");
   end
   $finish;
 end
 initial begin #1000000; $fatal(1,"final-full timeout"); end
endmodule
