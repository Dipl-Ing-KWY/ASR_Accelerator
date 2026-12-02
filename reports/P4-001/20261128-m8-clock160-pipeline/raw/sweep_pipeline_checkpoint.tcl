if {$argc < 3} { error {expected synthesized checkpoint, report directory, and one or more frequencies} }
lassign $argv checkpoint out
file mkdir $out
open_checkpoint [file normalize $checkpoint]
set port [get_ports clk_compute]
set ledger [open [file join $out sweep.tsv] w]
puts $ledger "frequency_mhz\tperiod_ns\tsetup_slack_ns\thold_slack_ns"
foreach mhz [lrange $argv 2 end] {
    if {![string is double -strict $mhz] || $mhz <= 0} { error {invalid frequency} }
    set period [format %.6f [expr {1000.0 / $mhz}]]
    create_clock -name compute -period $period $port
    set clk [get_clocks compute]
    set setup [get_timing_paths -from $clk -to $clk -delay_type max -max_paths 1]
    set hold [get_timing_paths -from $clk -to $clk -delay_type min -max_paths 1]
    if {[llength $setup] != 1 || [llength $hold] != 1} { error {missing internal timed path} }
    puts $ledger "$mhz\t$period\t[get_property SLACK $setup]\t[get_property SLACK $hold]"
    flush $ledger
    report_timing -from $clk -to $clk -delay_type max -max_paths 3 -file [file join $out setup_${mhz}.rpt]
}
close $ledger
puts {PASS: synthesized internal frequency sweep complete}
