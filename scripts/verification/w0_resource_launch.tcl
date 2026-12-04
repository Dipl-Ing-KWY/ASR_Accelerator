# A single staged, non-submitting SMP boot from the configured cold W0 session.
set w0_smp_launch_fixture 1
source [file join [file dirname [info script]] w0_smp_staged_launch.tcl]
unset w0_smp_launch_fixture
set w0_batch_fixture 1
source [file join [file dirname [info script]] w0_board_readonly.tcl]
unset w0_batch_fixture

namespace eval w0resource {
    variable consent --confirm-current-exclusive-ddr-jtag-no-sd
    variable payloads {
        zImage 0x0a100000 5070032 8c32ac1a8d4fea42bcff0e81152853803222ee8bb3a04e9918d480b1eb3bec59
        resource-observe.dtb 0x0b000000 14826 fac3f7bd6121544cd334eca4337f6e2e35f7c5b9099ae1cc44537d4723c6b575
        initrd.cpio.gz 0x0b010000 6501 1913d692faa4331bd7787f9f00ecbda0e685c034897776acddfb2f208d43afda
    }
}

proc w0resource::inputs {} {
    variable payloads
    set ready {}
    foreach {name addr count digest} $payloads {
        set source [file join $::env(W0_SMP_RUN_DIR) inputs $name]
        if {![file isfile $source] || [file size $source] != $count} {error "invalid staged size for $name"}
        hash_file $source $digest
        lappend ready $name $addr $count $digest $source
    }
    return $ready
}

proc w0resource::cold_gate {} {
    set w0cold::deadline [expr {min([clock milliseconds] + 25000, $::env(W0_SMP_DEADLINE_MS))}]
    w0batch::run $w0batch::groups
    if {$w0batch::uncertain} {error {cold read transaction unresolved}}
    check_run_deadline
    if {$w0batch::mapped} {memmap -addr 0x43c40000 -clear}
    foreach group $w0batch::groups {
        if {[dict get $w0batch::outcome $group] ne "PASS"} {error "cold gate refused: $group"}
    }
    w0cold::cpu
    halted 0xe3c8
}

proc w0resource::tail {} {
    # Exact resource-session N/Z/C/V flags after the observed PL post-config path.
    before_tail 0x8000005f
    check_run_deadline
    rwr cpsr 0x400001df
    foreach next {0xe3cc 0xe3d0 0xe3d4 0xe3d8 0xe3dc 0xe3e0 0xe3e4} {
        expect_reg cpsr 0x400001df
        check_run_deadline
        stpi -timeout 3000
        check_run_deadline
        halted $next
    }
    after_tail
    puts {OBSERVED_CPU0_ONLY_TAIL_DONE pc=0000e3e4 cpu1_reset_clock_unchanged}
}

proc w0resource::await_release {} {
    set release [file join $::env(W0_SMP_RUN_DIR) allow-entry]
    puts {RESOURCE_PA_VERIFIED_AWAIT_HOST}
    flush stdout
    set wait_until [expr {[clock milliseconds] + 15000}]
    while {![file isfile $release]} {
        check_run_deadline
        if {[clock milliseconds] >= $wait_until} {error {host PA/receiver review did not release CPU0 entry}}
        after 100
    }
    check_run_deadline
    # The worker may grant only after its independent PA hashes and receiver check.
    set fd [open $release r]
    try {set token [string trim [read $fd]]} finally {close $fd}
    if {$token ne [file tail $::env(W0_SMP_RUN_DIR)]} {error {entry token does not match this run}}
}

proc w0resource::guard {command args} {
    check_run_deadline
    {*}$command {*}$args
}

proc w0resource::guard_commands {} {
    # Apply the detached abort boundary to the older read-only helpers as well
    # as to each write and step. After an error the client issues no cleanup RPC.
    foreach name {connect disconnect jtag targets configparams fpga state rrd mrd memmap bplist rwr stpi mwr con} {
        set native ::w0resource::native_$name
        rename ::$name $native
        interp alias {} ::$name {} ::w0resource::guard $native
    }
}

proc w0resource::main {argv} {
    variable consent
    if {$argv ne [list $consent]} {error {missing exact continuous cold custody confirmation}}
    check_run_deadline
    set ready [inputs]
    puts "XSDB_CLIENT_PID [pid]"
    flush stdout
    guard_commands
    connect -url tcp:localhost:3121
    cold_gate
    tail
    check_run_deadline
    transfer $ready 1
    after_tail
    await_release
    after_tail
    foreach {addr expected} {0xf8000240 0 0xf8000900 0xf 0xf8007000 0x4e00e07f 0xf800700c 0xf802000f} {
        check_run_deadline
        expect_read pa $addr $expected
    }
    launch
    flush stdout
    disconnect
    puts {RESOURCE_XSDB_END}
}

if {![info exists w0_resource_launch_fixture]} {
    set rc [catch {w0resource::main $argv} message]
    if {$rc} {puts stderr "BLOCKED: $message; preserve session and logs, no retry"}
    exit $rc
}
