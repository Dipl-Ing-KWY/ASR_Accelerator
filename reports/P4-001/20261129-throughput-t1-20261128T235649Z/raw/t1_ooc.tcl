# Same synthesis and physical constraints as the f319 LUT205 routed baseline.
if {$argc < 2} { error {expected repository, report directory and optional extra generics} }
set root [file normalize [lindex $argv 0]]
set report_dir [file normalize [lindex $argv 1]]
set extras [lrange $argv 2 end]
file mkdir $report_dir
set part xc7z020clg400-2
create_project -in_memory -part $part
read_verilog -sv [lsort [glob -directory [file join $root pl rtl compute] *.sv]]
set fd [open throughput_t1.xdc w]
puts $fd {create_clock -name compute -period 4.878049 [get_ports clk_compute]}
close $fd
read_xdc throughput_t1.xdc
set generics {M_ROWS=16 N_COLS=32 MAX_SLICE_K=64 MAX_TOTAL_K=4096 ACC_WIDTH=32 DSP_ROWS=12 MAC_PIPELINE=1 BROADCAST_OPERANDS=1 WEIGHT_MODE=2 W4_EXTRA_PIPELINE=1 W4_TILE_PIPELINE=1}
lappend generics {*}$extras
synth_design -top compute_engine_top -mode out_of_context -part $part -generic $generics
report_utilization -hierarchical -file [file join $report_dir synth_utilization.rpt]
report_timing_summary -report_unconstrained -file [file join $report_dir synth_timing.rpt]
write_checkpoint -force m8_synth.dcp
set argv [list m8_synth.dcp $report_dir 6.250]
set argc 3
source [file join $root reports P4-001 20261128-m8-clock-validation raw route_m8_ooc.tcl]

