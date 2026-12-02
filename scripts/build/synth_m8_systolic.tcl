# Run out of context with the synthetic profile values supplied as Tcl args.
if {$argc < 7 || $argc > 13} {
    error {expected part rows cols max_slice_k max_total_k acc_width clock_period_ns ?dsp_rows? ?mac_pipeline? ?broadcast_operands? ?weight_mode? ?w4_extra_pipeline? ?w4_tile_pipeline?}
}
lassign $argv part rows cols max_slice_k max_total_k acc_width clock_period_ns dsp_rows mac_pipeline broadcast_operands weight_mode w4_extra_pipeline w4_tile_pipeline
set root [file normalize [file join [file dirname [info script]] ../..]]
create_project -in_memory -part $part
read_verilog -sv [lsort [glob -directory [file join $root pl rtl compute] *.sv]]
set fd [open m8_synthetic.xdc w]
puts $fd [format {create_clock -name compute -period %s [get_ports clk_compute]} $clock_period_ns]
close $fd
read_xdc m8_synthetic.xdc
set generics [list M_ROWS=$rows N_COLS=$cols MAX_SLICE_K=$max_slice_k MAX_TOTAL_K=$max_total_k ACC_WIDTH=$acc_width]
if {$argc >= 8} {
    lappend generics DSP_ROWS=$dsp_rows
}
if {$argc >= 9} {
    if {$mac_pipeline ni {0 1}} { error {mac_pipeline must be 0 or 1} }
    lappend generics MAC_PIPELINE=$mac_pipeline
}
if {$argc >= 10} {
    if {$broadcast_operands ni {0 1}} { error {broadcast_operands must be 0 or 1} }
    lappend generics BROADCAST_OPERANDS=$broadcast_operands
}
if {$argc >= 11} {
    if {$weight_mode ni {0 1 2}} { error {weight_mode must be 0, 1 or 2} }
    lappend generics WEIGHT_MODE=$weight_mode
}
if {$argc >= 12} {
    if {$w4_extra_pipeline ni {0 1}} { error {w4_extra_pipeline must be 0 or 1} }
    lappend generics W4_EXTRA_PIPELINE=$w4_extra_pipeline
}
if {$argc == 13} {
    if {$w4_tile_pipeline ni {0 1}} { error {w4_tile_pipeline must be 0 or 1} }
    lappend generics W4_TILE_PIPELINE=$w4_tile_pipeline
}
synth_design -top compute_engine_top -mode out_of_context -part $part -generic $generics
report_utilization -file m8_utilization.rpt
report_timing_summary -report_unconstrained -file m8_timing_summary.rpt
report_timing -delay_type max -max_paths 5 -file m8_timing_paths.rpt
write_checkpoint -force m8_synth.dcp
puts {PASS: M8_SYNTHETIC_OOC}
