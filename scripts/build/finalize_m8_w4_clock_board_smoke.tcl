# The caller has opened the routed synthetic board design.
proc finalize_m8_w4_clock_board_smoke {out compute_mhz} {
    set route_path [file join $out route_status.rpt]
    report_route_status -file $route_path
    set fd [open $route_path r]
    set route_report [read $fd]
    close $fd
    if {![regexp {# of routable nets\.+\s*:\s*([0-9]+)} $route_report -> routable] ||
        ![regexp {# of fully routed nets\.+\s*:\s*([0-9]+)} $route_report -> routed] ||
        ![regexp {# of nets with routing errors\.+\s*:\s*([0-9]+)} $route_report -> route_errors] ||
        $routed != $routable || $route_errors != 0} {
        error {routing incomplete; refusing to write bitstream}
    }
    report_utilization -file [file join $out utilization.rpt]
    report_utilization -hierarchical -file [file join $out utilization_hierarchical.rpt]
    report_timing_summary -report_unconstrained -file [file join $out timing_summary.rpt]
    set drc_path [file join $out drc.rpt]
    report_drc -file $drc_path
    set fd [open $drc_path r]
    set drc_report [read $fd]
    close $fd

    set setup [get_timing_paths -delay_type max -max_paths 1]
    set hold [get_timing_paths -delay_type min -max_paths 1]
    if {[llength $setup] != 1 || [llength $hold] != 1 ||
        [get_property SLACK $setup] < 0 || [get_property SLACK $hold] < 0} {
        error {expected nonnegative post-route setup and hold slack before bitstream}
    }

    # Allow reviewed warnings for this volatile PL-only test. DPIP/DPOP are
    # DSP-stage recommendations. REQP-1840 is expected for the read-only
    # Golden ROM when MMCM lock falls. Acceptance requires stable lock.
    # ZPS7-1 reflects the absence of a PS7 instance.
    set reviewed_rules {CHECK-3 DPIP-1 DPOP-2 REQP-1840 ZPS7-1}
    set reviewed_count 0
    foreach line [split $drc_report \n] {
        if {[regexp {^\|\s*([A-Z][A-Z0-9]*-[0-9]+)\s*\|\s*(Error|Critical Warning|Warning)\s*\|[^|]*\|\s*([0-9]+)\s*\|} $line -> rule severity checks]} {
            if {$severity ne {Warning} || $rule ni $reviewed_rules} {
                error "unreviewed DRC result $rule ($severity); refusing to write bitstream"
            }
            incr reviewed_count $checks
            puts "Review: $rule ($severity)"
        }
    }
    if {![regexp {Checks found:\s*([0-9]+)} $drc_report -> total_checks] || $reviewed_count != $total_checks} {
        error {could not account for every DRC result; refusing to write bitstream}
    }
    set dsp_count [llength [get_cells -hier -quiet -filter {REF_NAME == DSP48E1}]]
    set fd [open [file join $out routed_dsp_count.txt] w]
    puts $fd $dsp_count
    close $fd
    if {$dsp_count != 192} { error "expected 192 DSP48E1, found $dsp_count" }

    write_bitstream -force [file join $out m8_w4_clock_board_smoke.bit]
    write_debug_probes -force [file join $out m8_w4_clock_board_smoke.ltx]
    puts "PASS: M8_W4_CLOCK_BOARD_BUILD mhz=$compute_mhz setup=[get_property SLACK $setup] hold=[get_property SLACK $hold] DSP48E1=$dsp_count"
}
