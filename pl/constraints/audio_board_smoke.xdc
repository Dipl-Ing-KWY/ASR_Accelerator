# Navigator V2 onboard PL oscillator, plus the synthetic I2S source clock.
set_property -dict {PACKAGE_PIN U18 IOSTANDARD LVCMOS33} [get_ports sys_clk]
create_clock -name sys_clk -period 20.000 [get_ports sys_clk]
create_generated_clock -name smoke_i2s_bclk -source [get_ports sys_clk] -divide_by 8 [get_pins test_core/sample_clk_reg/Q]
