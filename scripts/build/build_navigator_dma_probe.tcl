# Offline P3-001 Simple DMA loopback topology. Export a platform without a bitstream.
if {$argc != 6} {
    error {usage: build_navigator_dma_probe.tcl <new-dir> <validated-PS-bd> <axis-bytes> <btt-bits> <address-bits> <dre-0-or-1>}
}
lassign $argv out input_bd axis_bytes btt_bits address_bits dre
set out [file normalize $out]
set input_bd [file normalize $input_bd]
if {![file isfile $input_bd] || [file tail $input_bd] ne "navigator_ps.bd"} {
    error {expected the Navigator PS block design}
}
if {$axis_bytes != 8 || $btt_bits < 16 || $btt_bits > 26 || $address_bits != 32 || $dre != 0} {
    error {unsupported transport for the Navigator Simple DMA probe}
}
if {[file exists $out]} { error "build directory already exists: $out" }

set part xc7z020clg400-2
set project navigator_dma_probe
create_project $project [file join $out project] -part $part
set bd_dir [file join $out project ${project}.srcs sources_1 bd navigator_ps]
file mkdir $bd_dir
set bd_copy [file join $bd_dir navigator_ps.bd]
file copy $input_bd $bd_copy
add_files -norecurse $bd_copy
open_bd_design $bd_copy

set ps [get_bd_cells ps7]
if {[llength $ps] != 1 || [get_property CONFIG.PCW_DDR_RAM_HIGHADDR $ps] ne "0x3FFFFFFF"} {
    error {unexpected Navigator PS DDR configuration}
}
set_property -dict [list \
    CONFIG.PCW_USE_M_AXI_GP0 {1} \
    CONFIG.PCW_USE_S_AXI_HP0 {1} \
    CONFIG.PCW_EN_CLK0_PORT {1} \
    CONFIG.PCW_EN_RST0_PORT {1} \
    CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ {100} \
    CONFIG.PCW_USE_FABRIC_INTERRUPT {1} \
    CONFIG.PCW_IRQ_F2P_INTR {1}] $ps

set dma [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_dma:7.1 accel_dma]
set bits [expr {$axis_bytes * 8}]
set_property -dict [list \
    CONFIG.c_include_sg {0} CONFIG.c_micro_dma {0} \
    CONFIG.c_include_mm2s {1} CONFIG.c_include_s2mm {1} \
    CONFIG.c_include_mm2s_dre $dre CONFIG.c_include_s2mm_dre $dre \
    CONFIG.c_addr_width $address_bits CONFIG.c_sg_length_width $btt_bits \
    CONFIG.c_m_axi_mm2s_data_width $bits CONFIG.c_m_axi_s2mm_data_width $bits \
    CONFIG.c_m_axis_mm2s_tdata_width $bits CONFIG.c_s_axis_s2mm_tdata_width $bits] $dma

set ctrl [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_interconnect:2.1 control_axi]
set data [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_interconnect:2.1 data_axi]
set_property -dict {CONFIG.NUM_SI 1 CONFIG.NUM_MI 1} $ctrl
set_property -dict {CONFIG.NUM_SI 2 CONFIG.NUM_MI 1} $data
connect_bd_intf_net [get_bd_intf_pins ps7/M_AXI_GP0] [get_bd_intf_pins control_axi/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins control_axi/M00_AXI] [get_bd_intf_pins accel_dma/S_AXI_LITE]
connect_bd_intf_net [get_bd_intf_pins accel_dma/M_AXI_MM2S] [get_bd_intf_pins data_axi/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins accel_dma/M_AXI_S2MM] [get_bd_intf_pins data_axi/S01_AXI]
connect_bd_intf_net [get_bd_intf_pins data_axi/M00_AXI] [get_bd_intf_pins ps7/S_AXI_HP0]
connect_bd_intf_net [get_bd_intf_pins accel_dma/M_AXIS_MM2S] [get_bd_intf_pins accel_dma/S_AXIS_S2MM]

