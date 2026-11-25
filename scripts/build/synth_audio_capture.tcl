# Run from an isolated directory under build/pl. The generics and clocks in
# this out-of-context check are synthetic and carry no board timing claim.
set root [file normalize [file join [file dirname [info script]] ../..]]
set part xc7z020clg400-2
create_project -in_memory -part $part
set_property XPM_LIBRARIES {XPM_CDC XPM_FIFO XPM_MEMORY} [current_project]
read_verilog -sv [lsort [glob -directory [file join $root pl rtl audio] *.sv]]
synth_design -mode out_of_context -top audio_capture_top -part $part -generic {
    SAMPLE_BITS=8 SLOT_EDGES=12 MSB_DELAY=1 CHANNEL_LEVEL=0
    INDEX_BITS=16 PERIOD_SAMPLES=5 FIFO_DEPTH=16 USE_XPM=1
}
create_clock -name SIM_SAMPLE -period 18 [get_ports clk_sample]
create_clock -name SIM_AUDIO -period 10 [get_ports clk_audio]
report_utilization -file audio_utilization.rpt
report_cdc -details -file audio_cdc.rpt
puts {PASS: AUDIO_CAPTURE_XPM_OOC}
