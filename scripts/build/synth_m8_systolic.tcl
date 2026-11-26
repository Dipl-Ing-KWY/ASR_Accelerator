# Run out of context with the synthetic profile values supplied as Tcl args.
if {$argc != 7 && $argc != 8} {
    error {expected part rows cols max_slice_k max_total_k acc_width clock_period_ns ?dsp_rows?}
}
lassign $argv part rows cols max_slice_k max_total_k acc_width clock_period_ns dsp_rows
set root [file normalize [file join [file dirname [info script]] ../..]]
create_project -in_memory -part $part
read_verilog -sv [lsort [glob -directory [file join $root pl rtl compute] *.sv]]
set fd [open m8_synthetic.xdc w]
puts $fd [format {create_clock -name compute -period %s [get_ports clk_compute]} $clock_period_ns]
close $fd
read_xdc m8_synthetic.xdc
set generics [list M_ROWS=$rows N_COLS=$cols MAX_SLICE_K=$max_slice_k MAX_TOTAL_K=$max_total_k ACC_WIDTH=$acc_width]
if {$argc == 8} {
    lappend generics DSP_ROWS=$dsp_rows
}
synth_design -top compute_engine_top -mode out_of_context -part $part -generic $generics
report_utilization -file m8_utilization.rpt
report_timing_summary -report_unconstrained -file m8_timing_summary.rpt
report_timing -delay_type max -max_paths 5 -file m8_timing_paths.rpt
write_checkpoint -force m8_synth.dcp
puts {PASS: M8_SYNTHETIC_OOC}
