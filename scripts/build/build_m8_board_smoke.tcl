if {$argc != 1} {
    error "usage: vivado -mode batch -source build_m8_board_smoke.tcl -tclargs <new-build-dir>"
}
set repo [file normalize [file join [file dirname [info script]] ../..]]
set out [file normalize [lindex $argv 0]]
set profile [file join $repo configs/verification/m8_systolic_synthetic.json]
set part xc7z020clg400-2
if {[file exists $out]} {
    error "build directory already exists: $out"
}
set handle [open $profile r]
set config [read $handle]
close $handle
if {![regexp {"part"\s*:\s*"([^"]+)"} $config -> part] || ![regexp {"deployable"\s*:\s*false} $config]} {
    error "invalid M8 synthetic profile"
}
file mkdir $out

create_project m8_board_smoke [file join $out project] -part $part
set_param general.maxThreads 4
set_property target_language Verilog [current_project]
add_files [list \
    [file join $repo pl/rtl/compute/systolic_array.sv] \
    [file join $repo pl/rtl/compute/compute_engine_top.sv] \
    [file join $repo pl/tb/compute/m8_board_smoke.sv] \
    [file join $repo pl/tb/compute/m8_board_smoke_top.sv]]
add_files -fileset constrs_1 [file join $repo pl/constraints/m8_board_smoke.xdc]
create_ip -name vio -vendor xilinx.com -library ip -module_name m8_smoke_vio
set_property -dict [list \
    CONFIG.C_NUM_PROBE_IN 3 \
    CONFIG.C_NUM_PROBE_OUT 1 \
    CONFIG.C_PROBE_IN0_WIDTH 1 \
    CONFIG.C_PROBE_IN1_WIDTH 1 \
    CONFIG.C_PROBE_IN2_WIDTH 32 \
    CONFIG.C_PROBE_OUT0_WIDTH 1 \
    CONFIG.C_PROBE_OUT0_INIT_VAL 0x0] [get_ips m8_smoke_vio]
set_property top m8_board_smoke_top [current_fileset]
generate_target all [get_ips m8_smoke_vio]
update_compile_order -fileset sources_1
launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} {
    error "M8 board implementation failed: [get_property STATUS [get_runs impl_1]]"
}
open_run impl_1
report_utilization -file [file join $out utilization.rpt]
report_timing_summary -report_unconstrained -file [file join $out timing_summary.rpt]
report_drc -file [file join $out drc.rpt]
set setup [get_timing_paths -delay_type max -max_paths 1]
set hold [get_timing_paths -delay_type min -max_paths 1]
if {[llength $setup] != 1 || [llength $hold] != 1 ||
    [get_property SLACK $setup] < 0 || [get_property SLACK $hold] < 0} {
    error "expected nonnegative setup and hold slack for M8 board smoke"
}
set bit [file join [get_property DIRECTORY [get_runs impl_1]] m8_board_smoke_top.bit]
file copy $bit [file join $out m8_board_smoke.bit]
write_debug_probes -force [file join $out m8_board_smoke.ltx]
puts "PASS: M8_BOARD_BUILD setup=[get_property SLACK $setup] hold=[get_property SLACK $hold]"
