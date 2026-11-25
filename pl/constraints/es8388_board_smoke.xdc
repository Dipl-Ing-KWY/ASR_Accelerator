# Navigator V3.9 baseboard, schematic sheets 2 and 5 and NAVIGATOR_ZYNQ_IO.xdc.
set_property -dict {PACKAGE_PIN U18 IOSTANDARD LVCMOS33} [get_ports sys_clk]
set_property -dict {PACKAGE_PIN E19 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW} [get_ports aud_mclk]
set_property -dict {PACKAGE_PIN M18 IOSTANDARD LVCMOS33} [get_ports aud_bclk]
set_property -dict {PACKAGE_PIN L20 IOSTANDARD LVCMOS33} [get_ports aud_lrc]
set_property -dict {PACKAGE_PIN M17 IOSTANDARD LVCMOS33} [get_ports aud_adcdat]
set_property -dict {PACKAGE_PIN E18 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW} [get_ports aud_scl]
set_property -dict {PACKAGE_PIN F17 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW} [get_ports aud_sda]

create_clock -name sys_clk -period 20.000 [get_ports sys_clk]
# 3.072 MHz nominal BCLK from the external codec. Round the smoke constraint down.
create_clock -name adc_bclk -period 300.000 [get_ports aud_bclk]
# M18 is IO_L8N_T1_AD10N_35, a general-purpose I/O. Use a routed IBUF-to-BUFG
# connection for this slow external clock and check post-route slack.
set_property CLOCK_DEDICATED_ROUTE FALSE [get_nets adc_bclk_pad]
# Exploratory board budget, including setup margin for codec and board skew.
set_input_delay -clock adc_bclk -clock_fall -max 40 [get_ports {aud_lrc aud_adcdat}]
set_input_delay -clock adc_bclk -clock_fall -min -2 [get_ports {aud_lrc aud_adcdat}]
set_clock_groups -asynchronous -group [get_clocks adc_bclk] -group [get_clocks -include_generated_clocks sys_clk]
