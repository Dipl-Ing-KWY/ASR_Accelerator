`timescale 1ns/1ps

// Synthetic codec model; no claim about real ES8388 or board electrical timing.
module tb_es8388_board_smoke;
  localparam [31:0] PASS_SIG = 32'h4d314144;
  localparam integer TIMEOUT = 130000000; // 2.6 s at 50 MHz
  reg clk = 0, start = 0;
  reg aud_bclk = 0, aud_lrc = 1, aud_adcdat = 0, clock_enable = 0;
  tri1 aud_scl, aud_sda;
  reg slave_low = 0;
  assign aud_sda = slave_low ? 1'b0 : 1'bz;
  wire done, pass;
  wire [31:0] signature, sample_count, first_sample, last_sample, diagnostics;
  always #10 clk = ~clk;
  // 3.072 MHz BCLK, 64 edges/frame = 48 kHz LRCK.
  always #162.760417 if (clock_enable) aud_bclk = ~aud_bclk; else aud_bclk = 0;
  integer slot_edge = 31;
  reg [23:0] pcm = 24'h345678;
  always @(negedge aud_bclk) begin
    if (slot_edge == 31) begin
      slot_edge = 0;
      aud_lrc = ~aud_lrc;
      if (aud_lrc == 0) pcm = (pcm == 24'h345678) ? 24'hcba987 : 24'h345678;
      aud_adcdat = 0;
    end else begin
      slot_edge = slot_edge + 1;
      if (slot_edge <= 24) aud_adcdat = pcm[24-slot_edge];
      else aud_adcdat = 0;
    end
  end

  // 160 ms watchdog still includes the real 100 ms analogue-settle interval.
  es8388_board_smoke #(.WATCHDOG_CYCLES(8000000)) dut (
    .clk(clk), .start(start), .aud_bclk(aud_bclk), .aud_lrc(aud_lrc),
    .aud_adcdat(aud_adcdat), .aud_scl(aud_scl), .aud_sda(aud_sda),
    .done(done), .pass(pass), .signature(signature),
    .sample_count(sample_count), .first_sample(first_sample), .last_sample(last_sample),
    .diagnostics(diagnostics)
  );

  // Decode START, 8-bit bytes, ninth-clock ACK, and STOP from the bus itself.
  // The model drives only low or high impedance, including during ACK.
  reg active = 0, nack_mode = 0, nacked = 0;
  reg [7:0] shift = 0, address_byte = 0, reg_byte = 0;
  integer bit_number = 0, byte_number = 0, starts = 0, stops = 0;
  integer writes = 0;
  reg [15:0] seen = 0;
  reg saw_power_f3 = 0, saw_power_55 = 0;
  function automatic [15:0] expected_write(input integer index);
    case (index)
      0: expected_write=16'h02f3; 1: expected_write=16'h04c0;
      2: expected_write=16'h1936; 3: expected_write=16'h0884;
      4: expected_write=16'h2bc0; 5: expected_write=16'h0005;
      6: expected_write=16'h0140; 7: expected_write=16'h0300;
      8: expected_write=16'h0944; 9: expected_write=16'h0af0;
      10: expected_write=16'h0b02; 11: expected_write=16'h0c00;
      12: expected_write=16'h0d02; 13: expected_write=16'h1802;
      14: expected_write=16'h1000; 15: expected_write=16'h1100;
      16: expected_write=16'h0f30; 17: expected_write=16'h0255;
      default: expected_write=16'hxxxx;
    endcase
  endfunction

  always @(negedge aud_sda) begin
    if (aud_scl === 1'b1) begin
      if (active) $fatal(1, "unexpected repeated I2C START");
      active = 1; starts = starts + 1;
      bit_number = 0; byte_number = 0; shift = 0;
    end
  end
  always @(posedge aud_sda) begin
    if (aud_scl === 1'b1 && active) begin
      if ((bit_number != 0 && !(bit_number == 1 && shift == 0)) || (byte_number != 3 && !(nack_mode && nacked && byte_number == 1)))
        $fatal(1, "malformed I2C STOP: bytes=%0d bit=%0d", byte_number, bit_number);
      active = 0; stops = stops + 1;
    end
  end
  always @(posedge aud_scl) begin
    if (active) begin
      if (bit_number < 8) begin
        if (aud_sda !== 1'b0 && aud_sda !== 1'b1) $fatal(1, "invalid I2C data level");
        shift = {shift[6:0], aud_sda};
        bit_number = bit_number + 1;
      end else begin
        if (nack_mode && !nacked) begin
          if (aud_sda !== 1'b1) $fatal(1, "NACK clock not released");
          nacked = 1;
        end else if (aud_sda !== 1'b0) $fatal(1, "ACK clock not low");
        case (byte_number)
          0: begin address_byte = shift; if (shift !== 8'h20) $fatal(1, "wrong I2C address/RW %h", shift); end
          1: reg_byte = shift;
          2: begin
            if (writes >= 18 || {reg_byte, shift} !== expected_write(writes))
              $fatal(1, "wrong I2C write %0d: %h:%h expected %h", writes, reg_byte, shift, expected_write(writes));
            writes = writes + 1;
            case (reg_byte)
              8'h08: if (shift == 8'h84) seen[0] = 1;
              8'h02: begin if (shift == 8'hf3) saw_power_f3 = 1; if (shift == 8'h55 && saw_power_f3 && seen == 16'hffff) saw_power_55 = 1; end
              8'h0a: if (shift == 8'hf0) seen[1] = 1;
              8'h0b: if (shift == 8'h02) seen[2] = 1;
              8'h0c: if (shift == 8'h00) seen[3] = 1;
              8'h0d: if (shift == 8'h02) seen[4] = 1;
              8'h0f: if (shift == 8'h30) seen[5] = 1;
              8'h19: begin if (shift !== 8'h36) $fatal(1, "DAC unmuted"); seen[6] = 1; end
              8'h04: begin if (shift !== 8'hc0) $fatal(1, "DAC powered on"); seen[7] = 1; end
              8'h2b: if (shift == 8'hc0) seen[8] = 1;
              8'h00: if (shift == 8'h05) seen[9] = 1;
              8'h01: if (shift == 8'h40) seen[10] = 1;
              8'h03: if (shift == 8'h00) seen[11] = 1;
              8'h09: if (shift == 8'h44) seen[12] = 1;
              8'h10: if (shift == 8'h00) seen[13] = 1;
              8'h11: if (shift == 8'h00) seen[14] = 1;
              8'h18: if (shift == 8'h02) seen[15] = 1;
            endcase
            if ((reg_byte == 8'h0a || reg_byte == 8'h0b || reg_byte == 8'h0c || reg_byte == 8'h0d || reg_byte == 8'h0f) && !saw_power_f3)
              $fatal(1, "ADC setup occurred before R02=F3");
            if (reg_byte == 8'h18 && shift !== 8'h02) $fatal(1, "wrong DAC control");
          end
          default: $fatal(1, "too many I2C bytes before STOP");
        endcase
        byte_number = byte_number + 1; bit_number = 0; shift = 0;
      end
    end
  end
  always @(negedge aud_scl) begin
    if (active && bit_number == 8) slave_low = !(nack_mode && !nacked);
    else slave_low = 0;
  end

  // mode 0: no BCLK from before START; 1: normal; 2: address NACK.
  task run_case(input integer run_id, input integer mode);
    integer cycles, i;
    reg [31:0] held_signature, held_count, held_first, held_last;
    begin
      @(negedge clk); start = 0;
      clock_enable = (mode != 0);
      repeat (8) begin @(posedge clk); #1; if (done !== 0) $fatal(1, "reset did not clear done"); end
      if (active || aud_scl !== 1'b1 || aud_sda !== 1'b1) $fatal(1, "bus not idle at restart");
      nack_mode = (mode == 2); nacked = 0; starts = 0; stops = 0; writes = 0;
      seen = 0; saw_power_f3 = 0; saw_power_55 = 0;
      @(negedge clk); start = 1;
      cycles = 0;
      while (done !== 1'b1 && cycles < TIMEOUT) begin
        @(posedge clk); #1; cycles = cycles + 1;
        if (done !== 0 && done !== 1) $fatal(1, "unknown done");
      end
      if (done !== 1'b1) $fatal(1, "run %0d timed out", run_id);
      if (active || starts != stops || starts == 0) $fatal(1, "I2C transaction incomplete");
      if (diagnostics[25:24] !== 2'b11 || diagnostics[10:0] !== 11'b0 || aud_scl !== 1 || aud_sda !== 1)
        $fatal(1, "bad bus/reserved diagnostics %h", diagnostics);
      if (mode == 2) begin
        if (!nacked || pass !== 0 || signature === PASS_SIG) $fatal(1, "NACK did not produce failure");
        if (diagnostics[31:29] !== 3'b010 || diagnostics[23:11] !== {4'd13,5'd0,3'd0,1'b0} || signature[31:24] !== 8'he1)
          $fatal(1, "bad NACK diagnostics %h signature %h", diagnostics, signature);
      end else if (mode == 0) begin
        if (pass !== 0 || signature !== 32'he5000000 || sample_count !== 0 ||
            diagnostics[31:29] !== 3'b101 || diagnostics[28] !== 0 ||
            diagnostics[23:11] !== {4'd13,5'd17,3'd0,1'b0} || writes != 18)
          $fatal(1, "bad no-clock result sig=%h count=%0d diagnostics=%h writes=%0d", signature, sample_count, diagnostics, writes);
      end else begin
        if (pass !== 1 || signature !== PASS_SIG) $fatal(1, "run %0d failed: sig=%h count=%0d", run_id, signature, sample_count);
        if (diagnostics[31:26] !== 6'b101111 || diagnostics[23:11] !== {4'd13,5'd17,3'd3,1'b1})
          $fatal(1, "bad active clock/data diagnostics %h", diagnostics);
        if (writes != 18 || seen !== 16'hffff || !saw_power_55) $fatal(1, "missing codec config: seen=%h power=%b%b", seen, saw_power_f3, saw_power_55);
        if (sample_count < 256 || first_sample === last_sample || (first_sample !== 32'h00345678 && first_sample !== 32'hffcba987) ||
            (last_sample !== 32'h00345678 && last_sample !== 32'hffcba987))
          $fatal(1, "bad captured PCM: count=%0d first=%h last=%h", sample_count, first_sample, last_sample);
      end
      held_signature = signature; held_count = sample_count; held_first = first_sample; held_last = last_sample;
      for (i = 0; i < 32; i = i + 1) begin
        @(posedge clk); #1;
        if (done !== 1 || pass !== (mode == 1) || signature !== held_signature ||
            sample_count !== held_count || first_sample !== held_first || last_sample !== held_last)
          $fatal(1, "run %0d completion was not sticky", run_id);
      end
      $display("run %0d mode=%0d after %0d cycles, I2C writes=%0d, samples=%0d diagnostics=%h", run_id, mode, cycles, writes, sample_count, diagnostics);
    end
  endtask
  initial begin
    run_case(1, 0);
    run_case(2, 1);
    run_case(3, 2);
    run_case(4, 1);
    $display("PASS: physical ES8388 smoke wrapper with synthetic codec model");
    $finish;
  end
endmodule
