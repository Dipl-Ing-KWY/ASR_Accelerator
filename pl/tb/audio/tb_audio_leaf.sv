`timescale 1ns/1ps

module tb_pcm_packetizer;
  reg clk = 1'b0;
  reg rst_n = 1'b0;
  reg admit = 1'b0;
  reg fifo_valid = 1'b0;
  reg signed [31:0] fifo_pcm = 0;
  reg m_axis_tready = 1'b0;
  wire fifo_ready;
  wire m_axis_tvalid;
  wire signed [31:0] m_axis_tdata;
  wire [3:0] m_axis_tkeep;
  wire m_axis_tlast;

  reg admit_one = 1'b0;
  reg valid_one = 1'b0;
  reg signed [31:0] pcm_one = 0;
  wire ready_one;
  wire valid_out_one;
  wire signed [31:0] data_one;
  wire [3:0] keep_one;
  wire last_one;
  integer p5_count = 0;
  integer p5_next = 100;
  reg p5_done = 1'b0;
  reg p1_done = 1'b0;
  reg reset_pending_done = 1'b0;
  reg rst_pending_n = 1'b0;
  reg admit_pending = 1'b0;
  reg input_pending_valid = 1'b0;
  reg signed [31:0] input_pending_pcm = 0;
  reg output_pending_ready = 1'b0;
  wire input_pending_ready;
  wire output_pending_valid;
  wire signed [31:0] output_pending_pcm;
  wire [3:0] output_pending_keep;
  wire output_pending_last;

  always #5 clk = ~clk;

  always @(posedge clk) begin
    if (rst_n && m_axis_tvalid && m_axis_tready) begin
      if (m_axis_tdata !== p5_next)
        $fatal(1, "P=5 independent scoreboard data mismatch at beat %0d", p5_count);
      if (m_axis_tkeep !== 4'hf)
        $fatal(1, "P=5 TKEEP mismatch at beat %0d", p5_count);
      if (m_axis_tlast !== ((p5_count % 5) == 4))
        $fatal(1, "P=5 TLAST mismatch at beat %0d", p5_count);
      p5_count = p5_count + 1;
      p5_next = p5_next + 1;
    end
  end

  pcm_packetizer #(.PERIOD_SAMPLES(5)) dut (
    .clk(clk), .rst_n(rst_n), .admit(admit), .fifo_valid(fifo_valid),
    .fifo_pcm(fifo_pcm), .fifo_ready(fifo_ready), .m_axis_tready(m_axis_tready),
    .m_axis_tvalid(m_axis_tvalid), .m_axis_tdata(m_axis_tdata),
    .m_axis_tkeep(m_axis_tkeep), .m_axis_tlast(m_axis_tlast)
  );

  pcm_packetizer #(.PERIOD_SAMPLES(1)) dut_one (
    .clk(clk), .rst_n(rst_n), .admit(admit_one), .fifo_valid(valid_one),
    .fifo_pcm(pcm_one), .fifo_ready(ready_one), .m_axis_tready(1'b1),
    .m_axis_tvalid(valid_out_one), .m_axis_tdata(data_one),
    .m_axis_tkeep(keep_one), .m_axis_tlast(last_one)
  );

  pcm_packetizer #(.PERIOD_SAMPLES(3)) dut_reset_pending (
    .clk(clk), .rst_n(rst_pending_n), .admit(admit_pending),
    .fifo_valid(input_pending_valid), .fifo_ready(input_pending_ready),
    .fifo_pcm(input_pending_pcm), .m_axis_tready(output_pending_ready),
    .m_axis_tvalid(output_pending_valid), .m_axis_tdata(output_pending_pcm),
    .m_axis_tkeep(output_pending_keep), .m_axis_tlast(output_pending_last)
  );

  task tick;
    begin @(posedge clk); #1; end
  endtask

  task push_sample(input integer value);
    begin
      @(negedge clk);
      admit = 1'b1;
      fifo_valid = 1'b1;
      fifo_pcm = value;
      #1;
      if (!fifo_ready) $fatal(1, "P=5 did not accept an available sample");
      tick();
      @(negedge clk);
      fifo_valid = 1'b0;
    end
  endtask

  initial begin : p5_stream
    integer i;
    reg [31:0] held_data;
    reg held_last;
    tick(); tick();
    m_axis_tready = 1'b0;
    fifo_valid = 1'b1;
    fifo_pcm = 100;
    @(negedge clk);
    admit = 1'b1;
    if (fifo_ready) $fatal(1, "P=5 accepted while reset is asserted");
    rst_n = 1'b1;
    #1;
    if (fifo_ready) $fatal(1, "P=5 ready before first post-reset edge");
    tick();
    if (m_axis_tvalid) $fatal(1, "P=5 accepted on first post-reset edge");
    tick();
    #1;
    if (fifo_ready) $fatal(1, "P=5 accepted more than one sample");
    @(negedge clk); fifo_valid = 1'b0;
    #1;
    if (!m_axis_tvalid || m_axis_tdata !== 32'd100 || m_axis_tlast !== 1'b0)
      $fatal(1, "P=5 first beat mismatch before stall");
    held_data = m_axis_tdata;
    held_last = m_axis_tlast;
    admit = 1'b0;
    repeat (3) begin
      tick();
      if (!m_axis_tvalid || m_axis_tdata !== held_data || m_axis_tlast !== held_last)
        $fatal(1, "AXIS beat changed while stalled");
      if (fifo_ready) $fatal(1, "new FIFO sample accepted while admission disabled");
    end
    @(negedge clk); m_axis_tready = 1'b1;
    tick();
    if (m_axis_tvalid) $fatal(1, "pending beat remained valid after handshake");

    for (i = 1; i <= 4; i = i + 1) begin
      push_sample(100 + i);
      if (i == 4) begin
        // Stall the final sample while TLAST is asserted.
        m_axis_tready = 1'b0;
        #1;
        if (!m_axis_tvalid || !m_axis_tlast || m_axis_tdata !== 32'd104)
          $fatal(1, "P=5 final beat was not presented with TLAST");
        held_data = m_axis_tdata;
        repeat (3) begin
          tick();
          if (!m_axis_tvalid || !m_axis_tlast || m_axis_tdata !== held_data)
            $fatal(1, "P=5 final beat changed while TLAST was stalled");
        end
        @(negedge clk); m_axis_tready = 1'b1;
        tick();
        if (m_axis_tvalid) $fatal(1, "P=5 final beat remained after handshake");
      end
    end
    push_sample(105);
    @(negedge clk); admit = 1'b0;
    wait (p5_count == 6);
    p5_done = 1'b1;
    $display("PASS packetizer P=5 stalled beat, admission gate, ordering, keep and TLAST");
  end

  initial begin : reset_pending_case
    tick(); tick();
    @(negedge clk);
    rst_pending_n = 1'b1;
    tick();
    @(negedge clk);
    admit_pending = 1'b1;
    input_pending_valid = 1'b1;
    input_pending_pcm = 32'sd44;
    tick();
    @(negedge clk); input_pending_valid = 1'b0;
    if (!output_pending_valid || output_pending_pcm !== 32'sd44)
      $fatal(1, "reset test did not create pending output");
    rst_pending_n = 1'b0;
    #1;
    if (output_pending_valid)
      $fatal(1, "reset did not clear a pending packetizer beat");
    rst_pending_n = 1'b1;
    admit_pending = 1'b0;
    repeat (2) tick();
    if (output_pending_valid || input_pending_ready)
      $fatal(1, "reset left stale pending state");
    reset_pending_done = 1'b1;
    $display("PASS packetizer coordinated reset clears pending beat");
  end

  initial begin : p1_stream
    integer sent;
    sent = 0;
    wait(rst_n);
    @(negedge clk); admit_one = 1'b1; valid_one = 1'b1; pcm_one = -32'sd7;
    #1;
    if (!ready_one) $fatal(1, "P=1 rejected sample");
    tick();
    @(negedge clk); valid_one = 1'b0;
    if (!valid_out_one || data_one !== -32'sd7 || keep_one !== 4'hf || !last_one)
      $fatal(1, "P=1 packet mismatch");
    tick(); sent = sent + 1;
    if (valid_out_one) $fatal(1, "P=1 valid did not clear after handshake");
    if (sent != 1) $fatal(1, "P=1 count mismatch");
    // A second independent input exercises back-to-back P=1 packets.
    @(negedge clk); valid_one = 1'b1; pcm_one = 32'sd9;
    tick();
    @(negedge clk); valid_one = 1'b0;
    if (!valid_out_one || data_one !== 32'sd9 || !last_one)
      $fatal(1, "back-to-back P=1 packet mismatch");
    tick();
    if (valid_out_one) $fatal(1, "second P=1 valid did not clear after handshake");
    p1_done = 1'b1;
    $display("PASS packetizer P=1 single-sample packet");
  end

  initial begin
    wait (p5_done && p1_done && reset_pending_done);
    if (p5_count != 6) $fatal(1, "P=5 scoreboard count mismatch");
    $display("PASS packetizer aggregate scoreboard accepted %0d beats", p5_count);
    $finish;
  end

  initial begin
    #6000;
    $fatal(1, "packetizer global timeout");
  end
endmodule

module tb_i2s_rx;
  reg bclk = 1'b0;
  reg rst_n = 1'b0;
  reg capture_enable = 1'b0;
  reg lrck = 1'b1;
  reg sd = 1'b0;
  reg fifo_full = 1'b0;
  wire fifo_wr_en;
  wire signed [31:0] fifo_pcm;
  wire [7:0] fifo_index;
  wire [7:0] source_count;
  wire [7:0] drop_count;
  wire [7:0] first_gap_index;
  wire framing_fault;
  wire overflow_fault;
  wire counters_saturated;

  integer got;
  reg signed [31:0] samples [0:3];
  reg [7:0] indices [0:3];

  i2s_rx #(
    .SAMPLE_BITS(8), .SLOT_EDGES(12), .MSB_DELAY(1), .INDEX_BITS(8),
    .CHANNEL_LEVEL(1'b0), .SAMPLE_FALLING(1'b0)
  ) dut (
    .bclk(bclk), .rst_n(rst_n), .capture_enable(capture_enable), .lrck(lrck), .sd(sd),
    .fifo_full(fifo_full), .fifo_wr_en(fifo_wr_en), .fifo_pcm(fifo_pcm), .fifo_index(fifo_index),
    .source_count(source_count), .drop_count(drop_count), .first_gap_index(first_gap_index),
    .framing_fault(framing_fault), .overflow_fault(overflow_fault),
    .counters_saturated(counters_saturated)
  );

  always #5 bclk = ~bclk;
  always @(posedge bclk) begin
    if (rst_n && fifo_wr_en && !fifo_full) begin
      samples[got] = fifo_pcm;
      indices[got] = fifo_index;
      got = got + 1;
    end
  end

  task drive_sample_bit(input bit value);
    begin
      @(negedge bclk); sd = value;
      @(posedge bclk); #1;
    end
  endtask

  task drive_slot(input bit level, input [7:0] value);
    integer k;
    begin
      @(negedge bclk); lrck = level;
      for (k = 0; k < 12; k = k + 1) begin
        if (k >= 1 && k <= 8) drive_sample_bit(value[8-k]);
        else begin
          // Each loop iteration represents exactly one BCLK sample edge.
          if (k == 0) sd = 1'b0;
          else @(negedge bclk) sd = (k[0]);
          @(posedge bclk); #1;
        end
      end
    end
  endtask

  initial begin
    got = 0;
    repeat (3) @(posedge bclk);
    rst_n = 1'b1;
    @(negedge bclk); lrck = 1'b1; capture_enable = 1'b1;
    // Acquisition begins at a stable LRCK level. The next edge starts the first complete slot.
    repeat (2) begin @(posedge bclk); #1; end
    drive_slot(1'b0, 8'h80);
    drive_slot(1'b1, 8'h55);
    fifo_full = 1'b1;
    drive_slot(1'b0, 8'h7f);
    fifo_full = 1'b0;
    drive_slot(1'b1, 8'haa);
    drive_slot(1'b0, 8'hff);
    capture_enable = 1'b0;
    repeat (2) @(posedge bclk);
    if (got != 2) $fatal(1, "expected two accepted selected-channel samples, got %0d", got);
    if (samples[0] !== -32'sd128 || indices[0] !== 8'd0)
      $fatal(1, "first I2S sample/sign/index mismatch");
    if (samples[1] !== -32'sd1 || indices[1] !== 8'd2)
      $fatal(1, "post-gap I2S sample/sign/index mismatch");
    if (source_count !== 8'd3 || drop_count !== 8'd1 || first_gap_index !== 8'd1)
      $fatal(1, "source/drop/gap accounting mismatch");
    if (!overflow_fault || framing_fault || counters_saturated)
      $fatal(1, "unexpected I2S diagnostic status");
    $display("PASS I2S W=8 channel selection, sign extension, padding, FIFO drop-new and source index");
    $finish;
  end

  initial begin
    #10000;
    $fatal(1, "I2S global timeout");
  end
endmodule

module tb_i2s_rx_w32_falling;
  reg bclk = 1'b0;
  reg rst_n = 1'b0;
  reg capture_enable = 1'b0;
  reg lrck = 1'b0;
  reg sd = 1'b0;
  reg fifo_full = 1'b0;
  wire fifo_wr_en;
  wire signed [31:0] fifo_pcm;
  wire [7:0] fifo_index;
  wire [7:0] source_count;
  wire [7:0] drop_count;
  wire [7:0] first_gap_index;
  wire framing_fault;
  wire overflow_fault;
  wire counters_saturated;
  integer got = 0;
  reg signed [31:0] samples [0:1];

  i2s_rx #(
    .SAMPLE_BITS(32), .SLOT_EDGES(36), .MSB_DELAY(2), .INDEX_BITS(8),
    .CHANNEL_LEVEL(1'b1), .SAMPLE_FALLING(1'b1)
  ) dut (
    .bclk(bclk), .rst_n(rst_n), .capture_enable(capture_enable), .lrck(lrck), .sd(sd),
    .fifo_full(fifo_full), .fifo_wr_en(fifo_wr_en), .fifo_pcm(fifo_pcm), .fifo_index(fifo_index),
    .source_count(source_count), .drop_count(drop_count), .first_gap_index(first_gap_index),
    .framing_fault(framing_fault), .overflow_fault(overflow_fault),
    .counters_saturated(counters_saturated)
  );

  always #5 bclk = ~bclk;
  always @(negedge bclk) begin
    if (rst_n && fifo_wr_en && !fifo_full) begin
      samples[got] = fifo_pcm;
      got = got + 1;
    end
  end

  task drive_sample_bit(input bit value);
    begin
      @(posedge bclk); sd = value;
      @(negedge bclk); #1;
    end
  endtask

  task drive_slot(input bit level, input [31:0] value);
    integer k;
    begin
      @(posedge bclk); lrck = level; sd = 1'b0;
      for (k = 0; k < 36; k = k + 1) begin
        if (k == 0) begin
          @(negedge bclk); #1;
        end else if (k >= 2 && k < 34) begin
          drive_sample_bit(value[33-k]);
        end else begin
          @(posedge bclk); sd = k[0];
          @(negedge bclk); #1;
        end
      end
    end
  endtask

  initial begin
    repeat (3) @(posedge bclk);
    rst_n = 1'b1;
    @(posedge bclk); lrck = 1'b0; capture_enable = 1'b1;
    repeat (2) @(negedge bclk);
    drive_slot(1'b1, 32'h80000000);
    drive_slot(1'b0, 32'h12345678);
    drive_slot(1'b1, 32'h7fffffff);
    capture_enable = 1'b0;
    repeat (2) @(negedge bclk);
    if (got != 2 || source_count !== 8'd2)
      $fatal(1, "falling-edge W=32 sample count mismatch");
    if (samples[0] !== 32'sh80000000 || samples[1] !== 32'sh7fffffff)
      $fatal(1, "falling-edge W=32 extreme sample mismatch");
    if (framing_fault || overflow_fault)
      $fatal(1, "valid W=32 falling-edge slots raised a fault");
    $display("PASS I2S falling-edge W=32 selected-channel extrema and delay");
    $finish;
  end

  initial begin
    #10000;
    $fatal(1, "falling-edge W=32 global timeout");
  end
endmodule

module i2s_frame_case #(parameter bit LATE = 1'b0) (output reg done = 1'b0);
  reg bclk = 1'b0;
  reg rst_n = 1'b0;
  reg capture_enable = 1'b0;
  reg lrck = 1'b1;
  reg sd = 1'b0;
  reg fifo_full = 1'b0;
  wire fifo_wr_en;
  wire signed [31:0] fifo_pcm;
  wire [7:0] fifo_index;
  wire [7:0] source_count;
  wire [7:0] drop_count;
  wire [7:0] first_gap_index;
  wire framing_fault;
  wire overflow_fault;
  wire counters_saturated;
  integer accepted = 0;

  i2s_rx #(
    .SAMPLE_BITS(8), .SLOT_EDGES(12), .MSB_DELAY(1), .INDEX_BITS(8),
    .CHANNEL_LEVEL(1'b0), .SAMPLE_FALLING(1'b0)
  ) dut (
    .bclk(bclk), .rst_n(rst_n), .capture_enable(capture_enable), .lrck(lrck), .sd(sd),
    .fifo_full(fifo_full), .fifo_wr_en(fifo_wr_en), .fifo_pcm(fifo_pcm), .fifo_index(fifo_index),
    .source_count(source_count), .drop_count(drop_count), .first_gap_index(first_gap_index),
    .framing_fault(framing_fault), .overflow_fault(overflow_fault),
    .counters_saturated(counters_saturated)
  );

  always #5 bclk = ~bclk;
  always @(posedge bclk) begin
    if (rst_n && fifo_wr_en) accepted = accepted + 1;
  end

  task idle_edge;
    begin @(negedge bclk); sd = 1'b0; @(posedge bclk); #1; end
  endtask

  initial begin
    repeat (3) @(posedge bclk);
    rst_n = 1'b1;
    @(negedge bclk); capture_enable = 1'b1; lrck = 1'b1;
    repeat (2) @(posedge bclk);
    // The first transition establishes e0 for a selected channel slot.
    @(negedge bclk); lrck = 1'b0;
    @(posedge bclk); #1;
    if (LATE) begin
      // One edge beyond the declared 12-edge slot is invalid before LRCK changes.
      repeat (11) idle_edge();
      idle_edge();
    end else begin
      // A boundary after e0 plus ten edges is one edge earlier than declared.
      repeat (10) idle_edge();
      @(negedge bclk); lrck = 1'b1;
      @(posedge bclk); #1;
    end
    if (!framing_fault)
      $fatal(1, "LRCK %s boundary was not diagnosed", LATE ? "late" : "early");
    if (source_count !== 8'd1 || accepted != 1)
      $fatal(1, "sample completed before malformed slot boundary was withdrawn");
    capture_enable = 1'b0;
    done = 1'b1;
    if (LATE)
      $display("PASS I2S late LRCK frame error after already completed sample");
    else
      $display("PASS I2S early LRCK frame error after already completed sample");
  end
endmodule

module tb_i2s_frame_errors;
  wire early_done;
  wire late_done;
  i2s_frame_case #(.LATE(1'b0)) early_case(early_done);
  i2s_frame_case #(.LATE(1'b1)) late_case(late_done);
  initial begin
    wait (early_done && late_done);
    $finish;
  end
  initial begin
    #10000;
    $fatal(1, "LRCK early/late frame test timeout");
  end
endmodule

