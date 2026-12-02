lassign $argv cache probe output
set part xc7z020clg400-2
create_project -in_memory -part $part
read_verilog -sv [list $cache $probe]
read_xdc u4.xdc
synth_design -top u4_panel_ram_probe -part $part -mode out_of_context
report_utilization -hierarchical -file [file join $output ram-utilization.rpt]
report_timing_summary -file [file join $output ram-timing.rpt]
puts "PASS U4_RAM_SYNTH"
