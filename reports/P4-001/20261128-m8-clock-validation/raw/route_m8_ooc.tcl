# Place and route the frozen M8 synthesized checkpoint for an OOC estimate.
if {$argc < 2 || $argc > 3} { error {expected checkpoint, report directory, and optional clock period} }
lassign $argv checkpoint report_dir clock_period
if {[current_design -quiet] ne {} && [file exists defer_route]} {
    puts {M8 implementation deferred after synthesis by work-directory marker}
    return
}
file mkdir $report_dir
if {[current_design -quiet] eq {}} {
    open_checkpoint [file normalize $checkpoint]
}
if {$argc == 3} {
    create_clock -name compute -period $clock_period [get_ports clk_compute]
}
opt_design
place_design
report_timing_summary -report_unconstrained -file [file join $report_dir placed_timing.rpt]
route_design
report_route_status -file [file join $report_dir route_status.rpt]
report_drc -file [file join $report_dir routed_drc.rpt]
report_utilization -file [file join $report_dir routed_utilization.rpt]
report_timing_summary -report_unconstrained -file [file join $report_dir routed_timing.rpt]
report_timing -delay_type max -max_paths 10 -file [file join $report_dir routed_paths.rpt]
write_checkpoint -force m8_routed.dcp
puts {PASS: M8_OOC_IMPLEMENTATION_COMPLETED}
