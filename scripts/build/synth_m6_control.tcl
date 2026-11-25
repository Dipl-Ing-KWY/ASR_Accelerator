# Out-of-context logic check for the non-deployable P3-003 profile.
if {$argc != 3} {
    error {usage: synth_m6_control.tcl <m6_control_params_pkg.sv> <part> <analysis-period-ns>}
}
lassign $argv package_file part period_ns
set package_file [file normalize $package_file]
if {![file isfile $package_file] || ![string is double -strict $period_ns] || $period_ns <= 0} {
    error {invalid generated package path or analysis clock period}
}

set root [file normalize [file join [file dirname [info script]] ../..]]
set src [file join $root pl rtl control]
create_project -in_memory -part $part
read_verilog -sv $package_file
foreach name {axil_frontend register_file work_validator work_sequencer event_irq control_counters accelerator_control_top} {
    read_verilog -sv [file join $src ${name}.sv]
}

set xdc [open m6_analysis.xdc w]
puts $xdc [format {create_clock -name compute -period %s [get_ports clk_compute]} $period_ns]
close $xdc
read_xdc m6_analysis.xdc
synth_design -mode out_of_context -top accelerator_control_top -part $part
set latches [get_cells -quiet -hierarchical -filter {REF_NAME =~ LDCE* || REF_NAME =~ LDPE*}]
if {[llength $latches]} {
    error "unexpected inferred latches: $latches"
}
report_utilization -hierarchical -file m6_utilization.rpt
report_timing_summary -report_unconstrained -file m6_timing_summary.rpt
write_checkpoint m6_control_synth.dcp
puts {PASS: M6_CONTROL_SYNTHETIC_OOC}
