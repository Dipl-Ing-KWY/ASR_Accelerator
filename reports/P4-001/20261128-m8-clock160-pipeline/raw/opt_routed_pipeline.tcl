if {$argc != 2} { error {expected routed checkpoint and output directory} }
lassign $argv checkpoint out
file mkdir $out
open_checkpoint [file normalize $checkpoint]
phys_opt_design -directive AggressiveExplore
report_route_status -file [file join $out route_status.rpt]
report_timing_summary -report_unconstrained -file [file join $out timing.rpt]
report_timing -delay_type max -max_paths 10 -file [file join $out setup_paths.rpt]
write_checkpoint -force [file join $out m8_phys_opt.dcp]
