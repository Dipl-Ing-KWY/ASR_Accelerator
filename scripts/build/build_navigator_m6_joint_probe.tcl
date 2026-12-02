# Build the non-deployable DMA + M6 + AXIS prefix-copy fixture.
if {$argc < 4 || $argc > 6} {
    error {usage: build_navigator_m6_joint_probe.tcl <new-dir> <validated-dma-bd> <m6-package.sv> <generated-board.tcl> ?projection-constants.sv? ?--overlap-load?}
}
lassign $argv out input_bd m6_package board_config projection_package mode
set overlap_load [expr {$mode eq {--overlap-load}}]
if {$mode ne {} && !$overlap_load} { error {unknown projection mode} }
set out [file normalize $out]
set input_bd [file normalize $input_bd]
set m6_package [file normalize $m6_package]
set board_config [file normalize $board_config]
if {[file exists $out] || [file tail $input_bd] ne {navigator_ps.bd}} {
    error {expected a new output directory and the validated Navigator DMA block design}
}
foreach input [list $input_bd $m6_package $board_config] {
    if {![file isfile $input]} { error "missing input $input" }
}
set projection_replay 0
set projection_btt_bits 16
source $board_config
if {$overlap_load && (!$projection_replay || $projection_btt_bits != 17 || [format 0x%08x $fixture_id] ne {0xf6001000})} {
    error {overlap load requires the frozen W8 16x16 projection profile}
}
if {$projection_replay != ($projection_package ne {})} { error {board profile and projection package disagree} }
if {$projection_btt_bits ni {16 17} ||
    ($projection_btt_bits == 17 && (!$projection_replay || $fixture_id ni {0xf6001000 0xf7001000 0xf6051000}))} {
    error {unexpected projection DMA length profile}
}
set t5_panel [expr {$fixture_id == 0xf6051000}]
if {$projection_replay} {
    set tile_file [open [file normalize $projection_package] r]
    set tile_source [read $tile_file]
    close $tile_file
    set m6_file [open $m6_package r]
    set m6_source [read $m6_file]
    close $m6_file
    if {$projection_btt_bits == 17} {
        lassign [dict get {0xf6001000 {f6000010 f6000310} 0xf7001000 {f7000011 f7000311} 0xf6051000 {f6050001 f6050301}} [format 0x%08x $fixture_id]] build config
        if {![regexp {TILE_M\s*=\s*16\s*,\s*TILE_N\s*=\s*16\s*,\s*TILE_K\s*=\s*64\s*,\s*AXIS_BYTES\s*=\s*8\s*;} $tile_source] ||
            ![regexp [format {BUILD_ID\s*=\s*32'h%s;} $build] $m6_source] ||
            ![regexp [format {CONFIG_ID\s*=\s*32'h%s;} $config] $m6_source]} {
            error {17-bit replay requires the matching 16x16 tile and M6 packages}
        }
    } elseif {[regexp {TILE_M\s*=\s*16\M} $tile_source] ||
              [regexp {BUILD_ID\s*=\s*32'hf6000010;} $m6_source]} {
        error {16x16 packages require the 17-bit replay profile}
    }
}
if {$mm2s_spi != 29 || $s2mm_spi != 30 || $m6_spi != 31 || $fclk_index != 15} {
    error {fixture requires FCLK0 and the first three IRQ_F2P lines}
}

set root [file normalize [file join [file dirname [info script]] ../..]]
set rtl [file join $root pl rtl]
set project navigator_m6_joint
set bitstream navigator_m6_joint_probe
if {$projection_replay} {
    set project navigator_projection_system
    set bitstream $project
}
create_project $project [file join $out project] -part $part
add_files -norecurse $m6_package
foreach name {axil_frontend register_file work_validator work_sequencer event_irq control_counters accelerator_control_top} {
    add_files -norecurse [file join $rtl control ${name}.sv]
}
foreach name {m6_joint_axis_stub.sv navigator_m6_joint_probe.v navigator_m6_joint_top.v} {
    add_files -norecurse [file join $rtl integration $name]
}
if {$projection_replay} {
    add_files -norecurse [file normalize $projection_package]
    foreach name {tile_ram operand_reader m7_projection_feed result_store axis_tx_packer m7_projection_work} {
        add_files -norecurse [file join $rtl dataflow ${name}.sv]
    }
    if {$t5_panel} {
        set cache_rom [file join [file dirname $m6_package] m6_t5_cache_rom.sv]
        if {![file isfile $cache_rom]} { error {missing generated T5 cache ROM} }
        add_files -norecurse $cache_rom
        foreach name {m7_projection_feed_overlap m7_a_panel_cache} {
            add_files -norecurse [file join $rtl dataflow ${name}.sv]
        }
    }
    if {$overlap_load} { add_files -norecurse [file join $rtl dataflow m7_projection_feed_overlap.sv] }
    foreach name {systolic_array compute_engine_top} {
        add_files -norecurse [file join $rtl compute ${name}.sv]
    }
    add_files -norecurse [file join $rtl integration navigator_projection_core.sv]
}
set bd_copy [file join $out project ${project}.srcs sources_1 bd navigator_ps navigator_ps.bd]
file mkdir [file dirname $bd_copy]
file copy $input_bd $bd_copy
add_files -norecurse $bd_copy
open_bd_design $bd_copy

set dma [get_bd_cells accel_dma]
set reset [get_bd_cells accel_reset]
if {[get_property CONFIG.c_include_sg $dma] != 0 || [get_property CONFIG.c_micro_dma $dma] != 0 ||
    [get_property CONFIG.c_addr_width $dma] != 32 || [get_property CONFIG.c_sg_length_width $dma] != 16 ||
    [get_property CONFIG.c_include_mm2s_dre $dma] != 0 || [get_property CONFIG.c_include_s2mm_dre $dma] != 0 ||
    [get_property CONFIG.c_m_axis_mm2s_tdata_width $dma] != 64 || [get_property CONFIG.c_s_axis_s2mm_tdata_width $dma] != 64 ||
    [get_property CONFIG.C_AUX_RESET_HIGH $reset] != 1} {
    error {base BD does not match the accepted Simple DMA profile}
}
if {$projection_btt_bits == 17} {
    set_property CONFIG.c_sg_length_width $projection_btt_bits $dma
    if {[get_property CONFIG.c_sg_length_width $dma] != $projection_btt_bits} {
        error {DMA rejected the 17-bit length profile}
    }
}

set gpio [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_gpio:2.0 m6_gpio]
set_property -dict {CONFIG.C_IS_DUAL 1 CONFIG.C_GPIO_WIDTH 1 CONFIG.C_ALL_OUTPUTS 1 \
    CONFIG.C_DOUT_DEFAULT 0x00000000 CONFIG.C_GPIO2_WIDTH 32 CONFIG.C_ALL_INPUTS_2 1 \
    CONFIG.C_TRI_DEFAULT_2 0xFFFFFFFF CONFIG.C_INTERRUPT_PRESENT 0} $gpio
set_property CONFIG.NUM_MI 3 [get_bd_cells control_axi]
set m6_axi [create_bd_intf_port -mode Master -vlnv xilinx.com:interface:aximm_rtl:1.0 M6_AXI]
set_property -dict {CONFIG.PROTOCOL AXI4LITE CONFIG.ADDR_WIDTH 32 CONFIG.DATA_WIDTH 32} $m6_axi
connect_bd_intf_net [get_bd_intf_pins control_axi/M01_AXI] $m6_axi
connect_bd_intf_net [get_bd_intf_pins control_axi/M02_AXI] [get_bd_intf_pins m6_gpio/S_AXI]
set direct [get_bd_intf_nets -of_objects [get_bd_intf_pins accel_dma/M_AXIS_MM2S]]
if {[llength $direct] != 1} { error {expected the base direct DMA loopback net} }
delete_bd_objs $direct
set in_axis [create_bd_intf_port -mode Master -vlnv xilinx.com:interface:axis_rtl:1.0 M6_IN_AXIS]
set out_axis [create_bd_intf_port -mode Slave -vlnv xilinx.com:interface:axis_rtl:1.0 M6_OUT_AXIS]
foreach axis [list $in_axis $out_axis] {
    set_property -dict {CONFIG.TDATA_NUM_BYTES 8 CONFIG.HAS_TKEEP 1 CONFIG.HAS_TLAST 1 CONFIG.HAS_TREADY 1} $axis
}
connect_bd_intf_net [get_bd_intf_pins accel_dma/M_AXIS_MM2S] $in_axis
connect_bd_intf_net [get_bd_intf_pins accel_dma/S_AXIS_S2MM] $out_axis
set clock [create_bd_port -dir O -type clk joint_clk]
set rst [create_bd_port -dir O -type rst joint_rst]
set_property CONFIG.POLARITY ACTIVE_HIGH $rst
set_property -dict {CONFIG.ASSOCIATED_BUSIF M6_AXI:M6_IN_AXIS:M6_OUT_AXIS CONFIG.ASSOCIATED_RESET joint_rst} $clock
create_bd_port -dir O joint_gpio_reset
create_bd_port -dir I -from 31 -to 0 joint_gpio_status
create_bd_port -dir I -type intr joint_irq
connect_bd_net [get_bd_pins ps7/FCLK_CLK0] [get_bd_pins {
    control_axi/M01_ACLK control_axi/M02_ACLK m6_gpio/s_axi_aclk
}] $clock
connect_bd_net [get_bd_pins accel_reset/peripheral_aresetn] [get_bd_pins {
    control_axi/M01_ARESETN control_axi/M02_ARESETN m6_gpio/s_axi_aresetn
}]
connect_bd_net [get_bd_pins accel_reset/peripheral_reset] $rst
connect_bd_net [get_bd_pins m6_gpio/gpio_io_o] [get_bd_ports joint_gpio_reset]
connect_bd_net [get_bd_ports joint_gpio_status] [get_bd_pins m6_gpio/gpio2_io_i]
set_property CONFIG.NUM_PORTS 3 [get_bd_cells accel_irq]
connect_bd_net [get_bd_ports joint_irq] [get_bd_pins accel_irq/In2]

set ps_space [get_bd_addr_spaces ps7/Data]
set probe_regs [get_bd_addr_segs M6_AXI/Reg]
if {[llength $probe_regs] != 1} { error {expected one external AXI Lite register segment on M6_AXI} }
assign_bd_address -offset $m6_base -range $window_bytes -target_address_space $ps_space $probe_regs
assign_bd_address -offset $gpio_base -range $window_bytes -target_address_space $ps_space [get_bd_addr_segs m6_gpio/S_AXI/Reg]
validate_bd_design
if {[get_property CONFIG.C_EXT_RESET_HIGH $reset] != 0 || [get_property CONFIG.C_AUX_RESET_HIGH $reset] != 1} {
    error {unexpected external or auxiliary reset polarity}
}
if {$projection_replay && abs([get_property CONFIG.PCW_ACT_FPGA0_PERIPHERAL_FREQMHZ [get_bd_cells ps7]] - 100.0) > 0.001} {
    error {projection fixture requires the accepted 100 MHz FCLK0}
}
save_bd_design
write_bd_tcl -force [file join $out validated_joint_bd.tcl]

set bd [get_files navigator_ps.bd]
set_property source_mgmt_mode None [current_project]
set_property SYNTH_CHECKPOINT_MODE None $bd
generate_target all $bd
set_property top navigator_m6_joint_top [current_fileset]
set_param general.maxThreads [expr {$projection_replay ? 1 : 2}]
report_compile_order -file [file join $out compile_order.txt]
set params [list "AXIL_BASE_ADDR=32'h[format %08x $m6_base]" "FIXTURE_ID=32'h[format %08x $fixture_id]"]
if {$projection_replay} { lappend params PROJECTION_REPLAY=1 }
if {$t5_panel} { lappend params T5_PANEL_CACHE=1 }
if {$overlap_load} { lappend params OVERLAP_LOAD=1 }
synth_design -top navigator_m6_joint_top -part $part -generic $params
if {$projection_replay} { write_checkpoint -force [file join $out synthesized.dcp] }
opt_design
place_design
if {$projection_replay} { write_checkpoint -force [file join $out placed.dcp] }
route_design
report_timing_summary -report_unconstrained -file [file join $out implemented_timing.rpt]
report_utilization -hierarchical -file [file join $out implemented_utilization.rpt]
report_route_status -file [file join $out route_status.rpt]
if {$projection_replay} {
    write_checkpoint -force [file join $out routed.dcp]
    report_drc -file [file join $out drc.rpt]
    report_clocks -file [file join $out clocks.rpt]
    check_timing -verbose -file [file join $out check_timing.rpt]
}
set setup [get_timing_paths -max_paths 1 -delay_type max]
set hold [get_timing_paths -max_paths 1 -delay_type min]
if {![llength $setup] || ![llength $hold] || [get_property SLACK $setup] < 0.0 || [get_property SLACK $hold] < 0.0} {
    error {fixture has a timing violation or no constrained path}
}
if {$projection_btt_bits == 17} {
    set bit_userid [expr {$overlap_load ? 0xF6031000 : $fixture_id}]
    set_property BITSTREAM.CONFIG.USERID [format 0x%08X $bit_userid] [current_design]
}
write_bitstream [file join $out ${bitstream}.bit]
if {$projection_replay} {
    write_hw_platform -fixed -force -file [file join $out ${project}.xsa]
    puts {PASS: NAVIGATOR_PROJECTION_SYSTEM_IMPLEMENTED}
    return
}
puts {PASS: NAVIGATOR_M6_JOINT_PROBE_IMPLEMENTED}
