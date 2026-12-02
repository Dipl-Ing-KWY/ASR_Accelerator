lassign $argv root constants profile output
set part xc7z020clg400-2
create_project -in_memory -part $part
read_verilog -sv [list $constants $profile]
foreach dir {control dataflow compute} {
    read_verilog -sv [glob [file join $root pl rtl $dir *.sv]]
}
read_verilog -sv [file join $root pl rtl integration navigator_u3_group_trial.sv]
read_xdc u3.xdc
synth_design -top navigator_u3_group_trial -part $part -mode out_of_context
report_utilization -hierarchical -file [file join $output trial-utilization.rpt]
report_timing_summary -file [file join $output trial-timing.rpt]
puts "PASS U3_OOC_SYNTH"
