# Reuse the synthesized project in a short directory or finalize a routed checkpoint.
if {$argc != 3} { error {expected generated impl script or routed DCP, output directory, frequency} }
lassign $argv design_file out compute_mhz
set design_file [file normalize $design_file]
set out [file normalize $out]
set repo [file normalize [file join [file dirname [info script]] ../../../..]]
if {[file extension $design_file] eq {.dcp}} {
    open_checkpoint $design_file
} else {
    source $design_file
}
source [file join $repo scripts build finalize_m8_w4_clock_board_smoke.tcl]
finalize_m8_w4_clock_board_smoke $out $compute_mhz
