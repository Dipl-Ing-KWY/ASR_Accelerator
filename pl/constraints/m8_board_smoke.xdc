# Navigator V2 PL oscillator. See NAVIGATOR_ZYNQ_IO.xdc in the board package.
set_property -dict {PACKAGE_PIN U18 IOSTANDARD LVCMOS33} [get_ports sys_clk]
create_clock -name sys_clk -period 20.000 [get_ports sys_clk]
