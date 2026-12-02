# Bound only the paths to the first TX synchronizer stage. The FIFO has its own XPM constraints.
set tx_status_meta [get_cells -hier -filter {NAME =~ "tx/flags_meta_reg*" || NAME =~ "tx/gray_meta_reg*"}]
set tx_control_meta [get_cells -hier -filter {NAME =~ "tx/run_sync_reg?0?" || NAME =~ "tx/stop_sync_reg?0?"}]
set tx_gray_source [get_cells -hier -filter {NAME =~ "tx/gray_bclk_reg*"}]
set tx_gray_meta [get_cells -hier -filter {NAME =~ "tx/gray_meta_reg*"}]
set tx_reset_sync [get_cells -hier -filter {NAME =~ "tx/bclk_reset_reg*"}]
if {[llength $tx_status_meta] != 27 || [llength $tx_control_meta] != 2 ||
    [llength $tx_gray_source] != 24 || [llength $tx_gray_meta] != 24 || [llength $tx_reset_sync] != 2} {
    error {Navigator playback synchronizer mapping changed}
}
set_max_delay -datapath_only 10.000 -from [get_clocks adc_bclk] \
    -to [get_pins -of_objects $tx_status_meta -filter {REF_PIN_NAME == D}]
set_max_delay -datapath_only 10.000 -from [get_clocks clk_fpga_0] \
    -to [get_pins -of_objects $tx_control_meta -filter {REF_PIN_NAME == D}]
set_bus_skew 10.000 -from $tx_gray_source -to $tx_gray_meta
set_false_path -to [get_pins -of_objects $tx_reset_sync -filter {REF_PIN_NAME == PRE || REF_PIN_NAME == CLR}]
