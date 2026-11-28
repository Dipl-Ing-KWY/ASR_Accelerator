
################################################################
# This is a generated script based on design: navigator_ps
#
# Though there are limitations about the generated script,
# the main purpose of this utility is to make learning
# IP Integrator Tcl commands easier.
################################################################

namespace eval _tcl {
proc get_script_folder {} {
   set script_path [file normalize [info script]]
   set script_folder [file dirname $script_path]
   return $script_folder
}
}
variable script_folder
set script_folder [_tcl::get_script_folder]

################################################################
# Check if script is running in correct Vivado version.
################################################################
set scripts_vivado_version 2025.2
set current_vivado_version [version -short]

if { [string first $scripts_vivado_version $current_vivado_version] == -1 } {
   puts ""
   if { [string compare $scripts_vivado_version $current_vivado_version] > 0 } {
      catch {common::send_gid_msg -ssname BD::TCL -id 2042 -severity "ERROR" " This script was generated using Vivado <$scripts_vivado_version> and is being run in <$current_vivado_version> of Vivado. Sourcing the script failed since it was created with a future version of Vivado."}

   } else {
     catch {common::send_gid_msg -ssname BD::TCL -id 2041 -severity "ERROR" "This script was generated using Vivado <$scripts_vivado_version> and is being run in <$current_vivado_version> of Vivado. Please run the script in Vivado <$scripts_vivado_version> then open the design in Vivado <$current_vivado_version>. Upgrade the design by running \"Tools => Report => Report IP Status...\", then run write_bd_tcl to create an updated script."}

   }

   return 1
}

################################################################
# START
################################################################

# To test this script, run the following commands from Vivado Tcl console:
# source navigator_ps_script.tcl

# If there is no project opened, this script will create a
# project, but make sure you do not have an existing project
# <./myproj/project_1.xpr> in the current working folder.

set list_projs [get_projects -quiet]
if { $list_projs eq "" } {
   create_project project_1 myproj -part xc7z020clg400-2
}


# CHANGE DESIGN NAME HERE
variable design_name
set design_name navigator_ps

# If you do not already have an existing IP Integrator design open,
# you can create a design using the following command:
#    create_bd_design $design_name

# Creating design if needed
set errMsg ""
set nRet 0

set cur_design [current_bd_design -quiet]
set list_cells [get_bd_cells -quiet]

if { ${design_name} eq "" } {
   # USE CASES:
   #    1) Design_name not set

   set errMsg "Please set the variable <design_name> to a non-empty value."
   set nRet 1

} elseif { ${cur_design} ne "" && ${list_cells} eq "" } {
   # USE CASES:
   #    2): Current design opened AND is empty AND names same.
   #    3): Current design opened AND is empty AND names diff; design_name NOT in project.
   #    4): Current design opened AND is empty AND names diff; design_name exists in project.

   if { $cur_design ne $design_name } {
      common::send_gid_msg -ssname BD::TCL -id 2001 -severity "INFO" "Changing value of <design_name> from <$design_name> to <$cur_design> since current design is empty."
      set design_name [get_property NAME $cur_design]
   }
   common::send_gid_msg -ssname BD::TCL -id 2002 -severity "INFO" "Constructing design in IPI design <$cur_design>..."

} elseif { ${cur_design} ne "" && $list_cells ne "" && $cur_design eq $design_name } {
   # USE CASES:
   #    5) Current design opened AND has components AND same names.

   set errMsg "Design <$design_name> already exists in your project, please set the variable <design_name> to another value."
   set nRet 1
} elseif { [get_files -quiet ${design_name}.bd] ne "" } {
   # USE CASES: 
   #    6) Current opened design, has components, but diff names, design_name exists in project.
   #    7) No opened design, design_name exists in project.

   set errMsg "Design <$design_name> already exists in your project, please set the variable <design_name> to another value."
   set nRet 2

} else {
   # USE CASES:
   #    8) No opened design, design_name not in project.
   #    9) Current opened design, has components, but diff names, design_name not in project.

   common::send_gid_msg -ssname BD::TCL -id 2003 -severity "INFO" "Currently there is no design <$design_name> in project, so creating one..."

   create_bd_design $design_name

   common::send_gid_msg -ssname BD::TCL -id 2004 -severity "INFO" "Making design <$design_name> as current_bd_design."
   current_bd_design $design_name

}

common::send_gid_msg -ssname BD::TCL -id 2005 -severity "INFO" "Currently the variable <design_name> is equal to \"$design_name\"."

if { $nRet != 0 } {
   catch {common::send_gid_msg -ssname BD::TCL -id 2006 -severity "ERROR" $errMsg}
   return $nRet
}

set bCheckIPsPassed 1
##################################################################
# CHECK IPs
##################################################################
set bCheckIPs 1
if { $bCheckIPs == 1 } {
   set list_check_ips "\ 
xilinx.com:ip:processing_system7:5.5\
xilinx.com:ip:axi_dma:7.1\
xilinx.com:ip:proc_sys_reset:5.0\
xilinx.com:ip:xlconstant:1.1\
xilinx.com:ip:xlconcat:2.1\
xilinx.com:ip:axi_gpio:2.0\
"

   set list_ips_missing ""
   common::send_gid_msg -ssname BD::TCL -id 2011 -severity "INFO" "Checking if the following IPs exist in the project's IP catalog: $list_check_ips ."

   foreach ip_vlnv $list_check_ips {
      set ip_obj [get_ipdefs -all $ip_vlnv]
      if { $ip_obj eq "" } {
         lappend list_ips_missing $ip_vlnv
      }
   }

   if { $list_ips_missing ne "" } {
      catch {common::send_gid_msg -ssname BD::TCL -id 2012 -severity "ERROR" "The following IPs are not found in the IP Catalog:\n  $list_ips_missing\n\nResolution: Please add the repository containing the IP(s) to the project." }
      set bCheckIPsPassed 0
   }

}

