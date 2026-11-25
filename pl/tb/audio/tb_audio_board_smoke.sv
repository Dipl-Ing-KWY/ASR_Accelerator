`timescale 1ns/1ps

// Black-box checks for the synthetic board smoke wrapper. This does not
// substitute for independent I2S/PCM or physical-board verification.
module tb_audio_board_smoke;
  localparam integer TIMEOUT_CYCLES = 1000000;
  localparam [31:0] PASS_SIGNATURE = 32'h4d315041;

  reg clk = 1'b0;
  reg start = 1'b0;
  wire done;
  wire pass;
  wire [31:0] signature;

  always #10 clk = ~clk; // 50 MHz

  audio_board_smoke dut (
    .clk(clk), .start(start), .done(done), .pass(pass),
    .signature(signature)
  );

  task run_once;
    input integer run_number;
    integer cycles;
    integer hold_cycle;
    begin
      // Drive inputs away from the active edge and sample after NBA updates.
      @(negedge clk);
      start = 1'b0;
      repeat (4) begin
        @(posedge clk); #1;
        if (done !== 1'b0)
          $fatal(1, "run %0d: done did not clear while start was low", run_number);
      end
      @(negedge clk);
      start = 1'b1;
      cycles = 0;
      while (done !== 1'b1 && cycles < TIMEOUT_CYCLES) begin
        @(posedge clk); #1;
        cycles = cycles + 1;
        if (done !== 1'b0 && done !== 1'b1)
          $fatal(1, "run %0d: done is unknown at cycle %0d", run_number, cycles);
      end
      if (done !== 1'b1)
        $fatal(1, "run %0d: timed out after %0d cycles", run_number, cycles);
      if (pass !== 1'b1 || signature !== PASS_SIGNATURE)
        $fatal(1, "run %0d: completion failed: pass=%b signature=%h", run_number, pass, signature);

      // Completion and its result must remain observable until restart.
      for (hold_cycle = 0; hold_cycle < 32; hold_cycle = hold_cycle + 1) begin
        @(posedge clk); #1;
        if (done !== 1'b1 || pass !== 1'b1 || signature !== PASS_SIGNATURE)
          $fatal(1, "run %0d: result changed after completion", run_number);
      end
      $display("run %0d PASS in %0d cycles; result held for 32 cycles", run_number, cycles);
    end
  endtask

  initial begin
    run_once(1);
    run_once(2);
    $display("PASS: tb_audio_board_smoke (synthetic wrapper only)");
    $finish;
  end
endmodule
