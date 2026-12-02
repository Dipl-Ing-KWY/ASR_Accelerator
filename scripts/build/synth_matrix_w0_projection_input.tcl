# Vivado 2025.2, fresh output directory; read-only OOC resource/timing screen.
if {$argc != 1} {error "supply a new output directory"}
set out [file normalize [lindex $argv 0]]
if {[file exists $out]} {error "output exists"}
file mkdir $out
set root [file normalize [file join [file dirname [info script]] ../..]]
create_project -in_memory -part xc7z020clg400-2
foreach src {control/matrix_w0_panel_read.sv dataflow/m7_a_panel_cache.sv dataflow/matrix_raw_loader.sv integration/matrix_w0_projection_input.sv} {
    read_verilog -sv [file join $root pl rtl $src]
}
set constraints [file join $out clock.xdc]
set f [open $constraints w]
puts $f {create_clock -name compute -period 10.000 [get_ports clk]}
close $f
read_xdc $constraints
synth_design -mode out_of_context -top matrix_w0_projection_input -part xc7z020clg400-2
report_utilization -hierarchical -file [file join $out utilization.rpt]
report_timing_summary -file [file join $out timing.rpt]