set reset [create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:5.0 accel_reset]
# Vivado propagates FCLK_RESET0_N polarity. AUX is tied to an inactive low level.
set_property CONFIG.C_AUX_RESET_HIGH 1 $reset
set const_one [create_bd_cell -type ip -vlnv xilinx.com:ip:xlconstant:1.1 locked]
set_property -dict {CONFIG.CONST_VAL 1 CONFIG.CONST_WIDTH 1} $const_one
set const_zero [create_bd_cell -type ip -vlnv xilinx.com:ip:xlconstant:1.1 inactive]
set_property -dict {CONFIG.CONST_VAL 0 CONFIG.CONST_WIDTH 1} $const_zero
connect_bd_net [get_bd_pins ps7/FCLK_RESET0_N] [get_bd_pins accel_reset/ext_reset_in]
connect_bd_net [get_bd_pins locked/dout] [get_bd_pins accel_reset/dcm_locked]
connect_bd_net [get_bd_pins inactive/dout] [get_bd_pins {accel_reset/aux_reset_in accel_reset/mb_debug_sys_rst}]
connect_bd_net [get_bd_pins ps7/FCLK_CLK0] [get_bd_pins {
    ps7/M_AXI_GP0_ACLK ps7/S_AXI_HP0_ACLK accel_reset/slowest_sync_clk
    control_axi/ACLK control_axi/S00_ACLK control_axi/M00_ACLK
    data_axi/ACLK data_axi/S00_ACLK data_axi/S01_ACLK data_axi/M00_ACLK
    accel_dma/s_axi_lite_aclk accel_dma/m_axi_mm2s_aclk accel_dma/m_axi_s2mm_aclk
}]
connect_bd_net [get_bd_pins accel_reset/interconnect_aresetn] [get_bd_pins {control_axi/ARESETN data_axi/ARESETN}]
connect_bd_net [get_bd_pins accel_reset/peripheral_aresetn] [get_bd_pins {
    control_axi/S00_ARESETN control_axi/M00_ARESETN
    data_axi/S00_ARESETN data_axi/S01_ARESETN data_axi/M00_ARESETN
    accel_dma/axi_resetn
}]

set irq [create_bd_cell -type ip -vlnv xilinx.com:ip:xlconcat:2.1 accel_irq]
set_property CONFIG.NUM_PORTS 2 $irq
connect_bd_net [get_bd_pins accel_dma/mm2s_introut] [get_bd_pins accel_irq/In0]
connect_bd_net [get_bd_pins accel_dma/s2mm_introut] [get_bd_pins accel_irq/In1]
connect_bd_net [get_bd_pins accel_irq/dout] [get_bd_pins ps7/IRQ_F2P]

assign_bd_address -offset 0x40400000 -range 0x00010000 \
    -target_address_space [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs accel_dma/S_AXI_LITE/Reg]
assign_bd_address
validate_bd_design
if {[get_property CONFIG.C_EXT_RESET_HIGH $reset] != 0 ||
    [get_property CONFIG.C_AUX_RESET_HIGH $reset] != 1} {
    error {expected active-low FCLK reset and active-high auxiliary reset}
}
save_bd_design
set bd [get_files navigator_ps.bd]
generate_target all $bd
add_files -norecurse [make_wrapper -files $bd -top]
set_property top navigator_ps_wrapper [current_fileset]
update_compile_order -fileset sources_1
write_bd_tcl -force [file join $out validated_dma_bd.tcl]
write_hw_platform -fixed -file [file join $out navigator_dma_probe.xsa]

set f [open [file join $out ip_properties.txt] w]
foreach cell_name {ps7 accel_dma accel_reset accel_irq} {
    puts $f "\n$cell_name"
    set cell [get_bd_cells $cell_name]
    foreach key [lsort [lsearch -all -inline -glob [list_property $cell] CONFIG.*]] {
        puts $f "$key=[get_property $key $cell]"
    }
}
close $f
puts {PASS: NAVIGATOR_DMA_PROBE_XSA}
