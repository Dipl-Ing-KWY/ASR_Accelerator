`timescale 1ns/1ps
`default_nettype none

// Independent S05/S06 testbench. Expected result words are created from the
// stimulus tuple and coordinates in this bench; the DUT is never used to make
// the expected sequence or packed AXIS payload.
module tb_m7_result_tx;
  logic clk_compute = 1'b0;
  always #5 clk_compute = ~clk_compute;

  logic rst_compute = 1'b1;
  logic cancel = 1'b0;
  logic start_valid = 1'b0;
  wire start_ready;
  logic [31:0] start_tag = '0;
  logic [15:0] start_m_valid = '0, start_n_valid = '0;
  logic result_valid = 1'b0;
  wire result_ready;
  logic [31:0] result_tag = '0;
  logic [15:0] result_row = '0, result_col = '0;
  logic [31:0] result_value = '0;
  logic result_last = 1'b0;
  wire all_results_received, all_results_ready, store_fault;
  wire [6:0] result_words;
  wire store_rd_valid;
  wire [63:0] store_rd_data;
  wire store_quiescent;

  logic tx_start_valid = 1'b0;
  wire tx_start_ready;
  logic [6:0] tx_start_words = '0;
  wire tx_rd_en;
  wire [4:0] tx_rd_pair_addr;
  wire tx_valid;
  logic tx_ready = 1'b0;
  wire [63:0] tx_data;
  wire [7:0] tx_keep;
  wire tx_last;
  wire [8:0] tx_bytes;
  wire tx_done, tx_fault, tx_quiescent;

  result_store u_store (
    .clk_compute, .rst_compute, .cancel,
    .start_valid, .start_ready, .start_tag, .start_m_valid, .start_n_valid,
    .result_valid, .result_ready, .result_tag, .result_row, .result_col,
    .result_value, .result_last, .all_results_received, .all_results_ready,
    .result_words, .rd_en(tx_rd_en), .rd_pair_addr(tx_rd_pair_addr),
    .rd_valid(store_rd_valid), .rd_data(store_rd_data),
    .release_work(1'b0), .fault(store_fault), .quiescent(store_quiescent)
  );

  axis_tx_packer u_tx (
    .clk_compute, .rst_compute, .cancel,
    .start_valid(tx_start_valid), .start_ready(tx_start_ready),
    .start_words(tx_start_words), .rd_en(tx_rd_en), .rd_pair_addr(tx_rd_pair_addr),
    .rd_valid(store_rd_valid), .rd_data(store_rd_data),
    .m_axis_tvalid(tx_valid), .m_axis_tready(tx_ready), .m_axis_tdata(tx_data),
    .m_axis_tkeep(tx_keep), .m_axis_tlast(tx_last), .tx_bytes,
    .tx_done, .fault(tx_fault), .quiescent(tx_quiescent)
  );

  logic [31:0] expected [0:63];
  integer checks = 0;
  integer transactions = 0;
  integer stalls = 0;
  integer errors = 0;
  integer cancels = 0;

  function automatic [31:0] oracle_word(input [31:0] tag, input integer index);
    begin
      // Deterministic synthetic words; every index and tag changes the value.
      oracle_word = tag ^ (32'h9e37_79b9 * (index + 1)) ^ (32'h0102_0304 + index);
    end
  endfunction

  task automatic tick;
    begin @(posedge clk_compute); #1; end
  endtask

  task automatic reset_all;
    begin
      @(negedge clk_compute);
      rst_compute = 1'b1; cancel = 1'b0;
      start_valid = 1'b0; result_valid = 1'b0; tx_start_valid = 1'b0;
      tx_ready = 1'b0;
      tick();
      @(negedge clk_compute); rst_compute = 1'b0;
      tick();
    end
  endtask

  task automatic start_store(input [31:0] tag, input integer m, input integer n);
    begin
      @(negedge clk_compute);
      start_tag = tag; start_m_valid = m; start_n_valid = n; start_valid = 1'b1;
      if (!start_ready) $fatal(1, "start_store: expected idle ready");
      tick();
      @(negedge clk_compute); start_valid = 1'b0;
      #1;
      if (result_words !== (m*n)) $fatal(1, "word count mismatch got=%0d expected=%0d", result_words, m*n);
      checks = checks + 1;
    end
  endtask

  task automatic send_legal(input [31:0] tag, input integer m, input integer n,
                            input integer index);
    begin
      @(negedge clk_compute);
      result_tag = tag; result_row = index / n; result_col = index % n;
      result_value = expected[index]; result_last = (index == (m*n-1));
      result_valid = 1'b1;
      while (!result_ready) @(negedge clk_compute);
      tick();
      @(negedge clk_compute); result_valid = 1'b0;
      checks = checks + 1;
    end
  endtask

  task automatic run_shape(input integer m, input integer n, input [31:0] tag,
                           input integer stall_beats);
    integer i, pairs, expected_bytes, stall_i;
    reg [63:0] pair_expected;
    reg [7:0] keep_expected;
    reg last_expected;
    reg [63:0] held_data;
    reg [7:0] held_keep;
    reg held_last;
    begin
      reset_all();
      start_store(tag, m, n);
      for (i=0; i<m*n; i=i+1) expected[i] = oracle_word(tag, i);
      for (i=0; i<m*n; i=i+1) send_legal(tag, m, n, i);
      if (!all_results_received) $fatal(1, "shape %0dx%0d missing received completion", m, n);
      if (all_results_ready) $fatal(1, "shape %0dx%0d committed early", m, n);
      tick();
      if (!all_results_ready) $fatal(1, "shape %0dx%0d missing commit completion", m, n);
      checks = checks + 2;

      pairs = (m*n + 1) / 2;
      expected_bytes = m*n*4;
      @(negedge clk_compute);
      tx_start_words = m*n; tx_start_valid = 1'b1;
      if (!tx_start_ready) $fatal(1, "shape %0dx%0d tx not ready", m, n);
      tick();
      @(negedge clk_compute); tx_start_valid = 1'b0;

      for (i=0; i<pairs; i=i+1) begin
        pair_expected = {32'b0, expected[2*i]};
        if ((2*i+1) < m*n) pair_expected[63:32] = expected[2*i+1];
        keep_expected = ((2*i+1) < m*n) ? 8'hff : 8'h0f;
        last_expected = (i == pairs-1);
        tx_ready = 1'b0;
        while (!tx_valid) tick();
        #1;
        if ({tx_data,tx_keep,tx_last} !== {pair_expected,keep_expected,last_expected})
          $fatal(1, "shape %0dx%0d beat %0d mismatch got=%h/%h/%b expected=%h/%h/%b",
                 m,n,i,tx_data,tx_keep,tx_last,pair_expected,keep_expected,last_expected);
        held_data = tx_data; held_keep = tx_keep; held_last = tx_last;
        stall_i = (i < stall_beats) ? 2 : 0;
        repeat (stall_i) begin
          tick();
          if (!tx_valid || tx_data !== held_data || tx_keep !== held_keep || tx_last !== held_last)
            $fatal(1, "AXIS beat changed during stall shape=%0dx%0d beat=%0d",m,n,i);
          stalls = stalls + 1;
        end
        @(negedge clk_compute); tx_ready = 1'b1;
        tick();
        checks = checks + 1;
        if (i == pairs-1) begin
          if (!tx_done) $fatal(1, "missing final tx_done shape=%0dx%0d",m,n);
          if (tx_bytes !== expected_bytes) $fatal(1, "tx byte count got=%0d expected=%0d",tx_bytes,expected_bytes);
        end else if (tx_done) $fatal(1, "early tx_done shape=%0dx%0d beat=%0d",m,n,i);
        @(negedge clk_compute); tx_ready = 1'b0;
      end
      if (tx_bytes !== expected_bytes) $fatal(1, "final byte count got=%0d expected=%0d",tx_bytes,expected_bytes);
      transactions = transactions + 1;
      $display("PASS shape=%0dx%0d words=%0d pairs=%0d bytes=%0d stalls=%0d",m,n,m*n,pairs,expected_bytes,stall_beats);
    end
  endtask

  task automatic continuous_result_ready_payload_toggle;
    reg [31:0] tag;
    reg [63:0] want_data;
    reg [7:0] want_keep;
    reg want_last;
    integer i;
    begin
      reset_all();
      tag = 32'hc011_1de5;
      for (i=0; i<3; i=i+1) expected[i] = oracle_word(tag, i);
      start_store(tag,1,3);

      // Keep VALID high across adjacent transfers. On the second transfer edge,
      // the first result is still pending and must commit while the next
      // payload is accepted. READY must not depend on the changing payload.
      @(negedge clk_compute);
      result_valid=1'b1; result_tag=tag; result_row=0; result_col=0;
      result_value=expected[0]; result_last=1'b0;
      #1;
      if (!result_ready) $fatal(1,"continuous result 0 was not ready");
      tick();

      @(negedge clk_compute);
      result_tag=tag; result_row=0; result_col=1;
      result_value=expected[1]; result_last=1'b0;
      #1;
      if (!result_ready) $fatal(1,"READY dropped with pending write when payload changed to result 1");
      tick();

      @(negedge clk_compute);
      result_tag=tag; result_row=0; result_col=2;
      result_value=expected[2]; result_last=1'b1;
      #1;
      if (!result_ready) $fatal(1,"READY dropped with pending write when payload changed to result 2");
      tick();
      if (!all_results_received || all_results_ready)
        $fatal(1,"continuous result acceptance/commit boundary mismatch after third fire");

      @(negedge clk_compute); result_valid=1'b0;
      tick();
      if (!all_results_ready || store_fault)
        $fatal(1,"continuous result writes failed to commit cleanly");

      @(negedge clk_compute); tx_start_words=3; tx_start_valid=1'b1;
      if (!tx_start_ready) $fatal(1,"continuous result follow-up TX not ready");
      tick();
      @(negedge clk_compute); tx_start_valid=1'b0;
      for (i=0; i<2; i=i+1) begin
        if (i == 0) begin
          want_data = {expected[1],expected[0]}; want_keep=8'hff; want_last=1'b0;
        end else begin
          want_data = {32'b0,expected[2]}; want_keep=8'h0f; want_last=1'b1;
        end
        tx_ready=1'b0;
        while (!tx_valid) tick();
        #1;
        if ({tx_data,tx_keep,tx_last} !== {want_data,want_keep,want_last})
          $fatal(1,"continuous result packed read mismatch beat=%0d",i);
        @(negedge clk_compute); tx_ready=1'b1;
        tick();
        if (i == 1) begin
          if (!tx_done || tx_bytes !== 9'd12)
            $fatal(1,"continuous result TX completion/byte count mismatch");
        end else if (tx_done) $fatal(1,"continuous result TX completed early");
        @(negedge clk_compute); tx_ready=1'b0;
      end
      checks=checks+6;
      transactions=transactions+1;
      $display("PASS continuous_valid_pending_commit_payload_toggle");
    end
  endtask

  task automatic bad_result(input integer mode);
    reg [31:0] tag;
    integer m,n,index;
    begin
      reset_all(); tag = 32'hbada_0000 + mode; m=2; n=2; index=(mode==4) ? 3 : 0;
      start_store(tag,m,n);
      @(negedge clk_compute);
      result_valid=1'b1; result_tag=tag; result_row=index/n; result_col=index%n;
      result_value=oracle_word(tag,index); result_last=(index==(m*n-1));
      case (mode)
        0: result_tag = tag ^ 32'h1;
        1: result_row = result_row + 1'b1;
        2: result_col = result_col + 1'b1;
        3: result_last = 1'b1; // early last
        4: result_last = 1'b0; // missing final last
      endcase
      if (!result_ready) $fatal(1,"bad_result: receiver not ready before malformed handshake");
      tick();
      @(negedge clk_compute); result_valid=1'b0;
      tick();
      if (!store_fault || all_results_received || all_results_ready || result_ready)
        $fatal(1,"malformed result mode=%0d was not rejected",mode);
      if (!store_quiescent) $fatal(1,"malformed result mode=%0d did not drain",mode);
      checks=checks+1; errors=errors+1;
      $display("PASS rejected_result mode=%0d",mode);
    end
  endtask

  task automatic cancel_pending_write;
    reg [31:0] tag;
    begin
      reset_all(); tag=32'hca11_ce11; start_store(tag,1,1);
      @(negedge clk_compute); result_valid=1'b1; result_tag=tag;
      result_row=0; result_col=0; result_value=oracle_word(tag,0); result_last=1;
      if (!result_ready) $fatal(1,"cancel write setup not ready");
      tick();
      @(negedge clk_compute); result_valid=1'b0; cancel=1'b1;
      tick();
      @(negedge clk_compute); cancel=1'b0;
      tick();
      if (all_results_received || all_results_ready || !store_quiescent)
        $fatal(1,"cancel failed to discard pending result write");
      checks=checks+1; cancels=cancels+1;
      $display("PASS cancel_pending_write");
    end
  endtask

  task automatic cancel_pending_read;
    integer i;
    reg [31:0] tag;
    begin
      reset_all(); tag=32'hca11_ce12; start_store(tag,1,1); expected[0]=oracle_word(tag,0);
      send_legal(tag,1,1,0); tick();
      @(negedge clk_compute); tx_start_words=1; tx_start_valid=1;
      tick();
      @(negedge clk_compute); tx_start_valid=0;
      // Let the packer issue rd_en; at the next sampled edge S05 returns the
      // one-cycle response while the packer still owns an outstanding read.
      while (!tx_rd_en) tick();
      tick();
      if (!store_rd_valid) $fatal(1,"cancel read setup did not create response");
      @(negedge clk_compute); cancel=1;
      tick();
      @(negedge clk_compute); cancel=0;
      tick();
      if (tx_valid || tx_done || !tx_quiescent) $fatal(1,"cancelled read created output or failed to drain");
      checks=checks+1; cancels=cancels+1;
      $display("PASS cancel_pending_read");
    end
  endtask

  task automatic cancel_stalled_beat(input bit ready_on_cancel);
    reg [31:0] tag;
    reg [63:0] held_data;
    reg [7:0] held_keep;
    reg held_last;
    begin
      reset_all(); tag=ready_on_cancel ? 32'hca11_ce14 : 32'hca11_ce13;
      start_store(tag,1,1); expected[0]=oracle_word(tag,0);
      send_legal(tag,1,1,0); tick();
      @(negedge clk_compute); tx_start_words=1; tx_start_valid=1;
      tick();
      @(negedge clk_compute); tx_start_valid=0; tx_ready=0;
      while (!tx_valid) tick();
      #1; held_data=tx_data; held_keep=tx_keep; held_last=tx_last;
      repeat (2) begin
        tick();
        if (!tx_valid || tx_data !== held_data || tx_keep !== held_keep || tx_last !== held_last)
          $fatal(1,"stalled beat changed before cancel");
      end
      @(negedge clk_compute); cancel=1; tx_ready=ready_on_cancel;
      if (tx_data !== held_data || tx_keep !== held_keep || tx_last !== held_last)
        $fatal(1,"cancel changed promised beat before edge");
      tick();
      @(negedge clk_compute); cancel=0; tx_ready=0;
      repeat (2) tick();
      if (tx_done) $fatal(1,"cancelled stalled frame reported tx_done");
      if (ready_on_cancel) begin
        if (tx_valid || tx_bytes !== 9'd4 || !tx_quiescent)
          $fatal(1,"cancel+ready edge did not drain exactly one odd beat");
      end else begin
        if (!tx_valid || tx_data !== held_data || tx_keep !== held_keep || tx_last !== held_last)
          $fatal(1,"cancelled stalled beat was not held");
        @(negedge clk_compute); tx_ready=1;
        tick();
        @(negedge clk_compute); tx_ready=0;
        if (tx_bytes !== 9'd4 || tx_done || !tx_quiescent)
          $fatal(1,"post-cancel beat drain accounting mismatch");
      end
      checks=checks+1; cancels=cancels+1;
      $display("PASS cancel_stalled_beat ready_on_cancel=%0d",ready_on_cancel);
    end
  endtask

  initial begin
    run_shape(1,1,32'h1010_0001,1);
    run_shape(1,8,32'h1010_0002,1);
    run_shape(2,3,32'h1010_0003,1);
    run_shape(3,2,32'h1010_0004,1);
    run_shape(3,3,32'h1010_0005,2);
    run_shape(8,8,32'h1010_0006,3);
    continuous_result_ready_payload_toggle();
    bad_result(0); bad_result(1); bad_result(2); bad_result(3); bad_result(4);
    cancel_pending_write();
    cancel_pending_read();
    cancel_stalled_beat(1'b0);
    cancel_stalled_beat(1'b1);
    $display("PASS all checks=%0d transactions=%0d stalls=%0d bad_cases=%0d cancels=%0d",
             checks,transactions,stalls,errors,cancels);
    $finish;
  end
endmodule

`default_nettype wire
