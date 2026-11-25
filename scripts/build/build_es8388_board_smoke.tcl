if {$argc != 1} {
    error "usage: vivado -mode batch -source build_es8388_board_smoke.tcl -tclargs <new-build-dir>"
}
set repo [file normalize [file join [file dirname [info script]] ../..]]
set out [file normalize [lindex $argv 0]]
if {[file exists $out]} { error "build directory already exists: $out" }
file mkdir $out

create_project es8388_board_smoke [file join $out project] -part xc7z020clg400-2
set_param general.maxThreads 4
set_property target_language Verilog [current_project]
set_property XPM_LIBRARIES {XPM_CDC XPM_FIFO XPM_MEMORY} [current_project]
add_files [lsort [glob -directory [file join $repo pl/rtl/audio] *.sv]]
add_files [list \
    [file join $repo pl/tb/audio/es8388_board_smoke.sv] \
    [file join $repo pl/tb/audio/es8388_board_smoke_top.sv]]
add_files -fileset constrs_1 [file join $repo pl/constraints/es8388_board_smoke.xdc]

create_ip -name clk_wiz -vendor xilinx.com -library ip -module_name es8388_smoke_clock
set_property -dict [list \
    CONFIG.PRIM_IN_FREQ 50.000 \
    CONFIG.PRIM_SOURCE {Global buffer} \
    CONFIG.CLKOUT1_REQUESTED_OUT_FREQ 12.288 \
    CONFIG.USE_RESET true \
    CONFIG.USE_LOCKED true] [get_ips es8388_smoke_clock]
create_ip -name vio -vendor xilinx.com -library ip -module_name es8388_smoke_vio
set_property -dict [list \
    CONFIG.C_NUM_PROBE_IN 7 \
    CONFIG.C_NUM_PROBE_OUT 1 \
    CONFIG.C_PROBE_IN0_WIDTH 1 \
    CONFIG.C_PROBE_IN1_WIDTH 1 \
    CONFIG.C_PROBE_IN2_WIDTH 32 \
    CONFIG.C_PROBE_IN3_WIDTH 32 \
    CONFIG.C_PROBE_IN4_WIDTH 32 \
    CONFIG.C_PROBE_IN5_WIDTH 32 \
    CONFIG.C_PROBE_IN6_WIDTH 32 \
    CONFIG.C_PROBE_OUT0_INIT_VAL 0x0] [get_ips es8388_smoke_vio]
set_property top es8388_board_smoke_top [current_fileset]
generate_target all [get_ips {es8388_smoke_clock es8388_smoke_vio}]
update_compile_order -fileset sources_1
launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} {
    error "ES8388 board implementation failed: [get_property STATUS [get_runs impl_1]]"
}
open_run impl_1
report_utilization -file [file join $out utilization.rpt]
report_timing_summary -report_unconstrained -file [file join $out timing_summary.rpt]
report_cdc -details -file [file join $out cdc.rpt]
report_drc -file [file join $out drc.rpt]
set setup [get_timing_paths -delay_type max -max_paths 1]
set hold [get_timing_paths -delay_type min -max_paths 1]
if {[llength $setup] != 1 || [llength $hold] != 1 ||
    [get_property SLACK $setup] < 0 || [get_property SLACK $hold] < 0} {
    error "expected nonnegative setup and hold slack for ES8388 board smoke"
}
set bit [file join [get_property DIRECTORY [get_runs impl_1]] es8388_board_smoke_top.bit]
file copy $bit [file join $out es8388_board_smoke.bit]
write_debug_probes -force [file join $out es8388_board_smoke.ltx]
puts "PASS: ES8388_BOARD_BUILD setup=[get_property SLACK $setup] hold=[get_property SLACK $hold]"
