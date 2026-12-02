# Build a test-only U3 BTT17 Navigator system image from the validated T5 DMA BD.
if {$argc != 4} {
    error {usage: build_navigator_u3_group_board.tcl <new-dir> <validated-dma-bd> <m6-package.sv> <t5-reference-constants.sv>}
}
lassign $argv out input_bd m6_package reference_constants
set out [file normalize $out]
set input_bd [file normalize $input_bd]
set m6_package [file normalize $m6_package]
set reference_constants [file normalize $reference_constants]
if {[file exists $out] || [file tail $input_bd] ne {navigator_ps.bd}} {
    error {expected a new output directory and validated Navigator DMA BD}
}
foreach input [list $input_bd $m6_package $reference_constants] {
    if {![file isfile $input]} { error "missing input $input" }
}
set root [file normalize [file join [file dirname [info script]] ../..]]
set rtl [file join $root pl rtl]
create_project navigator_u3_group_board [file join $out project] -part xc7z020clg400-2
add_files -norecurse [list $m6_package $reference_constants]
set cache_rom [file join [file dirname $m6_package] m6_t5_cache_rom.sv]
if {![file isfile $cache_rom]} { error {missing T5 FILL/HIT cache ROM package} }
add_files -norecurse $cache_rom
foreach name {axil_frontend register_file work_validator work_sequencer event_irq control_counters accelerator_control_top} {
    add_files -norecurse [file join $rtl control ${name}.sv]
}
foreach name {tile_ram operand_reader m7_projection_feed result_store axis_tx_packer m7_projection_work m7_projection_feed_overlap m7_a_panel_cache m7_u3_group_trial} {
    add_files -norecurse [file join $rtl dataflow ${name}.sv]
}
foreach name {systolic_array compute_engine_top} {
    add_files -norecurse [file join $rtl compute ${name}.sv]
}
foreach name {navigator_projection_core.sv navigator_u3_group_trial.sv navigator_u3_group_board_top.sv} {
    add_files -norecurse [file join $rtl integration $name]
}
set bd_copy [file join $out project navigator_u3_group_board.srcs sources_1 bd navigator_ps navigator_ps.bd]
file mkdir [file dirname $bd_copy]
file copy $input_bd $bd_copy
add_files -norecurse $bd_copy
open_bd_design $bd_copy

set ps [get_bd_cells ps7]
set dma [get_bd_cells accel_dma]
set reset [get_bd_cells accel_reset]
if {[llength $ps] != 1 || [get_property CONFIG.PCW_DDR_RAM_HIGHADDR $ps] ne {0x3FFFFFFF}} {
    error {unexpected Navigator PS DDR configuration}
}
if {[get_property CONFIG.c_include_sg $dma] != 0 || [get_property CONFIG.c_micro_dma $dma] != 0 ||
    [get_property CONFIG.c_addr_width $dma] != 32 || [get_property CONFIG.c_sg_length_width $dma] != 16 ||
    [get_property CONFIG.c_include_mm2s_dre $dma] != 0 || [get_property CONFIG.c_include_s2mm_dre $dma] != 0 ||
    [get_property CONFIG.c_m_axis_mm2s_tdata_width $dma] != 64 || [get_property CONFIG.c_s_axis_s2mm_tdata_width $dma] != 64} {
    error {base BD does not match the T5 Simple DMA data profile}
}
set_property CONFIG.c_sg_length_width 17 $dma
if {[get_property CONFIG.c_sg_length_width $dma] != 17} { error {DMA rejected BTT17} }
set_property -dict [list CONFIG.PCW_USE_M_AXI_GP0 1 CONFIG.PCW_USE_S_AXI_HP0 1 \
    CONFIG.PCW_EN_CLK0_PORT 1 CONFIG.PCW_EN_RST0_PORT 1 \
    CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ 100 CONFIG.PCW_USE_FABRIC_INTERRUPT 1 \
    CONFIG.PCW_IRQ_F2P_INTR 1] $ps
if {abs([get_property CONFIG.PCW_ACT_FPGA0_PERIPHERAL_FREQMHZ $ps] - 100.0) > 0.001} {
    error {U3 diagnostic requires FCLK0 at 100 MHz}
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
if {[llength $direct] != 1} { error {expected direct DMA loopback net} }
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
connect_bd_net [get_bd_pins ps7/FCLK_CLK0] [get_bd_pins {control_axi/M01_ACLK control_axi/M02_ACLK m6_gpio/s_axi_aclk}] $clock
connect_bd_net [get_bd_pins accel_reset/peripheral_aresetn] [get_bd_pins {control_axi/M01_ARESETN control_axi/M02_ARESETN m6_gpio/s_axi_aresetn}]
connect_bd_net [get_bd_pins accel_reset/peripheral_reset] $rst
connect_bd_net [get_bd_pins m6_gpio/gpio_io_o] [get_bd_ports joint_gpio_reset]
connect_bd_net [get_bd_ports joint_gpio_status] [get_bd_pins m6_gpio/gpio2_io_i]
set_property CONFIG.NUM_PORTS 3 [get_bd_cells accel_irq]
connect_bd_net [get_bd_ports joint_irq] [get_bd_pins accel_irq/In2]
assign_bd_address -offset 0x43c00000 -range 0x00010000 -target_address_space [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs M6_AXI/Reg]
assign_bd_address -offset 0x43c10000 -range 0x00010000 -target_address_space [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs m6_gpio/S_AXI/Reg]
validate_bd_design
if {[get_property CONFIG.C_EXT_RESET_HIGH $reset] != 0 || [get_property CONFIG.C_AUX_RESET_HIGH $reset] != 1} {
    error {unexpected external or auxiliary reset polarity}
}
save_bd_design
write_bd_tcl -force [file join $out validated_u3_bd.tcl]
set bd [get_files navigator_ps.bd]
set_property source_mgmt_mode None [current_project]
set_property SYNTH_CHECKPOINT_MODE None $bd
generate_target all $bd
set_property top navigator_u3_group_board_top [current_fileset]
set_param general.maxThreads 1
report_compile_order -file [file join $out compile_order.txt]
synth_design -top navigator_u3_group_board_top -part xc7z020clg400-2
opt_design
place_design
route_design
write_checkpoint -force [file join $out postroute_before_physopt.dcp]
report_timing -max_paths 20 -delay_type max -sort_by slack -file [file join $out before_physopt_timing.rpt]
phys_opt_design -directive AggressiveExplore
write_checkpoint -force [file join $out postroute_aggressive_explore.dcp]
report_timing_summary -report_unconstrained -file [file join $out implemented_timing.rpt]
report_utilization -hierarchical -file [file join $out implemented_utilization.rpt]
report_route_status -file [file join $out route_status.rpt]
report_drc -file [file join $out drc.rpt]
report_clocks -file [file join $out clocks.rpt]
check_timing -verbose -file [file join $out check_timing.rpt]
set setup [get_timing_paths -max_paths 1 -delay_type max]
set hold [get_timing_paths -max_paths 1 -delay_type min]
if {![llength $setup] || ![llength $hold] || [get_property SLACK $setup] < 0.0 || [get_property SLACK $hold] < 0.0} {
    error {U3 candidate has timing violation or unconstrained setup/hold}
}
set_property BITSTREAM.CONFIG.USERID 0xF6060300 [current_design]
write_bitstream [file join $out navigator_u3_btt17_diagnostic.bit]
write_hw_platform -fixed -force -file [file join $out navigator_u3_btt17_diagnostic.xsa]
puts {PASS: NAVIGATOR_U3_BTT17_DIAGNOSTIC_IMPLEMENTED}
