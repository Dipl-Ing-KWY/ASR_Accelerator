lassign $argv root constants continuous report
set part xc7z020clg400-2
create_project -in_memory -part $part
read_verilog -sv $constants
foreach directory {dataflow compute} {
    read_verilog -sv [glob [file join $root pl rtl $directory *.sv]]
}
read_xdc u5.xdc
synth_design -top m7_projection_work -part $part -mode out_of_context -generic T5_PANEL_CACHE=1 -generic CONTINUOUS_K=$continuous
report_utilization -file "$report-utilization.rpt"
report_utilization -hierarchical -file "$report-utilization-hier.rpt"
report_timing_summary -file "$report-timing.rpt"
puts "PASS U5_SYNTH $continuous"
