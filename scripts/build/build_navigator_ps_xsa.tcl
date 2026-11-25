if {$argc != 1} {
    error "usage: vivado -mode batch -source build_navigator_ps_xsa.tcl -tclargs <new-build-dir>"
}
set out [file normalize [lindex $argv 0]]
if {[file exists $out]} { error "build directory already exists: $out" }
file mkdir $out

# Navigator V2 XC7Z020 connection table and Vitis guide, chapter 2.
create_project navigator_ps [file join $out project] -part xc7z020clg400-2
create_bd_design navigator_ps
set ps [create_bd_cell -type ip -vlnv xilinx.com:ip:processing_system7:5.5 ps7]
set_property -dict [list \
    CONFIG.PCW_PRESET_BANK0_VOLTAGE {LVCMOS 3.3V} \
    CONFIG.PCW_PRESET_BANK1_VOLTAGE {LVCMOS 1.8V} \
    CONFIG.PCW_EN_DDR {1} \
    CONFIG.PCW_UIPARAM_DDR_MEMORY_TYPE {DDR 3 (Low Voltage)} \
    CONFIG.PCW_UIPARAM_DDR_PARTNO {MT41K256M16 RE-125} \
    CONFIG.PCW_UIPARAM_DDR_BUS_WIDTH {32 Bit} \
    CONFIG.PCW_DDR_RAM_HIGHADDR {0x3FFFFFFF} \
    CONFIG.PCW_UART0_PERIPHERAL_ENABLE {1} \
    CONFIG.PCW_UART0_UART0_IO {MIO 14 .. 15} \
    CONFIG.PCW_UART0_BAUD_RATE {115200} \
    CONFIG.PCW_SD0_PERIPHERAL_ENABLE {1} \
    CONFIG.PCW_SD0_SD0_IO {MIO 40 .. 45} \
    CONFIG.PCW_SD0_GRP_CD_ENABLE {1} \
    CONFIG.PCW_SD0_GRP_CD_IO {MIO 10} \
    CONFIG.PCW_SD0_GRP_WP_ENABLE {0} \
    CONFIG.PCW_TTC0_PERIPHERAL_ENABLE {1} \
    CONFIG.PCW_EN_CLK0_PORT {0} \
    CONFIG.PCW_EN_RST0_PORT {0} \
    CONFIG.PCW_USE_M_AXI_GP0 {0}] $ps

foreach name {DDR FIXED_IO} {
    set pin [get_bd_intf_pins ps7/$name]
    set port [create_bd_intf_port -mode [get_property MODE $pin] -vlnv [get_property VLNV $pin] $name]
    connect_bd_intf_net $pin $port
}
validate_bd_design
save_bd_design
set bd [get_files navigator_ps.bd]
generate_target all $bd
add_files -norecurse [make_wrapper -files $bd -top]
set_property top navigator_ps_wrapper [current_fileset]
update_compile_order -fileset sources_1

set settings [open [file join $out ps_settings.txt] w]
foreach key [lsort [lsearch -all -inline -glob [list_property $ps] CONFIG.PCW_*]] {
    puts $settings "$key=[get_property $key $ps]"
}
close $settings

write_hw_platform -fixed -file [file join $out navigator_ps.xsa]
puts "PASS: NAVIGATOR_PS_XSA"
