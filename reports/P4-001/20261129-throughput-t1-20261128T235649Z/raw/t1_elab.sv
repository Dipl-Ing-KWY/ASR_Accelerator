module t1_elab;
  compute_engine_top #(.M_ROWS(16), .N_COLS(32), .MAX_SLICE_K(64), .MAX_TOTAL_K(4096), .ACC_WIDTH(32), .DSP_MAPPING("yes"), .DSP_ROWS(12), .WEIGHT_MODE(2), .W4_EXTRA_PIPELINE(1'b1), .W4_TILE_PIPELINE(1'b1), .W4_CTRL_BANK_ROWS(4), .W4_CTRL_BANK_COLS(8)) candidate ();
  compute_engine_top #(.WEIGHT_MODE(1), .W4_EXTRA_PIPELINE(1'b1), .W4_TILE_PIPELINE(1'b1)) w4_v1 ();
  compute_engine_top #(.M_ROWS(4), .N_COLS(4), .WEIGHT_MODE(0), .MAC_PIPELINE(1'b0), .BROADCAST_OPERANDS(1'b0)) prototype ();
  compute_engine_top prototype_default ();
endmodule
