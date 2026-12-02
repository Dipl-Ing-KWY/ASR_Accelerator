if {$argc != 3} { error {expected synthesis Tcl, implementation Tcl, and routed report directory} }
lassign $argv synthesis_script route_script report_dir
set argv {xc7z020clg400-2 16 32 64 4096 32 6.250 12 1 1 2 1}
set argc [llength $argv]
source $synthesis_script
set argv [list m8_synth.dcp $report_dir]
set argc 2
source $route_script
