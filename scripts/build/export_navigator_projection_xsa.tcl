# Export the fixed hardware handoff. The replay manifest binds the separate bitstream.
if {$argc != 2} {
    error {usage: export_navigator_projection_xsa.tcl <project.xpr> <output.xsa>}
}
lassign $argv project output
set output [file normalize $output]
open_project [file normalize $project]
set top [get_property TOP [current_fileset]]
if {$top ne {navigator_m6_joint_top}} {
    error {unexpected Navigator project top}
}
write_hw_platform -fixed -force -file $output
puts {PASS: NAVIGATOR_PROJECTION_XSA_EXPORTED}
