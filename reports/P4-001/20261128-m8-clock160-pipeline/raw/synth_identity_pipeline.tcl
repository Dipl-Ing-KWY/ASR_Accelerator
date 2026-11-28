if {$argc != 3} { error {expected synthesis Tcl, route Tcl, and report directory} }
lassign $argv synth_script route_script report_dir
set argv {xc7z020clg400-2 16 32 64 4096 32 4.761905 12 1 1 2 1 1}
set argc [llength $argv]
source $synth_script

create_clock -name compute -period 6.250 [get_ports clk_compute]
set clk [get_clocks compute]
set path [get_timing_paths -from $clk -to $clk -delay_type max -max_paths 1]
if {[llength $path] != 1 || [get_property SLACK $path] < 0} {
    error {160 MHz internal synthesized timing failed; skip physical comparison}
}
puts "160 MHz synthesized WNS [get_property SLACK $path]"
set argv [list m8_synth.dcp $report_dir]
set argc 2
source $route_script