if { $bCheckIPsPassed != 1 } {
  common::send_gid_msg -ssname BD::TCL -id 2023 -severity "WARNING" "Will not continue with creation of design due to the error(s) above."
  return 3
}

##################################################################
# DESIGN PROCs
##################################################################



# Procedure to create entire design; Provide argument to make
# procedure reusable. If parentCell is "", will use root.
proc create_root_design { parentCell } {

  variable script_folder
  variable design_name

  if { $parentCell eq "" } {
     set parentCell [get_bd_cells /]
  }

  # Get object for parentCell
  set parentObj [get_bd_cells $parentCell]
  if { $parentObj == "" } {
     catch {common::send_gid_msg -ssname BD::TCL -id 2090 -severity "ERROR" "Unable to find parent cell <$parentCell>!"}
     return
  }

  # Make sure parentObj is hier blk
  set parentType [get_property TYPE $parentObj]
  if { $parentType ne "hier" } {
     catch {common::send_gid_msg -ssname BD::TCL -id 2091 -severity "ERROR" "Parent <$parentObj> has TYPE = <$parentType>. Expected to be <hier>."}
     return
  }

  # Save current instance; Restore later
  set oldCurInst [current_bd_instance .]

  # Set parent object as current
  current_bd_instance $parentObj


  # Create interface ports
  set DDR [ create_bd_intf_port -mode Master -vlnv xilinx.com:interface:ddrx_rtl:1.0 DDR ]

  set FIXED_IO [ create_bd_intf_port -mode Master -vlnv xilinx.com:display_processing_system7:fixedio_rtl:1.0 FIXED_IO ]

  set M6_AXI [ create_bd_intf_port -mode Master -vlnv xilinx.com:interface:aximm_rtl:1.0 M6_AXI ]
  set_property -dict [ list \
   CONFIG.ADDR_WIDTH {32} \
   CONFIG.DATA_WIDTH {32} \
   CONFIG.PROTOCOL {AXI4LITE} \
   ] $M6_AXI

  set M6_IN_AXIS [ create_bd_intf_port -mode Master -vlnv xilinx.com:interface:axis_rtl:1.0 M6_IN_AXIS ]

  set M6_OUT_AXIS [ create_bd_intf_port -mode Slave -vlnv xilinx.com:interface:axis_rtl:1.0 M6_OUT_AXIS ]
  set_property -dict [ list \
   CONFIG.HAS_TKEEP {1} \
   CONFIG.HAS_TLAST {1} \
   CONFIG.HAS_TREADY {1} \
   CONFIG.HAS_TSTRB {0} \
   CONFIG.LAYERED_METADATA {undef} \
   CONFIG.TDATA_NUM_BYTES {8} \
   CONFIG.TDEST_WIDTH {0} \
   CONFIG.TID_WIDTH {0} \
   CONFIG.TUSER_WIDTH {0} \
   ] $M6_OUT_AXIS

  set AUDIO_AXIS [ create_bd_intf_port -mode Slave -vlnv xilinx.com:interface:axis_rtl:1.0 AUDIO_AXIS ]
  set_property -dict [ list \
   CONFIG.HAS_TKEEP {1} \
   CONFIG.HAS_TLAST {1} \
   CONFIG.HAS_TREADY {1} \
   CONFIG.HAS_TSTRB {0} \
   CONFIG.LAYERED_METADATA {undef} \
   CONFIG.TDATA_NUM_BYTES {4} \
   CONFIG.TDEST_WIDTH {0} \
   CONFIG.TID_WIDTH {0} \
   CONFIG.TUSER_WIDTH {0} \
   ] $AUDIO_AXIS

  set PLAYBACK_AXIS [ create_bd_intf_port -mode Master -vlnv xilinx.com:interface:axis_rtl:1.0 PLAYBACK_AXIS ]


  # Create ports
  set joint_clk [ create_bd_port -dir O -type clk joint_clk ]
  set_property -dict [ list \
   CONFIG.ASSOCIATED_BUSIF {M6_AXI:M6_IN_AXIS:M6_OUT_AXIS} \
   CONFIG.ASSOCIATED_RESET {joint_rst} \
 ] $joint_clk
  set joint_rst [ create_bd_port -dir O -from 0 -to 0 -type rst joint_rst ]
  set_property -dict [ list \
   CONFIG.POLARITY {ACTIVE_HIGH} \
 ] $joint_rst
  set joint_gpio_reset [ create_bd_port -dir O -from 0 -to 0 joint_gpio_reset ]
  set joint_gpio_status [ create_bd_port -dir I -from 31 -to 0 joint_gpio_status ]
  set joint_irq [ create_bd_port -dir I -type intr joint_irq ]
  set audio_clk [ create_bd_port -dir O -type clk audio_clk ]
  set_property -dict [ list \
   CONFIG.ASSOCIATED_BUSIF {AUDIO_AXIS:PLAYBACK_AXIS} \
   CONFIG.ASSOCIATED_RESET {audio_rst} \
 ] $audio_clk
  set audio_rst [ create_bd_port -dir O -from 0 -to 0 -type rst audio_rst ]
  set_property -dict [ list \
   CONFIG.POLARITY {ACTIVE_HIGH} \
 ] $audio_rst
  set audio_gpio_control [ create_bd_port -dir O -from 31 -to 0 audio_gpio_control ]
  set audio_gpio_status [ create_bd_port -dir I -from 31 -to 0 audio_gpio_status ]
  set tx_gpio_control [ create_bd_port -dir O -from 31 -to 0 tx_gpio_control ]
  set tx_gpio_status [ create_bd_port -dir I -from 31 -to 0 tx_gpio_status ]

  # Create instance: ps7, and set properties
  set ps7 [ create_bd_cell -type ip -vlnv xilinx.com:ip:processing_system7:5.5 ps7 ]
  set_property -dict [list \
    CONFIG.PCW_ACT_APU_PERIPHERAL_FREQMHZ {666.666687} \
    CONFIG.PCW_ACT_CAN_PERIPHERAL_FREQMHZ {10.000000} \
    CONFIG.PCW_ACT_DCI_PERIPHERAL_FREQMHZ {10.158730} \
    CONFIG.PCW_ACT_ENET0_PERIPHERAL_FREQMHZ {10.000000} \
    CONFIG.PCW_ACT_ENET1_PERIPHERAL_FREQMHZ {10.000000} \
    CONFIG.PCW_ACT_FPGA0_PERIPHERAL_FREQMHZ {100.000000} \
    CONFIG.PCW_ACT_FPGA1_PERIPHERAL_FREQMHZ {10.000000} \
    CONFIG.PCW_ACT_FPGA2_PERIPHERAL_FREQMHZ {10.000000} \
    CONFIG.PCW_ACT_FPGA3_PERIPHERAL_FREQMHZ {10.000000} \
    CONFIG.PCW_ACT_PCAP_PERIPHERAL_FREQMHZ {200.000000} \
    CONFIG.PCW_ACT_QSPI_PERIPHERAL_FREQMHZ {10.000000} \
    CONFIG.PCW_ACT_SDIO_PERIPHERAL_FREQMHZ {100.000000} \
    CONFIG.PCW_ACT_SMC_PERIPHERAL_FREQMHZ {10.000000} \
    CONFIG.PCW_ACT_SPI_PERIPHERAL_FREQMHZ {10.000000} \
    CONFIG.PCW_ACT_TPIU_PERIPHERAL_FREQMHZ {200.000000} \
    CONFIG.PCW_ACT_TTC0_CLK0_PERIPHERAL_FREQMHZ {111.111115} \
    CONFIG.PCW_ACT_TTC0_CLK1_PERIPHERAL_FREQMHZ {111.111115} \
    CONFIG.PCW_ACT_TTC0_CLK2_PERIPHERAL_FREQMHZ {111.111115} \
    CONFIG.PCW_ACT_TTC1_CLK0_PERIPHERAL_FREQMHZ {111.111115} \
    CONFIG.PCW_ACT_TTC1_CLK1_PERIPHERAL_FREQMHZ {111.111115} \
    CONFIG.PCW_ACT_TTC1_CLK2_PERIPHERAL_FREQMHZ {111.111115} \
    CONFIG.PCW_ACT_UART_PERIPHERAL_FREQMHZ {100.000000} \
    CONFIG.PCW_ACT_WDT_PERIPHERAL_FREQMHZ {111.111115} \
    CONFIG.PCW_CLK0_FREQ {100000000} \
    CONFIG.PCW_CLK1_FREQ {10000000} \
    CONFIG.PCW_CLK2_FREQ {10000000} \
    CONFIG.PCW_CLK3_FREQ {10000000} \
    CONFIG.PCW_DDR_RAM_HIGHADDR {0x3FFFFFFF} \
    CONFIG.PCW_EN_CLK0_PORT {1} \
    CONFIG.PCW_EN_DDR {1} \
    CONFIG.PCW_EN_EMIO_TTC0 {1} \
    CONFIG.PCW_EN_EMIO_UART0 {0} \
    CONFIG.PCW_EN_RST0_PORT {1} \
    CONFIG.PCW_EN_SDIO0 {1} \
    CONFIG.PCW_EN_TTC0 {1} \
    CONFIG.PCW_EN_UART0 {1} \
    CONFIG.PCW_FCLK_CLK0_BUF {TRUE} \
    CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ {100} \
    CONFIG.PCW_FPGA_FCLK0_ENABLE {1} \
    CONFIG.PCW_IRQ_F2P_INTR {1} \
    CONFIG.PCW_MIO_10_IOTYPE {LVCMOS 3.3V} \
    CONFIG.PCW_MIO_10_PULLUP {enabled} \
    CONFIG.PCW_MIO_10_SLEW {slow} \
    CONFIG.PCW_MIO_14_IOTYPE {LVCMOS 3.3V} \
    CONFIG.PCW_MIO_14_PULLUP {enabled} \
    CONFIG.PCW_MIO_14_SLEW {slow} \
    CONFIG.PCW_MIO_15_IOTYPE {LVCMOS 3.3V} \
    CONFIG.PCW_MIO_15_PULLUP {enabled} \
    CONFIG.PCW_MIO_15_SLEW {slow} \
    CONFIG.PCW_MIO_40_IOTYPE {LVCMOS 1.8V} \
    CONFIG.PCW_MIO_40_PULLUP {enabled} \
    CONFIG.PCW_MIO_40_SLEW {slow} \
    CONFIG.PCW_MIO_41_IOTYPE {LVCMOS 1.8V} \
    CONFIG.PCW_MIO_41_PULLUP {enabled} \
    CONFIG.PCW_MIO_41_SLEW {slow} \
    CONFIG.PCW_MIO_42_IOTYPE {LVCMOS 1.8V} \
    CONFIG.PCW_MIO_42_PULLUP {enabled} \
    CONFIG.PCW_MIO_42_SLEW {slow} \
    CONFIG.PCW_MIO_43_IOTYPE {LVCMOS 1.8V} \
    CONFIG.PCW_MIO_43_PULLUP {enabled} \
    CONFIG.PCW_MIO_43_SLEW {slow} \
    CONFIG.PCW_MIO_44_IOTYPE {LVCMOS 1.8V} \
    CONFIG.PCW_MIO_44_PULLUP {enabled} \
    CONFIG.PCW_MIO_44_SLEW {slow} \
    CONFIG.PCW_MIO_45_IOTYPE {LVCMOS 1.8V} \
    CONFIG.PCW_MIO_45_PULLUP {enabled} \
    CONFIG.PCW_MIO_45_SLEW {slow} \
    CONFIG.PCW_MIO_TREE_PERIPHERALS {unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#SD 0#unassigned#unassigned#unassigned#UART 0#UART 0#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#SD\
0#SD 0#SD 0#SD 0#SD 0#SD 0#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned} \
    CONFIG.PCW_MIO_TREE_SIGNALS {unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#cd#unassigned#unassigned#unassigned#rx#tx#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#clk#cmd#data[0]#data[1]#data[2]#data[3]#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned#unassigned}\
\
    CONFIG.PCW_PRESET_BANK0_VOLTAGE {LVCMOS 3.3V} \
    CONFIG.PCW_PRESET_BANK1_VOLTAGE {LVCMOS 1.8V} \
    CONFIG.PCW_SD0_GRP_CD_ENABLE {1} \
    CONFIG.PCW_SD0_GRP_CD_IO {MIO 10} \
    CONFIG.PCW_SD0_GRP_POW_ENABLE {0} \
    CONFIG.PCW_SD0_GRP_WP_ENABLE {0} \
    CONFIG.PCW_SD0_PERIPHERAL_ENABLE {1} \
    CONFIG.PCW_SD0_SD0_IO {MIO 40 .. 45} \
    CONFIG.PCW_SDIO_PERIPHERAL_FREQMHZ {100} \
    CONFIG.PCW_SDIO_PERIPHERAL_VALID {1} \
    CONFIG.PCW_TTC0_PERIPHERAL_ENABLE {1} \
    CONFIG.PCW_TTC0_TTC0_IO {EMIO} \
    CONFIG.PCW_TTC_PERIPHERAL_FREQMHZ {50} \
    CONFIG.PCW_UART0_BAUD_RATE {115200} \
    CONFIG.PCW_UART0_GRP_FULL_ENABLE {0} \
    CONFIG.PCW_UART0_PERIPHERAL_ENABLE {1} \
    CONFIG.PCW_UART0_UART0_IO {MIO 14 .. 15} \
    CONFIG.PCW_UART_PERIPHERAL_FREQMHZ {100} \
    CONFIG.PCW_UART_PERIPHERAL_VALID {1} \
    CONFIG.PCW_UIPARAM_ACT_DDR_FREQ_MHZ {533.333374} \
    CONFIG.PCW_UIPARAM_DDR_BL {8} \
    CONFIG.PCW_UIPARAM_DDR_BUS_WIDTH {32 Bit} \
    CONFIG.PCW_UIPARAM_DDR_MEMORY_TYPE {DDR 3 (Low Voltage)} \
    CONFIG.PCW_UIPARAM_DDR_PARTNO {MT41K256M16 RE-125} \
    CONFIG.PCW_USE_FABRIC_INTERRUPT {1} \
    CONFIG.PCW_USE_M_AXI_GP0 {1} \
    CONFIG.PCW_USE_S_AXI_HP0 {1} \
    CONFIG.PCW_USE_S_AXI_HP1 {1} \
  ] $ps7


  # Create instance: accel_dma, and set properties
  set accel_dma [ create_bd_cell -type ip -vlnv xilinx.com:ip:axi_dma:7.1 accel_dma ]
  set_property -dict [list \
    CONFIG.c_addr_width {32} \
    CONFIG.c_include_mm2s {1} \
    CONFIG.c_include_mm2s_dre {0} \
    CONFIG.c_include_s2mm {1} \
    CONFIG.c_include_s2mm_dre {0} \
    CONFIG.c_include_sg {0} \
    CONFIG.c_m_axi_mm2s_data_width {64} \
    CONFIG.c_m_axi_s2mm_data_width {64} \
    CONFIG.c_m_axis_mm2s_tdata_width {64} \
    CONFIG.c_micro_dma {0} \
    CONFIG.c_s_axis_s2mm_tdata_width {64} \
    CONFIG.c_sg_length_width {17} \
  ] $accel_dma


  # Create instance: control_axi, and set properties
  set control_axi [ create_bd_cell -type ip -vlnv xilinx.com:ip:axi_interconnect:2.1 control_axi ]
  set_property -dict [list \
    CONFIG.NUM_MI {7} \
    CONFIG.NUM_SI {1} \
  ] $control_axi


  # Create instance: data_axi, and set properties
  set data_axi [ create_bd_cell -type ip -vlnv xilinx.com:ip:axi_interconnect:2.1 data_axi ]
  set_property -dict [list \
    CONFIG.NUM_MI {1} \
    CONFIG.NUM_SI {2} \
  ] $data_axi


  # Create instance: accel_reset, and set properties
  set accel_reset [ create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:5.0 accel_reset ]
  set_property CONFIG.C_AUX_RESET_HIGH {1} $accel_reset


  # Create instance: locked, and set properties
  set locked [ create_bd_cell -type ip -vlnv xilinx.com:ip:xlconstant:1.1 locked ]
  set_property -dict [list \
    CONFIG.CONST_VAL {1} \
    CONFIG.CONST_WIDTH {1} \
  ] $locked


  # Create instance: inactive, and set properties
  set inactive [ create_bd_cell -type ip -vlnv xilinx.com:ip:xlconstant:1.1 inactive ]
  set_property -dict [list \
    CONFIG.CONST_VAL {0} \
    CONFIG.CONST_WIDTH {1} \
  ] $inactive


  # Create instance: accel_irq, and set properties
  set accel_irq [ create_bd_cell -type ip -vlnv xilinx.com:ip:xlconcat:2.1 accel_irq ]
  set_property CONFIG.NUM_PORTS {5} $accel_irq


  # Create instance: m6_gpio, and set properties
  set m6_gpio [ create_bd_cell -type ip -vlnv xilinx.com:ip:axi_gpio:2.0 m6_gpio ]
  set_property -dict [list \
    CONFIG.C_ALL_INPUTS_2 {1} \
    CONFIG.C_ALL_OUTPUTS {1} \
    CONFIG.C_DOUT_DEFAULT {0x00000000} \
    CONFIG.C_GPIO2_WIDTH {32} \
    CONFIG.C_GPIO_WIDTH {1} \
    CONFIG.C_INTERRUPT_PRESENT {0} \
    CONFIG.C_IS_DUAL {1} \
  ] $m6_gpio


  # Create instance: audio_dma, and set properties
  set audio_dma [ create_bd_cell -type ip -vlnv xilinx.com:ip:axi_dma:7.1 audio_dma ]
  set_property -dict [list \
    CONFIG.c_addr_width {32} \
    CONFIG.c_include_mm2s {0} \
    CONFIG.c_include_s2mm {1} \
    CONFIG.c_include_s2mm_dre {0} \
    CONFIG.c_include_sg {1} \
    CONFIG.c_m_axi_s2mm_data_width {64} \
    CONFIG.c_micro_dma {0} \
    CONFIG.c_s_axis_s2mm_tdata_width {32} \
    CONFIG.c_sg_include_stscntrl_strm {0} \
    CONFIG.c_sg_length_width {16} \
  ] $audio_dma


  # Create instance: audio_data_axi, and set properties
  set audio_data_axi [ create_bd_cell -type ip -vlnv xilinx.com:ip:axi_interconnect:2.1 audio_data_axi ]
  set_property -dict [list \
    CONFIG.NUM_MI {1} \
    CONFIG.NUM_SI {4} \
  ] $audio_data_axi


  # Create instance: audio_reset, and set properties
  set audio_reset [ create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:5.0 audio_reset ]
  set_property CONFIG.C_AUX_RESET_HIGH {1} $audio_reset


  # Create instance: audio_gpio, and set properties
  set audio_gpio [ create_bd_cell -type ip -vlnv xilinx.com:ip:axi_gpio:2.0 audio_gpio ]
  set_property -dict [list \
    CONFIG.C_ALL_INPUTS_2 {1} \
    CONFIG.C_ALL_OUTPUTS {1} \
    CONFIG.C_DOUT_DEFAULT {0x00000000} \
    CONFIG.C_GPIO2_WIDTH {32} \
    CONFIG.C_GPIO_WIDTH {32} \
    CONFIG.C_INTERRUPT_PRESENT {0} \
    CONFIG.C_IS_DUAL {1} \
  ] $audio_gpio


  # Create instance: tx_dma, and set properties
  set tx_dma [ create_bd_cell -type ip -vlnv xilinx.com:ip:axi_dma:7.1 tx_dma ]
  set_property -dict [list \
    CONFIG.c_addr_width {32} \
    CONFIG.c_include_mm2s {1} \
    CONFIG.c_include_mm2s_dre {0} \
    CONFIG.c_include_s2mm {0} \
    CONFIG.c_include_sg {1} \
    CONFIG.c_m_axi_mm2s_data_width {64} \
    CONFIG.c_m_axis_mm2s_tdata_width {32} \
    CONFIG.c_micro_dma {0} \
    CONFIG.c_sg_include_stscntrl_strm {0} \
    CONFIG.c_sg_length_width {23} \
  ] $tx_dma


  # Create instance: tx_gpio, and set properties
  set tx_gpio [ create_bd_cell -type ip -vlnv xilinx.com:ip:axi_gpio:2.0 tx_gpio ]
  set_property -dict [list \
    CONFIG.C_ALL_INPUTS_2 {1} \
    CONFIG.C_ALL_OUTPUTS {1} \
    CONFIG.C_DOUT_DEFAULT {0x00000000} \
    CONFIG.C_GPIO2_WIDTH {32} \
    CONFIG.C_GPIO_WIDTH {32} \
    CONFIG.C_INTERRUPT_PRESENT {0} \
    CONFIG.C_IS_DUAL {1} \
  ] $tx_gpio


  # Create interface connections
  connect_bd_intf_net -intf_net AUDIO_AXIS_1 [get_bd_intf_ports AUDIO_AXIS] [get_bd_intf_pins audio_dma/S_AXIS_S2MM]
  connect_bd_intf_net -intf_net M6_OUT_AXIS_1 [get_bd_intf_pins accel_dma/S_AXIS_S2MM] [get_bd_intf_ports M6_OUT_AXIS]
  connect_bd_intf_net -intf_net accel_dma_M_AXIS_MM2S [get_bd_intf_pins accel_dma/M_AXIS_MM2S] [get_bd_intf_ports M6_IN_AXIS]
  connect_bd_intf_net -intf_net accel_dma_M_AXI_MM2S [get_bd_intf_pins accel_dma/M_AXI_MM2S] [get_bd_intf_pins data_axi/S00_AXI]
  connect_bd_intf_net -intf_net accel_dma_M_AXI_S2MM [get_bd_intf_pins accel_dma/M_AXI_S2MM] [get_bd_intf_pins data_axi/S01_AXI]
  connect_bd_intf_net -intf_net audio_data_axi_M00_AXI [get_bd_intf_pins audio_data_axi/M00_AXI] [get_bd_intf_pins ps7/S_AXI_HP1]
  connect_bd_intf_net -intf_net audio_dma_M_AXI_S2MM [get_bd_intf_pins audio_dma/M_AXI_S2MM] [get_bd_intf_pins audio_data_axi/S01_AXI]
  connect_bd_intf_net -intf_net audio_dma_M_AXI_SG [get_bd_intf_pins audio_dma/M_AXI_SG] [get_bd_intf_pins audio_data_axi/S00_AXI]
  connect_bd_intf_net -intf_net control_axi_M00_AXI [get_bd_intf_pins control_axi/M00_AXI] [get_bd_intf_pins accel_dma/S_AXI_LITE]
  connect_bd_intf_net -intf_net control_axi_M01_AXI [get_bd_intf_pins control_axi/M01_AXI] [get_bd_intf_ports M6_AXI]
  connect_bd_intf_net -intf_net control_axi_M02_AXI [get_bd_intf_pins control_axi/M02_AXI] [get_bd_intf_pins m6_gpio/S_AXI]
  connect_bd_intf_net -intf_net control_axi_M03_AXI [get_bd_intf_pins control_axi/M03_AXI] [get_bd_intf_pins audio_dma/S_AXI_LITE]
  connect_bd_intf_net -intf_net control_axi_M04_AXI [get_bd_intf_pins control_axi/M04_AXI] [get_bd_intf_pins audio_gpio/S_AXI]
  connect_bd_intf_net -intf_net control_axi_M05_AXI [get_bd_intf_pins control_axi/M05_AXI] [get_bd_intf_pins tx_dma/S_AXI_LITE]
  connect_bd_intf_net -intf_net control_axi_M06_AXI [get_bd_intf_pins control_axi/M06_AXI] [get_bd_intf_pins tx_gpio/S_AXI]
  connect_bd_intf_net -intf_net data_axi_M00_AXI [get_bd_intf_pins data_axi/M00_AXI] [get_bd_intf_pins ps7/S_AXI_HP0]
  connect_bd_intf_net -intf_net ps7_DDR [get_bd_intf_pins ps7/DDR] [get_bd_intf_ports DDR]
  connect_bd_intf_net -intf_net ps7_FIXED_IO [get_bd_intf_pins ps7/FIXED_IO] [get_bd_intf_ports FIXED_IO]
  connect_bd_intf_net -intf_net ps7_M_AXI_GP0 [get_bd_intf_pins ps7/M_AXI_GP0] [get_bd_intf_pins control_axi/S00_AXI]
  connect_bd_intf_net -intf_net tx_dma_M_AXIS_MM2S [get_bd_intf_pins tx_dma/M_AXIS_MM2S] [get_bd_intf_ports PLAYBACK_AXIS]
  connect_bd_intf_net -intf_net tx_dma_M_AXI_MM2S [get_bd_intf_pins tx_dma/M_AXI_MM2S] [get_bd_intf_pins audio_data_axi/S03_AXI]
  connect_bd_intf_net -intf_net tx_dma_M_AXI_SG [get_bd_intf_pins tx_dma/M_AXI_SG] [get_bd_intf_pins audio_data_axi/S02_AXI]

  # Create port connections
  connect_bd_net -net accel_dma_mm2s_introut  [get_bd_pins accel_dma/mm2s_introut] \
  [get_bd_pins accel_irq/In0]
  connect_bd_net -net accel_dma_s2mm_introut  [get_bd_pins accel_dma/s2mm_introut] \
  [get_bd_pins accel_irq/In1]
  connect_bd_net -net accel_irq_dout  [get_bd_pins accel_irq/dout] \
  [get_bd_pins ps7/IRQ_F2P]
  connect_bd_net -net accel_reset_interconnect_aresetn  [get_bd_pins accel_reset/interconnect_aresetn] \
  [get_bd_pins control_axi/ARESETN] \
  [get_bd_pins data_axi/ARESETN]
  connect_bd_net -net accel_reset_peripheral_aresetn  [get_bd_pins accel_reset/peripheral_aresetn] \
  [get_bd_pins control_axi/S00_ARESETN] \
  [get_bd_pins control_axi/M00_ARESETN] \
  [get_bd_pins data_axi/S00_ARESETN] \
  [get_bd_pins data_axi/S01_ARESETN] \
  [get_bd_pins data_axi/M00_ARESETN] \
  [get_bd_pins accel_dma/axi_resetn] \
  [get_bd_pins control_axi/M01_ARESETN] \
  [get_bd_pins control_axi/M02_ARESETN] \
  [get_bd_pins m6_gpio/s_axi_aresetn] \
  [get_bd_pins control_axi/M03_ARESETN] \
  [get_bd_pins control_axi/M04_ARESETN] \
  [get_bd_pins control_axi/M05_ARESETN] \
  [get_bd_pins control_axi/M06_ARESETN]
  connect_bd_net -net accel_reset_peripheral_reset  [get_bd_pins accel_reset/peripheral_reset] \
  [get_bd_ports joint_rst]
  connect_bd_net -net audio_dma_s2mm_introut  [get_bd_pins audio_dma/s2mm_introut] \
  [get_bd_pins accel_irq/In3]
  connect_bd_net -net audio_gpio_gpio_io_o  [get_bd_pins audio_gpio/gpio_io_o] \
  [get_bd_ports audio_gpio_control]
  connect_bd_net -net audio_gpio_status_1  [get_bd_ports audio_gpio_status] \
  [get_bd_pins audio_gpio/gpio2_io_i]
  connect_bd_net -net audio_reset_interconnect_aresetn  [get_bd_pins audio_reset/interconnect_aresetn] \
  [get_bd_pins audio_data_axi/ARESETN]
  connect_bd_net -net audio_reset_peripheral_aresetn  [get_bd_pins audio_reset/peripheral_aresetn] \
  [get_bd_pins audio_data_axi/S00_ARESETN] \
  [get_bd_pins audio_data_axi/S01_ARESETN] \
  [get_bd_pins audio_data_axi/M00_ARESETN] \
  [get_bd_pins audio_dma/axi_resetn] \
  [get_bd_pins audio_gpio/s_axi_aresetn] \
  [get_bd_pins audio_data_axi/S02_ARESETN] \
  [get_bd_pins audio_data_axi/S03_ARESETN] \
  [get_bd_pins tx_dma/axi_resetn] \
  [get_bd_pins tx_gpio/s_axi_aresetn]
  connect_bd_net -net audio_reset_peripheral_reset  [get_bd_pins audio_reset/peripheral_reset] \
  [get_bd_ports audio_rst]
  connect_bd_net -net inactive_dout  [get_bd_pins inactive/dout] \
  [get_bd_pins accel_reset/aux_reset_in] \
  [get_bd_pins accel_reset/mb_debug_sys_rst] \
  [get_bd_pins audio_reset/aux_reset_in] \
  [get_bd_pins audio_reset/mb_debug_sys_rst]
  connect_bd_net -net joint_gpio_status_1  [get_bd_ports joint_gpio_status] \
  [get_bd_pins m6_gpio/gpio2_io_i]
  connect_bd_net -net joint_irq_1  [get_bd_ports joint_irq] \
  [get_bd_pins accel_irq/In2]
  connect_bd_net -net locked_dout  [get_bd_pins locked/dout] \
  [get_bd_pins accel_reset/dcm_locked] \
  [get_bd_pins audio_reset/dcm_locked]
  connect_bd_net -net m6_gpio_gpio_io_o  [get_bd_pins m6_gpio/gpio_io_o] \
  [get_bd_ports joint_gpio_reset]
  connect_bd_net -net ps7_FCLK_CLK0  [get_bd_pins ps7/FCLK_CLK0] \
  [get_bd_pins ps7/M_AXI_GP0_ACLK] \
  [get_bd_pins ps7/S_AXI_HP0_ACLK] \
  [get_bd_pins accel_reset/slowest_sync_clk] \
  [get_bd_pins control_axi/ACLK] \
  [get_bd_pins control_axi/S00_ACLK] \
  [get_bd_pins control_axi/M00_ACLK] \
  [get_bd_pins data_axi/ACLK] \
  [get_bd_pins data_axi/S00_ACLK] \
  [get_bd_pins data_axi/S01_ACLK] \
  [get_bd_pins data_axi/M00_ACLK] \
  [get_bd_pins accel_dma/s_axi_lite_aclk] \
  [get_bd_pins accel_dma/m_axi_mm2s_aclk] \
  [get_bd_pins accel_dma/m_axi_s2mm_aclk] \
  [get_bd_pins control_axi/M01_ACLK] \
  [get_bd_pins control_axi/M02_ACLK] \
  [get_bd_pins m6_gpio/s_axi_aclk] \
  [get_bd_ports joint_clk] \
  [get_bd_pins ps7/S_AXI_HP1_ACLK] \
  [get_bd_pins control_axi/M03_ACLK] \
  [get_bd_pins control_axi/M04_ACLK] \
  [get_bd_pins audio_reset/slowest_sync_clk] \
  [get_bd_pins audio_data_axi/ACLK] \
  [get_bd_pins audio_data_axi/S00_ACLK] \
  [get_bd_pins audio_data_axi/S01_ACLK] \
  [get_bd_pins audio_data_axi/M00_ACLK] \
  [get_bd_pins audio_dma/s_axi_lite_aclk] \
  [get_bd_pins audio_dma/m_axi_sg_aclk] \
  [get_bd_pins audio_dma/m_axi_s2mm_aclk] \
  [get_bd_pins audio_gpio/s_axi_aclk] \
  [get_bd_ports audio_clk] \
  [get_bd_pins control_axi/M05_ACLK] \
  [get_bd_pins control_axi/M06_ACLK] \
  [get_bd_pins tx_gpio/s_axi_aclk] \
  [get_bd_pins tx_dma/s_axi_lite_aclk] \
  [get_bd_pins tx_dma/m_axi_sg_aclk] \
  [get_bd_pins tx_dma/m_axi_mm2s_aclk] \
  [get_bd_pins audio_data_axi/S02_ACLK] \
  [get_bd_pins audio_data_axi/S03_ACLK]
  connect_bd_net -net ps7_FCLK_RESET0_N  [get_bd_pins ps7/FCLK_RESET0_N] \
  [get_bd_pins accel_reset/ext_reset_in] \
  [get_bd_pins audio_reset/ext_reset_in]
  connect_bd_net -net tx_dma_mm2s_introut  [get_bd_pins tx_dma/mm2s_introut] \
  [get_bd_pins accel_irq/In4]
  connect_bd_net -net tx_gpio_gpio_io_o  [get_bd_pins tx_gpio/gpio_io_o] \
  [get_bd_ports tx_gpio_control]
  connect_bd_net -net tx_gpio_status_1  [get_bd_ports tx_gpio_status] \
  [get_bd_pins tx_gpio/gpio2_io_i]

  # Create address segments
  assign_bd_address -offset 0x43C00000 -range 0x00010000 -target_address_space [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs M6_AXI/Reg] -force
  assign_bd_address -offset 0x40400000 -range 0x00010000 -target_address_space [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs accel_dma/S_AXI_LITE/Reg] -force
  assign_bd_address -offset 0x40410000 -range 0x00010000 -target_address_space [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs audio_dma/S_AXI_LITE/Reg] -force
  assign_bd_address -offset 0x43C20000 -range 0x00010000 -target_address_space [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs audio_gpio/S_AXI/Reg] -force
  assign_bd_address -offset 0x43C10000 -range 0x00010000 -target_address_space [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs m6_gpio/S_AXI/Reg] -force
  assign_bd_address -offset 0x40420000 -range 0x00010000 -target_address_space [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs tx_dma/S_AXI_LITE/Reg] -force
  assign_bd_address -offset 0x43C30000 -range 0x00010000 -target_address_space [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs tx_gpio/S_AXI/Reg] -force
  assign_bd_address -offset 0x00000000 -range 0x40000000 -target_address_space [get_bd_addr_spaces accel_dma/Data_MM2S] [get_bd_addr_segs ps7/S_AXI_HP0/HP0_DDR_LOWOCM] -force
  assign_bd_address -offset 0x00000000 -range 0x40000000 -target_address_space [get_bd_addr_spaces accel_dma/Data_S2MM] [get_bd_addr_segs ps7/S_AXI_HP0/HP0_DDR_LOWOCM] -force
  assign_bd_address -offset 0x00000000 -range 0x40000000 -target_address_space [get_bd_addr_spaces audio_dma/Data_S2MM] [get_bd_addr_segs ps7/S_AXI_HP1/HP1_DDR_LOWOCM] -force
  assign_bd_address -offset 0x00000000 -range 0x40000000 -target_address_space [get_bd_addr_spaces audio_dma/Data_SG] [get_bd_addr_segs ps7/S_AXI_HP1/HP1_DDR_LOWOCM] -force
  assign_bd_address -offset 0x00000000 -range 0x40000000 -target_address_space [get_bd_addr_spaces tx_dma/Data_MM2S] [get_bd_addr_segs ps7/S_AXI_HP1/HP1_DDR_LOWOCM] -force
  assign_bd_address -offset 0x00000000 -range 0x40000000 -target_address_space [get_bd_addr_spaces tx_dma/Data_SG] [get_bd_addr_segs ps7/S_AXI_HP1/HP1_DDR_LOWOCM] -force


  # Restore current instance
  current_bd_instance $oldCurInst

  validate_bd_design
  save_bd_design
}
# End of create_root_design()


##################################################################
# MAIN FLOW
##################################################################

create_root_design ""


