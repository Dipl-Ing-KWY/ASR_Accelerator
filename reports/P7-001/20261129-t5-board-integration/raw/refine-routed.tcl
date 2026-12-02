if {$argc != 2} { error {expected routed DCP and new output directory} }
set dcp [lindex $argv 0]
set out [lindex $argv 1]
file mkdir $out
open_checkpoint $dcp
report_timing -max_paths 20 -delay_type max -sort_by slack -file [file join $out before_timing.rpt]
phys_opt_design -directive AggressiveExplore
report_timing_summary -report_unconstrained -file [file join $out implemented_timing.rpt]
report_timing -max_paths 20 -delay_type max -sort_by slack -file [file join $out after_timing.rpt]
report_route_status -file [file join $out route_status.rpt]
report_utilization -hierarchical -file [file join $out implemented_utilization.rpt]
report_drc -file [file join $out drc.rpt]
report_clocks -file [file join $out clocks.rpt]
check_timing -verbose -file [file join $out check_timing.rpt]
write_checkpoint -force [file join $out routed.dcp]
set setup [get_timing_paths -max_paths 1 -delay_type max]
set hold [get_timing_paths -max_paths 1 -delay_type min]
if {![llength $setup] || ![llength $hold] || [get_property SLACK $setup] < 0.0 || [get_property SLACK $hold] < 0.0} {
    error {refined design has a timing violation or no constrained path}
}
set_property BITSTREAM.CONFIG.USERID 0xF6051000 [current_design]
write_bitstream [file join $out navigator_projection_system.bit]
puts {PASS: NAVIGATOR_PROJECTION_SYSTEM_IMPLEMENTED}
