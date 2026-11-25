# Build a test-only independent audio SG path on the validated hw4 joint BD.
if {$argc != 6} {
    error {usage: <new-dir> <validated-hw4-bd> <m6-package.sv> <m6-board.tcl> <audio-package.sv> <audio-board.tcl>}
}
lassign $argv out input_bd m6_package m6_config audio_package audio_config
foreach name {out input_bd m6_package m6_config audio_package audio_config} {
    set $name [file normalize [set $name]]
}
if {[file exists $out] || [file tail $input_bd] ne {navigator_ps.bd}} {
    error {expected fresh output and the validated hw4 Navigator BD}
}
foreach input [list $input_bd $m6_package $m6_config $audio_package $audio_config] {
    if {![file isfile $input]} { error "missing input $input" }
}
source $m6_config
source $audio_config
if {$audio_dma_base != 0x40410000 || $audio_gpio_base != 0x43c20000 ||
    $audio_audio_spi != 32 || $audio_fclk_index != 15} {
    error {unexpected synthetic audio fixture identity}
}
set root [file normalize [file join [file dirname [info script]] ../..]]
set rtl [file join $root pl rtl]
set project navigator_audio_sg
create_project $project [file join $out project] -part $part
add_files -norecurse $m6_package
add_files -norecurse $audio_package
foreach name {axil_frontend register_file work_validator work_sequencer event_irq control_counters accelerator_control_top} {
    add_files -norecurse [file join $rtl control ${name}.sv]
}
foreach name {m6_joint_axis_stub.sv navigator_m6_joint_probe.v audio_sg_synthetic_source.sv navigator_audio_sg_top.v} {
    add_files -norecurse [file join $rtl integration $name]
}
set bd_copy [file join $out project ${project}.srcs sources_1 bd navigator_ps navigator_ps.bd]
file mkdir [file dirname $bd_copy]
file copy $input_bd $bd_copy
add_files -norecurse $bd_copy
open_bd_design $bd_copy

set_property CONFIG.PCW_USE_S_AXI_HP1 1 [get_bd_cells ps7]
set_property CONFIG.NUM_MI 5 [get_bd_cells control_axi]
set_property CONFIG.NUM_PORTS 4 [get_bd_cells accel_irq]
set dma [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_dma:7.1 audio_dma]
set_property -dict {
    CONFIG.c_include_sg 1 CONFIG.c_micro_dma 0 CONFIG.c_include_mm2s 0 CONFIG.c_include_s2mm 1
    CONFIG.c_include_s2mm_dre 0 CONFIG.c_addr_width 32 CONFIG.c_sg_length_width 16
    CONFIG.c_sg_include_stscntrl_strm 0 CONFIG.c_sg_use_stsapp_length 0
    CONFIG.c_m_axi_s2mm_data_width 64 CONFIG.c_s_axis_s2mm_tdata_width 32
} $dma
set data [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_interconnect:2.1 audio_data_axi]
set_property -dict {CONFIG.NUM_SI 2 CONFIG.NUM_MI 1} $data
set reset [create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:5.0 audio_reset]
set_property CONFIG.C_AUX_RESET_HIGH 1 $reset
set gpio [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_gpio:2.0 audio_gpio]
set_property -dict {CONFIG.C_IS_DUAL 1 CONFIG.C_GPIO_WIDTH 32 CONFIG.C_ALL_OUTPUTS 1
    CONFIG.C_DOUT_DEFAULT 0x00000000 CONFIG.C_GPIO2_WIDTH 32 CONFIG.C_ALL_INPUTS_2 1
    CONFIG.C_TRI_DEFAULT_2 0xFFFFFFFF CONFIG.C_INTERRUPT_PRESENT 0} $gpio

