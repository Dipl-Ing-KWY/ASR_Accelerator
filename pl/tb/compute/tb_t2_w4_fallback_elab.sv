`timescale 1ns/1ps
module tb_t2_w4_fallback_elab;
  reg clk=0, rst=1, clear_acc=0, flush=0, in_valid=0;
  reg [8:0] a=0;
  reg [3:0] w=0;
  reg [8:0] in_a=0;
  reg [8:0] in_b=0;
  reg [7:0] raw_b=0;
  reg [0:0] row_mask=1;
  reg [0:0] col_mask=1;
  wire [31:0] out_default, out_k_over, out_width_over;
  wire [39:0] out40;
  always #5 clk=~clk;
  m8_w4_broadcast_array #(.M_ROWS(1),.N_COLS(1),.ACC_WIDTH(32),.NARROW_ACC(0),.MAX_TOTAL_K(4096)) dflt (
   .clk(clk),.rst_compute(rst),.clear_acc(clear_acc),.flush(flush),.in_valid(in_valid),.in_a(in_a),.in_b(in_b),.raw_b(raw_b),.row_mask(row_mask),.col_mask(col_mask),.accumulators(out_default));
  m8_w4_broadcast_array #(.M_ROWS(1),.N_COLS(1),.ACC_WIDTH(32),.NARROW_ACC(1),.MAX_TOTAL_K(4097)) over_k (
   .clk(clk),.rst_compute(rst),.clear_acc(clear_acc),.flush(flush),.in_valid(in_valid),.in_a(in_a),.in_b(in_b),.raw_b(raw_b),.row_mask(row_mask),.col_mask(col_mask),.accumulators(out_k_over));
  m8_w4_broadcast_array #(.M_ROWS(1),.N_COLS(1),.ACC_WIDTH(40),.NARROW_ACC(1),.MAX_TOTAL_K(4096)) over_width (
   .clk(clk),.rst_compute(rst),.clear_acc(clear_acc),.flush(flush),.in_valid(in_valid),.in_a(in_a),.in_b(in_b),.raw_b(raw_b),.row_mask(row_mask),.col_mask(col_mask),.accumulators(out40));
  m8_w4_broadcast_array #(.M_ROWS(1),.N_COLS(1),.ACC_WIDTH(32),.NARROW_ACC(1),.MAX_TOTAL_K(4096)) enabled (
   .clk(clk),.rst_compute(rst),.clear_acc(clear_acc),.flush(flush),.in_valid(in_valid),.in_a(in_a),.in_b(in_b),.raw_b(raw_b),.row_mask(row_mask),.col_mask(col_mask),.accumulators(out_width_over));
  initial begin #1; $display("PASS fallback elaboration combinations default32, opt-in K4097/32, opt-in K4096/40, opt-in K4096/32"); $finish; end
endmodule
