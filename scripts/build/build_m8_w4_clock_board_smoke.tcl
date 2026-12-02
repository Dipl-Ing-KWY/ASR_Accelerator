if {$argc < 1 || $argc > 7 || ($argc % 2) == 0} {
    error "usage: vivado -mode batch -source build_m8_w4_clock_board_smoke.tcl -tclargs <new-build-dir> ?-compute_mhz <MHz>? ?-w4_extra_pipeline 0|1? ?-w4_tile_pipeline 0|1?"
}
set repo [file normalize [file join [file dirname [info script]] ../..]]
set out [file normalize [lindex $argv 0]]
set compute_mhz 100
set w4_extra_pipeline 0
set w4_tile_pipeline 0
for {set argi 1} {$argi < $argc} {incr argi 2} {
    set option [lindex $argv $argi]
    set value [lindex $argv [expr {$argi + 1}]]
    switch -- $option {
        -compute_mhz { set compute_mhz $value }
        -w4_extra_pipeline { set w4_extra_pipeline $value }
        -w4_tile_pipeline { set w4_tile_pipeline $value }
        default { error "unknown option: $option" }
    }
}
switch -- $compute_mhz {
    100 { set mmcm_mult 12.0; set mmcm_div 6.0; set mmcm_vco 600.0 }
    125 { set mmcm_mult 15.0; set mmcm_div 6.0; set mmcm_vco 750.0 }
    150 { set mmcm_mult 15.0; set mmcm_div 5.0; set mmcm_vco 750.0 }
    160 { set mmcm_mult 16.0; set mmcm_div 5.0; set mmcm_vco 800.0 }
    170 { set mmcm_mult 17.0; set mmcm_div 5.0; set mmcm_vco 850.0 }
    175 { set mmcm_mult 17.5; set mmcm_div 5.0; set mmcm_vco 875.0 }
    180 { set mmcm_mult 18.0; set mmcm_div 5.0; set mmcm_vco 900.0 }
    185 { set mmcm_mult 18.5; set mmcm_div 5.0; set mmcm_vco 925.0 }
    190 { set mmcm_mult 19.0; set mmcm_div 5.0; set mmcm_vco 950.0 }
    200 { set mmcm_mult 20.0; set mmcm_div 5.0; set mmcm_vco 1000.0 }
    default { error "unsupported compute frequency $compute_mhz MHz (legal: 100, 125, 150, 160, 170, 175, 180, 185, 190, 200)" }
}
if {$compute_mhz != ($mmcm_vco / $mmcm_div)} {
    error "invalid MMCM frequency tuple"
}
if {$w4_extra_pipeline ni {0 1}} { error "-w4_extra_pipeline must be 0 or 1" }
if {$w4_tile_pipeline ni {0 1}} { error "-w4_tile_pipeline must be 0 or 1" }
set profile [file join $repo configs/verification/m8_systolic_synthetic.json]
set part xc7z020clg400-2
if {[file exists $out]} { error "build directory already exists: $out" }
set handle [open $profile r]
set config [read $handle]
close $handle
if {![regexp {"part"\s*:\s*"([^"]+)"} $config -> part] || ![regexp {"deployable"\s*:\s*false} $config]} {
    error "invalid M8 synthetic profile"
}
file mkdir $out
set fp [open [file join $out build_config.txt] w]
puts $fp "profile=$profile"
puts $fp "deployable=false"
puts $fp "part=$part"
puts $fp "input_mhz=50"
puts $fp "compute_mhz=$compute_mhz"
puts $fp "W4_EXTRA_PIPELINE=$w4_extra_pipeline"
puts $fp "W4_TILE_PIPELINE=$w4_tile_pipeline"
puts $fp "mmcm_divclk_divide=1"
puts $fp "mmcm_clkfbout_mult_f=$mmcm_mult"
puts $fp "mmcm_clkout0_divide_f=$mmcm_div"
puts $fp "vco_mhz=$mmcm_vco"
close $fp

# Keep Vivado's generated Windows debug-core work path short.
create_project m8w4 [file join $out p] -part $part
set_param general.maxThreads 1
set_property target_language Verilog [current_project]
set_property generic "COMPUTE_MHZ=$compute_mhz W4_EXTRA_PIPELINE=$w4_extra_pipeline W4_TILE_PIPELINE=$w4_tile_pipeline" [current_fileset]
add_files [list \
    [file join $repo pl/rtl/compute/systolic_array.sv] \
    [file join $repo pl/rtl/compute/m8_w4_broadcast_array.sv] \
    [file join $repo pl/rtl/compute/compute_engine_top.sv] \
    [file join $repo pl/tb/compute/m8_w4_clock_board_smoke.sv] \
    [file join $repo pl/tb/compute/m8_w4_clock_board_smoke_top.sv]]
add_files -fileset constrs_1 [file join $repo pl/constraints/m8_board_smoke.xdc]
create_ip -name vio -vendor xilinx.com -library ip -module_name m8_w4_clock_smoke_vio
set_property -dict [list \
    CONFIG.C_NUM_PROBE_IN 3 \
    CONFIG.C_NUM_PROBE_OUT 1 \
    CONFIG.C_PROBE_IN0_WIDTH 1 \
    CONFIG.C_PROBE_IN1_WIDTH 1 \
    CONFIG.C_PROBE_IN2_WIDTH 32 \
    CONFIG.C_PROBE_OUT0_WIDTH 1 \
    CONFIG.C_PROBE_OUT0_INIT_VAL 0x0] [get_ips m8_w4_clock_smoke_vio]
set_property top m8_w4_clock_board_smoke_top [current_fileset]
generate_target all [get_ips m8_w4_clock_smoke_vio]
update_compile_order -fileset sources_1

# Route first. A bitstream is written only after routed setup/hold and DRC pass.
launch_runs impl_1 -to_step route_design -jobs 1
wait_on_run impl_1
if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} {
    error "M8 W4 board route failed: [get_property STATUS [get_runs impl_1]]"
}
open_run impl_1
source [file join $repo scripts build finalize_m8_w4_clock_board_smoke.tcl]
finalize_m8_w4_clock_board_smoke $out $compute_mhz