set audio [create_bd_intf_port -mode Slave -vlnv xilinx.com:interface:axis_rtl:1.0 AUDIO_AXIS]
set_property -dict {CONFIG.TDATA_NUM_BYTES 4 CONFIG.HAS_TKEEP 1 CONFIG.HAS_TLAST 1 CONFIG.HAS_TREADY 1} $audio
set audio_clk [create_bd_port -dir O -type clk audio_clk]
set audio_rst [create_bd_port -dir O -type rst audio_rst]
set_property CONFIG.POLARITY ACTIVE_HIGH $audio_rst
set_property -dict {CONFIG.ASSOCIATED_BUSIF AUDIO_AXIS CONFIG.ASSOCIATED_RESET audio_rst} $audio_clk
create_bd_port -dir O -from 31 -to 0 audio_gpio_control
create_bd_port -dir I -from 31 -to 0 audio_gpio_status
connect_bd_intf_net [get_bd_intf_pins control_axi/M03_AXI] [get_bd_intf_pins audio_dma/S_AXI_LITE]
connect_bd_intf_net [get_bd_intf_pins control_axi/M04_AXI] [get_bd_intf_pins audio_gpio/S_AXI]
connect_bd_intf_net $audio [get_bd_intf_pins audio_dma/S_AXIS_S2MM]
connect_bd_intf_net [get_bd_intf_pins audio_dma/M_AXI_SG] [get_bd_intf_pins audio_data_axi/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins audio_dma/M_AXI_S2MM] [get_bd_intf_pins audio_data_axi/S01_AXI]
connect_bd_intf_net [get_bd_intf_pins audio_data_axi/M00_AXI] [get_bd_intf_pins ps7/S_AXI_HP1]
connect_bd_net [get_bd_pins audio_dma/s2mm_introut] [get_bd_pins accel_irq/In3]
connect_bd_net [get_bd_pins audio_gpio/gpio_io_o] [get_bd_ports audio_gpio_control]
connect_bd_net [get_bd_ports audio_gpio_status] [get_bd_pins audio_gpio/gpio2_io_i]
connect_bd_net [get_bd_pins ps7/FCLK_RESET0_N] [get_bd_pins audio_reset/ext_reset_in]
connect_bd_net [get_bd_pins locked/dout] [get_bd_pins audio_reset/dcm_locked]
connect_bd_net [get_bd_pins inactive/dout] [get_bd_pins {audio_reset/aux_reset_in audio_reset/mb_debug_sys_rst}]
connect_bd_net [get_bd_pins ps7/FCLK_CLK0] [get_bd_pins {
    ps7/S_AXI_HP1_ACLK control_axi/M03_ACLK control_axi/M04_ACLK audio_reset/slowest_sync_clk
    audio_data_axi/ACLK audio_data_axi/S00_ACLK audio_data_axi/S01_ACLK audio_data_axi/M00_ACLK
    audio_dma/s_axi_lite_aclk audio_dma/m_axi_sg_aclk audio_dma/m_axi_s2mm_aclk audio_gpio/s_axi_aclk
}] $audio_clk
connect_bd_net [get_bd_pins audio_reset/interconnect_aresetn] [get_bd_pins audio_data_axi/ARESETN]
connect_bd_net [get_bd_pins audio_reset/peripheral_aresetn] [get_bd_pins {
    audio_data_axi/S00_ARESETN audio_data_axi/S01_ARESETN audio_data_axi/M00_ARESETN
    audio_dma/axi_resetn audio_gpio/s_axi_aresetn
}]
connect_bd_net [get_bd_pins accel_reset/peripheral_aresetn] [get_bd_pins {control_axi/M03_ARESETN control_axi/M04_ARESETN}]
connect_bd_net [get_bd_pins audio_reset/peripheral_reset] $audio_rst
assign_bd_address -offset $audio_dma_base -range $audio_window_bytes -target_address_space [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs audio_dma/S_AXI_LITE/Reg]
assign_bd_address -offset $audio_gpio_base -range $audio_window_bytes -target_address_space [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs audio_gpio/S_AXI/Reg]
assign_bd_address
validate_bd_design
foreach property {CONFIG.c_sg_include_stscntrl_strm CONFIG.c_sg_use_stsapp_length} {
    if {[get_property $property $dma] ne {0}} { error "audio DMA $property must be 0" }
}
if {[llength [get_bd_intf_pins -quiet audio_dma/S_AXIS_STS]] != 0} {
    error {audio DMA status stream interface must be disabled}
}
if {[get_property CONFIG.C_EXT_RESET_HIGH $reset] != 0 || [get_property CONFIG.C_AUX_RESET_HIGH $reset] != 1} {
    error {unexpected audio reset polarity}
}
save_bd_design
write_bd_tcl -force [file join $out validated_audio_sg_bd.tcl]
set bd [get_files navigator_ps.bd]
set_property source_mgmt_mode None [current_project]
set_property SYNTH_CHECKPOINT_MODE None $bd
generate_target all $bd
foreach property {CONFIG.c_sg_include_stscntrl_strm CONFIG.c_sg_use_stsapp_length} {
    if {[get_property $property $dma] ne {0}} { error "generated audio DMA $property must be 0" }
}
if {[llength [get_bd_intf_pins -quiet audio_dma/S_AXIS_STS]] != 0} {
    error {generated audio DMA status stream interface must be disabled}
}
set dma_vhd [glob -nocomplain -directory [file join $out project] *.gen/sources_1/bd/navigator_ps/ip/*audio_dma*/synth/*audio_dma*.vhd]
if {[llength $dma_vhd] != 1} { error "expected one generated audio DMA synthesis VHDL, found [llength $dma_vhd]" }
set fh [open [lindex $dma_vhd 0] r]
set dma_vhd_text [read $fh]
close $fh
foreach generic {C_SG_INCLUDE_STSCNTRL_STRM C_SG_USE_STSAPP_LENGTH} {
    if {![regexp [format {%s\s*=>\s*0\s*[,)]} $generic] $dma_vhd_text]} {
        error "generated audio DMA generic $generic is not 0"
    }
}
set_property top navigator_audio_sg_top [current_fileset]
set_param general.maxThreads 2
report_compile_order -file [file join $out compile_order.txt]
set params [list "AXIL_BASE_ADDR=32'h[format %08x $m6_base]" "FIXTURE_ID=32'h[format %08x $fixture_id]"]
synth_design -top navigator_audio_sg_top -part $part -generic $params
opt_design
place_design
route_design
report_timing_summary -report_unconstrained -file [file join $out implemented_timing.rpt]
report_utilization -hierarchical -file [file join $out implemented_utilization.rpt]
report_route_status -file [file join $out route_status.rpt]
set setup [get_timing_paths -max_paths 1 -delay_type max]
set hold [get_timing_paths -max_paths 1 -delay_type min]
if {![llength $setup] || ![llength $hold] || [get_property SLACK $setup] < 0.0 || [get_property SLACK $hold] < 0.0} {
    error {fixture has a timing violation or no constrained path}
}
write_bitstream [file join $out navigator_audio_sg_probe.bit]
puts {PASS: NAVIGATOR_AUDIO_SG_PROBE_IMPLEMENTED}
