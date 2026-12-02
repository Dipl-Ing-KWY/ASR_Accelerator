# Navigator V3.9 ES8388 DSDIN. The codec samples on rising BCLK.
set_property -dict {PACKAGE_PIN G17 IOSTANDARD LVCMOS33 DRIVE 4 SLEW SLOW} [get_ports aud_dacdat]
set_output_delay -clock adc_bclk -max 40 [get_ports aud_dacdat]
set_output_delay -clock adc_bclk -min -5 [get_ports aud_dacdat]
