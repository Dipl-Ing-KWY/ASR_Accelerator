# Timing recovery on a fresh copy of the complete sanctioned W0 route.
if {$argc ni {2 3}} {
    error "usage: physopt_navigator_w0_routed.tcl <routed.dcp> <new-output-dir> ?pinned-reference.dcp?"
}
set dcp [file normalize [lindex $argv 0]]
set out [file normalize [lindex $argv 1]]
if {![string match "2025.2*" [version -short]] || ![file isfile $dcp] || [file exists $out]} {
    error "requires Vivado 2025.2, a routed DCP and a fresh output directory"
}
file mkdir $out
open_checkpoint $dcp
set clk [get_clocks clk_fpga_0]
if {[llength $clk] != 1 || abs([get_property PERIOD $clk] - 10.0) > 0.0001} {
    error "the routed design must retain the 10 ns FCLK0 clock"
}
if {$argc == 2} {
    phys_opt_design -directive AggressiveExplore
} else {
    set reference [file normalize [lindex $argv 2]]
    set digest [string trim [exec python -c {import hashlib,sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())} $reference]]
    if {$digest ne "c41c8eae7a37d3c060a2ae284d6ed0d7811dfbfec41b44d6cf442351debb791b"} {
        error "reference is not the previously verified 100 MHz route"
    }
    # Keep the new netlist and constraints, replacing only physical placement
    # and routing. The old checkpoint supplies reuse hints.
    route_design -unroute
    place_design -unplace
    read_checkpoint -incremental $reference
    place_design
    route_design
    report_incremental_reuse -file [file join $out incremental_reuse.rpt]
}
write_checkpoint [file join $out w0_routed.dcp]
report_timing_summary -report_unconstrained -file [file join $out timing.rpt]
report_route_status -file [file join $out route.rpt]
