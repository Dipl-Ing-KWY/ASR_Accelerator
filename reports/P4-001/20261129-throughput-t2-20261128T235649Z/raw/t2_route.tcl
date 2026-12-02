lassign $argv root raw checkpoint
set argv [list [file join $root $checkpoint] $raw 6.250]
set argc 3
source [file join $root reports P4-001 20261128-m8-clock-validation raw route_m8_ooc.tcl]
