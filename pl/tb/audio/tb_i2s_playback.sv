`timescale 1ns/1ps

// External pin-level BFM for the frozen i2s_tx_serializer leaf contract.
// The checker does not inspect DUT state: it records codec rising-edge pins,
// public sent/terminal outputs, and the frame_valid/frame_ready handshake.
module tb_i2s_playback;
  reg clk = 1'b0;
  always #5 clk = ~clk;

  reg rst_n = 1'b0;
  reg run = 1'b0;
  reg stop = 1'b0;
  reg frame_valid = 1'b0;
  reg [31:0] frame_data = 32'b0;
  reg frame_last = 1'b0;
  wire frame_ready;
  reg lrck = 1'b1;
  wire sd;
  wire done;
  wire stopped;
  wire fault;
  wire [23:0] sent;

  reg capture_active = 1'b0;
  reg [31:0] words [0:15];
  reg last_flags [0:15];
  integer vector_count = 0;
  integer vector_fd = 0;
  integer trace_fd = 0;
  integer axis_fd = 0;
  integer trace_edge = 0;
  integer capture_edges = 0;
  integer slot_edges = 0;
  integer timeout_cycles = 0;
  integer scan_status = 0;
  integer index = 0;
  integer last_value = 0;
  integer poison_value = 0;
  reg [31:0] poison_data = 32'h2468_1357;
  reg [31:0] scanned_word = 32'b0;
  string vectors_path;
  string trace_base;
  string trace_path;
  string axis_path;

  i2s_tx_serializer dut (
    .clk(clk),
    .rst_n(rst_n),
    .lrck(lrck),
    .run(run),
    .stop(stop),
    .frame_valid(frame_valid),
    .frame_data(frame_data),
    .frame_last(frame_last),
    .frame_ready(frame_ready),
    .sd(sd),
    .done(done),
    .stopped(stopped),
    .fault(fault),
    .sent(sent)
  );

  // Independent codec clock-side LRCK BFM: 32 rising BCLK samples per slot,
  // update on the falling edge, begin reset-idle in right and enter left first.
  always @(negedge clk or negedge rst_n) begin
    if (!rst_n) begin
      lrck <= 1'b1;
      slot_edges <= 0;
    end else if (slot_edges == 31) begin
      lrck <= ~lrck;
      slot_edges <= 0;
    end else begin
      slot_edges <= slot_edges + 1;
    end
  end

  // Capture only public pins and handshakes. `capture_active` is testbench
  // intent, never derived from DUT counters or internal state.
  always @(posedge clk) begin
    if (!rst_n) begin
      trace_edge = 0;
      capture_edges = 0;
    end else begin
      if (capture_active) capture_edges = capture_edges + 1;
      if (axis_fd != 0)
        $fdisplay(axis_fd, "%0d,%0d,%0d,%08x,%0d",
          trace_edge, frame_valid, frame_ready, frame_data, frame_last);
      // Capture post-NBA sent/terminal status for this sampled rising edge.
      // AXIS handshake above is intentionally sampled pre-NBA.
      #1;
      if (trace_fd != 0)
        $fdisplay(trace_fd,
          "rising,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%08x,%0d",
          trace_edge, capture_active, lrck, sd, sent, done, stopped, fault,
          run, frame_valid, frame_data, frame_last);
      trace_edge = trace_edge + 1;
    end
  end

  task automatic open_trace(input string label);
    begin
      if (trace_fd != 0) $fclose(trace_fd);
      if (axis_fd != 0) $fclose(axis_fd);
      trace_path = {trace_base, "_", label, ".csv"};
      axis_path = {trace_base, "_", label, "_axis.csv"};
      trace_fd = $fopen(trace_path, "w");
      axis_fd = $fopen(axis_path, "w");
      if (trace_fd == 0 || axis_fd == 0) $fatal(1, "cannot open trace outputs");
      $fdisplay(trace_fd,
        "edge_type,rising_index,capture_active,lrck,sd,sent,done,stopped,fault,run,frame_valid,frame_data,frame_last");
      $fdisplay(axis_fd, "cycle,valid,ready,frame_data,frame_last");
    end
  endtask

  task automatic reset_case;
    begin
      @(negedge clk);
      rst_n = 1'b0;
      run = 1'b0;
      stop = 1'b0;
      frame_valid = 1'b0;
      frame_data = 32'b0;
      frame_last = 1'b0;
      capture_active = 1'b0;
      repeat (4) @(negedge clk);
      rst_n = 1'b1;
      @(negedge clk);
    end
  endtask

  task automatic start_first_frame(input [31:0] data, input bit is_last);
    begin
      @(negedge clk);
      frame_data = data;
      frame_last = is_last;
      frame_valid = 1'b1;
      run = 1'b1;
      wait (lrck == 1'b0);
      capture_active = 1'b1;
      @(posedge clk);
      if (!frame_ready || !frame_valid) $fatal(1, "first left-boundary frame was not accepted");
      @(negedge clk);
      frame_valid = 1'b0;
    end
  endtask

  task automatic send_frame(input [31:0] data, input bit is_last);
    integer wait_cycles;
    reg accepted;
    begin
      @(negedge clk);
      frame_data = data;
      frame_last = is_last;
      frame_valid = 1'b1;
      wait_cycles = 0;
      accepted = 1'b0;
      while (!accepted && wait_cycles < 10000) begin
        @(posedge clk);
        if (frame_ready) accepted = 1'b1;
        else wait_cycles = wait_cycles + 1;
      end
      if (!accepted) $fatal(1, "frame_ready timeout for %08x", data);
      @(negedge clk);
      frame_valid = 1'b0;
    end
  endtask

  task automatic wait_for_terminal(input integer terminal_kind);
    integer cycles;
    reg reached;
    begin
      cycles = 0;
      reached = 1'b0;
      while (!reached && cycles < 10000) begin
        @(posedge clk);
        #1;
        case (terminal_kind)
          0: reached = done;
          1: reached = fault;
          2: reached = stopped;
          default: $fatal(1, "invalid terminal kind");
        endcase
        cycles = cycles + 1;
      end
      if (!reached) $fatal(1, "timeout waiting for terminal kind %0d", terminal_kind);
    end
  endtask

  task automatic finish_trace;
    begin
      @(negedge clk);
      capture_active = 1'b0;
      run = 1'b0;
      stop = 1'b0;
      repeat (2) @(negedge clk);
      if (trace_fd != 0) begin $fclose(trace_fd); trace_fd = 0; end
      if (axis_fd != 0) begin $fclose(axis_fd); axis_fd = 0; end
    end
  endtask

  initial begin : run_tests
    string scenario;
    integer poison_ready_count;
    if (!$value$plusargs("VECTORS=%s", vectors_path))
      $fatal(1, "missing +VECTORS=<frame_data_hex frame_last file>");
    if (!$value$plusargs("TRACE_BASE=%s", trace_base))
      $fatal(1, "missing +TRACE_BASE=<path prefix>");
    poison_value = $value$plusargs("POISON=%h", poison_data);

    vector_fd = $fopen(vectors_path, "r");
    if (vector_fd == 0) $fatal(1, "cannot open vectors %0s", vectors_path);
    vector_count = 0;
    while (!$feof(vector_fd) && vector_count < 16) begin
      scan_status = $fscanf(vector_fd, "%h %d\n", scanned_word, last_value);
      if (scan_status == 2) begin
        words[vector_count] = scanned_word;
        last_flags[vector_count] = (last_value != 0);
        vector_count = vector_count + 1;
      end
    end
    $fclose(vector_fd);
    if (vector_count < 4 || !last_flags[vector_count-1])
      $fatal(1, "fixture must provide four frames and a final frame_last");

    if (!$value$plusargs("SCENARIO=%s", scenario)) scenario = "normal";

    if (scenario == "normal") begin
      reset_case();
      open_trace("normal");
      start_first_frame(words[0], 1'b0);
      send_frame(words[1], last_flags[1]);
      send_frame(words[2], last_flags[2]);
      send_frame(words[3], last_flags[3]);
      wait_for_terminal(0);
      if (fault || stopped) $fatal(1, "normal drain ended in fault/stop");
      if (sent != 4) $fatal(1, "normal sent count expected 4, got %0d", sent);
      // A nonzero poison beat after TLAST must never be accepted or serialized.
      @(negedge clk);
      capture_active = 1'b0;
      frame_data = poison_data;
      frame_last = 1'b0;
      frame_valid = 1'b1;
      poison_ready_count = 0;
      repeat (4) begin
        @(posedge clk); #1;
        if (frame_ready) poison_ready_count = poison_ready_count + 1;
      end
      if (poison_ready_count != 0) $fatal(1, "frame_ready accepted post-TLAST poison");
      finish_trace();
    end else if (scenario == "empty_before_tlast") begin
      reset_case();
      open_trace("empty_before_tlast");
      start_first_frame(words[0], 1'b0);
      wait_for_terminal(1);
      if (done || stopped || sent != 1) $fatal(1, "underrun must fault with one sent frame and no done");
      finish_trace();
    end else if (scenario == "stop_wins_on_final") begin
      reset_case();
      open_trace("stop_wins_on_final");
      start_first_frame(words[0], 1'b1);
      while (capture_edges < 18) @(posedge clk);
      @(negedge clk);
      stop = 1'b1;
      wait_for_terminal(2);
      if (done || fault || sent != 1) $fatal(1, "stop must complete current frame without natural done");
      finish_trace();
    end else begin
      $fatal(1, "unknown scenario %0s", scenario);
    end

    $display("PASS: i2s_tx_serializer %0s", scenario);
    $finish;
  end
endmodule
