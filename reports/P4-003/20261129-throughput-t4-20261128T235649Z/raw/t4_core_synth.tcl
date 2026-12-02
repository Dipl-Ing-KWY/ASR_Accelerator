lassign $argv root raw bundle
set part xc7z020clg400-2
create_project -in_memory -part $part
read_verilog -sv [file join $bundle generated p1006_reference_constants.sv]
read_verilog -sv [file join $bundle control m6_control_params_pkg.sv]
foreach area {control dataflow compute} {
    read_verilog -sv [lsort [glob -directory [file join $root pl rtl $area] *.sv]]
}
read_verilog -sv [file join $root pl rtl integration navigator_projection_core.sv]
set fd [open t4.xdc w]
puts $fd {create_clock -name compute -period 10.000 [get_ports clk_compute]}
close $fd
read_xdc t4.xdc
synth_design -top navigator_projection_core -part $part -mode out_of_context -generic W4_COMPACT=1
report_utilization -file [file join $raw utilization.rpt]
report_utilization -hierarchical -file [file join $raw utilization_hier.rpt]
report_timing_summary -report_unconstrained -file [file join $raw synth_timing.rpt]
write_checkpoint -force projection_synth.dcp
puts {PASS: T4_OOC_SYNTHESIS_COMPLETED}

