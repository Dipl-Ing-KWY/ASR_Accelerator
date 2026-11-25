# Offline implementation of the 8x8 projection path. No bitstream is generated.
if {$argc < 3 || $argc > 4} {
    error {usage: implement_projection_ooc.tcl <reference_constants.sv> <part> <clock-period-ns> ?m6_control_params_pkg.sv|--overlap-load?}
}
lassign $argv constants part clock_period_ns control_pkg
set overlap_load [expr {$control_pkg eq {--overlap-load}}]
if {$overlap_load} { set control_pkg {} }
set constants [file normalize $constants]
if {![file isfile $constants] || ![string is double -strict $clock_period_ns] || $clock_period_ns <= 0} {
    error {invalid generated package path or clock period}
}
set root [file normalize [file join [file dirname [info script]] ../..]]
set rtl [file join $root pl rtl]
set top m7_projection_work
create_project -in_memory -part $part
read_verilog -sv $constants
foreach leaf {tile_ram operand_reader m7_projection_feed result_store axis_tx_packer m7_projection_work} {
    read_verilog -sv [file join $rtl dataflow ${leaf}.sv]
}
set generics {}
if {$overlap_load} {
    read_verilog -sv [file join $rtl dataflow m7_projection_feed_overlap.sv]
    set generics [list -generic OVERLAP_LOAD=1]
}
foreach leaf {systolic_array compute_engine_top} {
    read_verilog -sv [file join $rtl compute ${leaf}.sv]
}
if {$control_pkg ne {}} {
    read_verilog -sv [file normalize $control_pkg]
    foreach leaf {axil_frontend register_file control_counters work_validator work_sequencer event_irq accelerator_control_top} {
        read_verilog -sv [file join $rtl control ${leaf}.sv]
    }
    set top navigator_projection_core
    read_verilog -sv [file join $rtl integration ${top}.sv]
}
set fd [open projection_ooc.xdc w]
puts $fd [format {create_clock -name compute -period %s [get_ports clk_compute]} $clock_period_ns]
close $fd
read_xdc projection_ooc.xdc
synth_design -top $top -part $part -mode out_of_context {*}$generics
report_utilization -hierarchical -file synthesis_utilization.rpt
write_checkpoint -force projection_synth.dcp
opt_design
place_design
route_design
report_route_status -file route_status.rpt
report_utilization -hierarchical -file routed_utilization.rpt
report_timing_summary -report_unconstrained -file routed_timing.rpt
write_checkpoint -force projection_routed.dcp
puts {PASS: PROJECTION_OOC_TOOLS_COMPLETED}
