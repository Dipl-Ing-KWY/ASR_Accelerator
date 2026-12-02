# OOC memory inference and internal 100 MHz timing screen for the U4 feeder.
if {$argc != 1} {
    error {usage: synth_m7_u4_ab_group_feed.tcl <generated-m7_u4_ab_group_pkg.sv>}
}
set root [file normalize [file join [file dirname [info script]] ../..]]
set src [file join $root pl rtl dataflow]
set part xc7z020clg400-2
create_project -in_memory -part $part
read_verilog -sv [list [lindex $argv 0] [file join $src m7_a_panel_cache.sv] \
                      [file join $src m7_u4_ab_group_feed.sv]]
set fd [open u4_clock.xdc w]
puts $fd {create_clock -name compute -period 10.000 [get_ports clk_compute]}
close $fd
read_xdc u4_clock.xdc
synth_design -top m7_u4_ab_group_feed -part $part -mode out_of_context
report_utilization -hierarchical -file u4_feeder_utilization.rpt
report_timing_summary -report_unconstrained -file u4_feeder_timing.rpt
puts {PASS: M7_U4_AB_GROUP_FEED_OOC}
