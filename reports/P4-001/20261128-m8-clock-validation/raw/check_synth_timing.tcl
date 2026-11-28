# Re-analyze the frozen 160 MHz synthesized netlist. No netlist transformations.
if {$argc != 2} { error {expected checkpoint and report directory} }
lassign $argv checkpoint report_dir
file mkdir $report_dir
open_checkpoint [file normalize $checkpoint]
set clock_port [get_ports clk_compute]
foreach mhz {160 165 170} {
    set period [format %.3f [expr {1000.0 / $mhz}]]
    create_clock -name compute -period $period $clock_port
    report_timing_summary -report_unconstrained -file [file join $report_dir timing_${mhz}mhz.rpt]
}

# An illustrative same-clock budget, independent of board clocking and integration.
create_clock -name compute -period 6.250 $clock_port
set inputs [get_ports -filter {DIRECTION == IN && NAME != clk_compute}]
set outputs [get_ports -filter {DIRECTION == OUT}]
set_input_delay -clock compute -max 1.000 $inputs
set_input_delay -clock compute -min 0.000 $inputs
set_output_delay -clock compute -max 1.000 $outputs
set_output_delay -clock compute -min 0.000 $outputs
puts "Illustrative constraints applied to [llength $inputs] inputs and [llength $outputs] outputs"
report_timing_summary -report_unconstrained -file [file join $report_dir timing_160mhz_io_1ns.rpt]
report_timing -delay_type max -max_paths 3 -from $inputs -file [file join $report_dir io_input_160mhz.rpt]
report_timing -delay_type max -max_paths 3 -to $outputs -file [file join $report_dir io_output_160mhz.rpt]
puts {PASS: frozen M8 netlist timing analysis complete}
