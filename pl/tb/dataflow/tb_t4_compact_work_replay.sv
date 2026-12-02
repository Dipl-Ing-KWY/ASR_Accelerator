`timescale 1ns/1ps
`default_nettype none
module tb_t4_compact_work_replay;
  localparam integer MAX_WORKS=24, PACKET_WORDS=150000, GOLD_WORDS=7000;
  logic clk_compute=0; always #5 clk_compute=~clk_compute;
  logic rst_compute=1,cancel=0,work_valid=0,abort_commit_active=0;
  wire work_ready;
  logic [31:0] work_tag=0,work_m0=0,work_n0=0;
  logic [15:0] work_m_valid=16,work_n_valid=32,work_k_total=0;
  logic s_axis_tvalid=0,s_axis_tlast=0; logic [63:0] s_axis_tdata=0; logic [7:0] s_axis_tkeep=8'hff;
  wire s_axis_tready,m_axis_tvalid,m_axis_tlast;
  logic m_axis_tready=0; wire [63:0] m_axis_tdata; wire [7:0] m_axis_tkeep;
  wire work_rsp_valid; logic work_rsp_ready=0; wire [31:0] work_rsp_tag;
  wire [11:0] work_rsp_bytes; wire fault,quiescent; wire [1:0] fault_class;
  m7_projection_work #(.W4_COMPACT(1'b1)) dut (
      .panel_cache_cmd(2'b0), .panel_job_gen(64'b0), .panel_block_id(8'b0), .panel_shape_id(8'b0),
      .panel_job_last(1'b0), .panel_retire_ok(1'b0), .panel_invalidate(1'b0), .panel_retire_tag(32'b0), .*
  );

  logic [63:0] packet[0:PACKET_WORDS-1];
  logic [63:0] golden[0:GOLD_WORDS-1];
  string path; integer cycle=0;
  integer tx_beats,tx_stalls,tx_idle,mac_beats,result_beats,dst_stalls;
  integer total_cycles=0,total_src_stalls=0,total_dst_stalls=0;
  integer work_id,m0,n0,m_valid,n_valid,k,word_offset,nwords,gold_offset,za,start_cycle,received;
  integer work_count=MAX_WORKS,expected_out_beats,expected_out_bytes,total_tx_bytes=0,total_rx_bytes=0;
  bit active=0,stress=0,sending_done=0,held_valid=0;
  logic [72:0] held_payload;
  wire [72:0] output_payload={m_axis_tdata,m_axis_tkeep,m_axis_tlast};

  always @(posedge clk_compute) begin
    cycle=cycle+1;
    if(active) begin
      if(fault) $fatal(1,"fault during valid work id=%0d class=%0d",work_id,fault_class);
      tx_beats += int'(s_axis_tvalid && s_axis_tready);
      tx_stalls += int'(s_axis_tvalid && !s_axis_tready);
      tx_idle += int'(!s_axis_tvalid && s_axis_tready);
      dst_stalls += int'(m_axis_tvalid && !m_axis_tready);
      mac_beats += int'(dut.mac_valid && dut.mac_ready);
      if(held_valid && (!m_axis_tvalid || output_payload!==held_payload))
        $fatal(1,"AXIS output changed while stalled work=%0d",work_id);
      held_valid=m_axis_tvalid && !m_axis_tready;
      held_payload=output_payload;
      if(m_axis_tvalid && m_axis_tready) begin
        if(received>=expected_out_beats || m_axis_tdata!==golden[gold_offset+received])
          $fatal(1,"golden mismatch work=%0d beat=%0d got=%016x expected=%016x",
            work_id,received,m_axis_tdata,golden[gold_offset+received]);
        if(m_axis_tkeep!==((received==expected_out_beats-1 && ((m_valid*n_valid)%2)!=0)?8'h0f:8'hff) ||
           m_axis_tlast!==(received==expected_out_beats-1))
          $fatal(1,"output framing mismatch work=%0d beat=%0d keep=%02x last=%b",
            work_id,received,m_axis_tkeep,m_axis_tlast);
        received=received+1; result_beats=result_beats+1;
      end
    end else held_valid=0;
  end

  task automatic send_packet(input integer first_word,input integer count_words);
    begin
      for(integer i=0;i<count_words;i=i+1) begin
        if(stress && i%97==31) begin
          s_axis_tvalid=0;
          repeat(2) @(negedge clk_compute);
        end
        s_axis_tdata=packet[first_word+i]; s_axis_tkeep=8'hff;
        s_axis_tlast=(i==count_words-1); s_axis_tvalid=1;
        do @(posedge clk_compute); while(!s_axis_tready);
        @(negedge clk_compute);
      end
      s_axis_tvalid=0; s_axis_tlast=0; sending_done=1;
    end
  endtask

  integer fd;
  initial begin
    stress=$test$plusargs("STRESS");
    if(!$value$plusargs("packet=%s",path)) $fatal(1,"missing packet plusarg");
    $readmemh(path,packet);
    if(!$value$plusargs("gold=%s",path)) $fatal(1,"missing golden plusarg");
    $readmemh(path,golden);
    if(!$value$plusargs("schedule=%s",path)) $fatal(1,"missing schedule plusarg");
    if($value$plusargs("work_count=%d",work_count)) begin end
    fd=$fopen(path,"r"); if(!fd) $fatal(1,"cannot open work schedule");
    repeat(4) @(negedge clk_compute); rst_compute=0; repeat(2) @(negedge clk_compute);
    for(integer wi=0;wi<work_count;wi=wi+1) begin
      if($fscanf(fd,"%d %d %d %d %d %d %d %d %d %d",work_id,m0,n0,m_valid,n_valid,k,word_offset,nwords,gold_offset,za)!=10)
        $fatal(1,"schedule parse error row=%0d",wi);
      if(!quiescent || !work_ready) $fatal(1,"work not ready id=%0d",work_id);
      work_tag=32'h74000000+work_id; work_m0=m0; work_n0=n0;
      work_m_valid=m_valid; work_n_valid=n_valid; work_k_total=k;
      expected_out_beats=(m_valid*n_valid+1)/2; expected_out_bytes=m_valid*n_valid*4;
      tx_beats=0; tx_stalls=0; tx_idle=0; mac_beats=0; result_beats=0; dst_stalls=0;
      received=0; active=1; work_valid=1; sending_done=0; held_valid=0;
      start_cycle=cycle+1;
      @(posedge clk_compute); if(!work_ready) $fatal(1,"work request missed id=%0d",work_id);
      @(negedge clk_compute); work_valid=0;
      fork
        send_packet(word_offset,nwords);
        begin
          while(!work_rsp_valid) begin
            m_axis_tready=!stress || (cycle%11<5);
            @(negedge clk_compute);
          end
          m_axis_tready=0;
        end
      join
      if(!sending_done || work_rsp_tag!==work_tag || work_rsp_bytes!==expected_out_bytes ||
         received!=expected_out_beats || tx_beats!=nwords || mac_beats!=k || result_beats!=expected_out_beats)
        $fatal(1,"work ledger mismatch id=%0d tx=%0d/%0d mac=%0d/%0d out=%0d rspbytes=%0d",
          work_id,tx_beats,nwords,mac_beats,k,received,work_rsp_bytes);
      work_rsp_ready=1; @(negedge clk_compute); work_rsp_ready=0;
      if(fault || !quiescent || work_rsp_valid) $fatal(1,"work failed to retire id=%0d",work_id);
      active=0;
      total_cycles+=cycle-start_cycle+1; total_src_stalls+=tx_stalls; total_dst_stalls+=dst_stalls;
      total_tx_bytes+=tx_beats*8; total_rx_bytes+=expected_out_bytes;
      $display("PASS T4_WORK id=%0d m0=%0d n0=%0d extent=%0dx%0d K=%0d tx_bytes=%0d rx_bytes=%0d cycles=%0d src_stall=%0d src_idle=%0d dst_stall=%0d",
        work_id,m0,n0,m_valid,n_valid,k,tx_beats*8,expected_out_bytes,cycle-start_cycle+1,tx_stalls,tx_idle,dst_stalls);
    end
    $display("PASS T4_COMPLETE works=%0d cycles=%0d tx_bytes=%0d rx_bytes=%0d src_stall=%0d dst_stall=%0d stress=%0d",
      work_count,total_cycles,total_tx_bytes,total_rx_bytes,total_src_stalls,total_dst_stalls,stress);
    $finish;
  end
  initial begin #300000000; $fatal(1,"T4 watchdog cycle=%0d",cycle); end
endmodule
`default_nettype wire
