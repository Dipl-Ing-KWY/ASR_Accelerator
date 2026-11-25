# Out-of-context logic and memory inference check for the 8x8 M7 feed path.
if {$argc != 3} {
    error {usage: synth_m7_projection_feed.tcl <reference_constants.sv> <part> <clock-period-ns>}
}
lassign $argv constants part clock_period_ns
set constants [file normalize $constants]
if {![file isfile $constants] || ![string is double -strict $clock_period_ns] || $clock_period_ns <= 0} {
    error {invalid generated package path or clock period}
}
set root [file normalize [file join [file dirname [info script]] ../..]]
set src [file join $root pl rtl dataflow]
create_project -in_memory -part $part
read_verilog -sv $constants
foreach leaf {tile_ram operand_reader m7_projection_feed} {
    read_verilog -sv [file join $src ${leaf}.sv]
}
set fd [open m7_projection_feed.xdc w]
puts $fd [format {create_clock -name compute -period %s [get_ports clk_compute]} $clock_period_ns]
close $fd
read_xdc m7_projection_feed.xdc
synth_design -top m7_projection_feed -part $part -mode out_of_context
report_utilization -hierarchical -file m7_utilization.rpt
report_timing_summary -report_unconstrained -file m7_timing_summary.rpt
write_checkpoint m7_synth.dcp
puts {PASS: M7_PROJECTION_FEED_OOC}
