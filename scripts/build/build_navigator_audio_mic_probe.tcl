# Build the real ES8388 ADC -> finite capture -> independent Audio SG path.
# Optional final argument enables the fixed real projection core for a joint board probe.
if {$argc ni {6 7 8}} {
    error {usage: <new-dir> <validated-joint-bd> <m6-package.sv> <m6-board.tcl> <audio-package.sv> <audio-board.tcl> ?JOINT_PROBE ?projection-constants.sv??}
}
set hybrid 0
if {$argc >= 7} {
    if {[lindex $argv 6] ne {JOINT_PROBE}} { error {optional mode must be JOINT_PROBE} }
    set hybrid 1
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
set projection_btt_bits 16
source $m6_config
source $audio_config
if {$hybrid && (![info exists projection_replay] || !$projection_replay)} {
    error {JOINT_PROBE requires the frozen P4-005 projection M6 profile}
}
if {$audio_dma_base != 0x40410000 || $audio_gpio_base != 0x43c20000 ||
    $audio_audio_spi != 32 || $audio_fclk_index != 15} {
    error {unexpected audio MIC path identity}
}
set root [file normalize [file join [file dirname [info script]] ../..]]
if {$hybrid} {
    set projection_package [file join $root model prepared 20261123-navigator-8x8-reference reference_constants.sv]
    if {$argc == 8} { set projection_package [file normalize [lindex $argv 7]] }
    if {$projection_btt_bits ni {16 17} || ![file isfile $projection_package]} {
        error {missing or unsupported projection profile}
    }
    set tile_file [open $projection_package r]
    set tile_source [read $tile_file]
    close $tile_file
    set tile_side [expr {$projection_btt_bits == 17 ? 16 : 8}]
    if {![regexp [format {TILE_M\s*=\s*%d\s*,\s*TILE_N\s*=\s*%d\s*,\s*TILE_K\s*=\s*64\s*,\s*AXIS_BYTES\s*=\s*8\s*;} $tile_side $tile_side] $tile_source]} {
        error {projection package and DMA length profile disagree}
    }
    if {$tile_side == 16} {
        set m6_file [open $m6_package r]
        set m6_source [read $m6_file]
        close $m6_file
        if {$fixture_id != 0xf6001000 || ![regexp {BUILD_ID\s*=\s*32'hf6000010;} $m6_source] ||
            ![regexp {CONFIG_ID\s*=\s*32'hf6000310;} $m6_source]} {
            error {17-bit profile requires the frozen 16x16 M6 identity}
        }
    }
}
set rtl [file join $root pl rtl]
set project navigator_audio_mic
file mkdir $out
create_project $project [file join $out project] -part $part
set_property target_language Verilog [current_project]
set_property XPM_LIBRARIES {XPM_CDC XPM_FIFO XPM_MEMORY} [current_project]
set_param general.maxThreads 2
add_files -norecurse $m6_package
add_files -norecurse $audio_package
foreach name {axil_frontend register_file work_validator work_sequencer event_irq control_counters accelerator_control_top} {
    add_files -norecurse [file join $rtl control ${name}.sv]
}
foreach name {m6_joint_axis_stub.sv navigator_m6_joint_probe.v navigator_audio_mic_source.sv navigator_audio_mic_top.v} {
    add_files -norecurse [file join $rtl integration $name]
}
if {$hybrid} {
    add_files -norecurse $projection_package
    foreach name {tile_ram.sv operand_reader.sv m7_projection_feed.sv result_store.sv axis_tx_packer.sv m7_projection_work.sv} {
        add_files -norecurse [file join $rtl dataflow $name]
    }
    foreach name {systolic_array.sv compute_engine_top.sv} {
        add_files -norecurse [file join $rtl compute $name]
    }
    add_files -norecurse [file join $rtl integration navigator_projection_core.sv]
}
foreach name {audio_cdc_fifo.sv audio_finite_capture.sv es8388_capture_init.sv i2s_rx.sv pcm_packetizer.sv} {
    add_files -norecurse [file join $rtl audio $name]
}
add_files -fileset constrs_1 [file join $root pl constraints navigator_audio_mic.xdc]

create_ip -name clk_wiz -vendor xilinx.com -library ip -module_name es8388_smoke_clock
set_property -dict [list \
    CONFIG.PRIM_IN_FREQ 50.000 \
    CONFIG.PRIM_SOURCE {Global buffer} \
    CONFIG.CLKOUT1_REQUESTED_OUT_FREQ 12.288 \
    CONFIG.USE_RESET true \
    CONFIG.USE_LOCKED true] [get_ips es8388_smoke_clock]

set bd_copy [file join $out project ${project}.srcs sources_1 bd navigator_ps navigator_ps.bd]
file mkdir [file dirname $bd_copy]
file copy $input_bd $bd_copy
add_files -norecurse $bd_copy
open_bd_design $bd_copy
if {$hybrid && [get_property CONFIG.c_sg_length_width [get_bd_cells accel_dma]] != $projection_btt_bits} {
    error {HP0 DMA length in the base BD does not match the projection profile}
}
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
set_property -dict {CONFIG.C_IS_DUAL 1 CONFIG.C_GPIO_WIDTH 32 CONFIG.C_ALL_OUTPUTS 1 \
    CONFIG.C_DOUT_DEFAULT 0x00000000 CONFIG.C_GPIO2_WIDTH 32 CONFIG.C_ALL_INPUTS_2 1 \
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
save_bd_design
write_bd_tcl -force [file join $out validated_audio_mic_bd.tcl]
set bd [get_files navigator_ps.bd]
set_property source_mgmt_mode None [current_project]
set_property SYNTH_CHECKPOINT_MODE None $bd
generate_target all $bd
set_property GENERATE_SYNTH_CHECKPOINT false [get_files es8388_smoke_clock.xci]
generate_target all [get_ips es8388_smoke_clock]
set_property top navigator_audio_mic_top [current_fileset]
update_compile_order -fileset sources_1
report_compile_order -file [file join $out compile_order.txt]
set params [list "AXIL_BASE_ADDR=32'h[format %08x $m6_base]" "FIXTURE_ID=32'h4d49434d" "PROJECTION_REPLAY=$hybrid"]
if {$hybrid} { lappend params "M6_FIXTURE_ID=32'h[format %08x $fixture_id]" }
synth_design -top navigator_audio_mic_top -part $part -generic $params
opt_design
place_design
route_design
report_timing_summary -report_unconstrained -file [file join $out implemented_timing.rpt]
report_utilization -hierarchical -file [file join $out implemented_utilization.rpt]
report_route_status -file [file join $out route_status.rpt]
set setup [get_timing_paths -max_paths 1 -delay_type max]
set hold [get_timing_paths -max_paths 1 -delay_type min]
if {![llength $setup] || ![llength $hold] || [get_property SLACK $setup] < 0.0 || [get_property SLACK $hold] < 0.0} {
    error {real MIC audio SG path has a timing violation or no constrained path}
}
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]
write_bitstream [file join $out navigator_audio_mic_probe.bit]
puts {PASS: NAVIGATOR_AUDIO_MIC_PROBE_IMPLEMENTED}
