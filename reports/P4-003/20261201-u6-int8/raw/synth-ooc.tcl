lassign $argv constants rtl report
set part xc7z020clg400-2
create_project -in_memory -part $part
read_verilog -sv [list $constants $rtl]
read_xdc u6.xdc
synth_design -top axis_tx_packer -part $part -mode out_of_context
report_utilization -file "$report-utilization.rpt"
report_timing_summary -file "$report-timing.rpt"
puts "PASS U6_SYNTH"
