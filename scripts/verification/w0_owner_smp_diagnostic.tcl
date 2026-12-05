# Source the existing owner entry without running it. Only this profile adds a
# read-only CPU0 vector check before the existing tail turns translation off.
set w0_owner_launch_fixture 1
source [file join [file dirname [info script]] w0_owner_launch.tcl]
unset w0_owner_launch_fixture

proc diagnostic_inventory {} {
    set cores {}
    # Installed XSDB uses this no-filter form to return the inventory without
    # setcurtarget or filter polling. We inspect CPU1 without selecting it.
    foreach entry [targets -target-properties] {
        set name [dict get $entry name]
        if {![regexp {Cortex-A9.*#([01])$} $name -> core]} {continue}
        if {[dict exists $cores $core]} {error {ambiguous Cortex-A9 target inventory}}
        dict set cores $core $entry
    }
    if {![dict exists $cores 0] || ![dict exists $cores 1]} {error {missing Cortex-A9 target inventory}}
    set cpu0 [dict get $cores 0]
    set cpu1 [dict get $cores 1]
    set parent [dict get $cpu0 parent_ctx]
    if {$parent eq {} || $parent ne [dict get $cpu1 parent_ctx] ||
        [dict get $cpu0 is_current] ne "1" || [dict get $cpu0 suspended] ne "1" ||
        [dict get $cpu1 is_current] ne "0" || [dict get $cpu1 suspended] ne "0" ||
        [dict get $cpu1 state_reason] ne "Running"} {
        error {CPU0 selection or CPU1 debugger state ambiguous}
    }
    puts {OWNER_DIAG_CPU1 inventory=Running selected=0 suspended=0 execution_unproven=1}
}

proc diagnostic_vector {} {
    # Caller has just proved CPU0's low identity section, OCM mapping and
    # SCU filter with before_tail. One default-space read, never PA/AP0/force.
    diagnostic_inventory
    halted 0xe3c8
    set values [mrd -value 0x00000000 3]
    check_run_deadline
    if {[llength $values] != 3} {error {invalid low OCM response length}}
    set words {}
    foreach value $values {
        if {![string is entier -strict $value] || $value < 0 || $value > 0xffffffff} {
            error {invalid low OCM response word}
        }
        lappend words [format %08x $value]
    }
    puts "OWNER_DIAG_VECTOR cpu0_va=00000000 words=[join $words ,]"
    if {$words ne {ea000049 ea000025 ea00002b}} {error {low OCM FSBL vector mismatch}}
}

proc owner_diagnostic_main {argv} {
    if {$argv ne {--confirm-fresh-exclusive-owner-smp-diagnostic-no-sd}} {
        error {missing exact diagnostic-only cold-custody confirmation}
    }
    rename before_tail diagnostic_original_before_tail
    proc ::before_tail {args} {
        diagnostic_original_before_tail {*}$args
        diagnostic_vector
    }
    owner_main {--confirm-fresh-exclusive-owner-cold-jtag-no-sd}
}

if {![info exists w0_owner_diagnostic_fixture]} {
    set rc [catch {owner_diagnostic_main $argv} message]
    if {$rc} {puts stderr "BLOCKED: $message; preserve session and logs, no retry"}
    exit $rc
}
