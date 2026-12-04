# The current cold session only. The wrapper supplies validated group names.
set w0_cold_fixture 1
source [file join [file dirname [info script]] w0_cold_pl_witness.tcl]
unset w0_cold_fixture

namespace eval w0batch {
    variable groups {session boot release clock identity idle irq-source}
    variable outcome {}
    variable mapped 0
    variable uncertain 0
}

proc w0batch::result {group state reason} {
    variable outcome
    dict set outcome $group $state
    puts "W0_BATCH $group $state $reason"
    flush stdout
}

proc w0batch::apu {} {targets -set -filter {name == "APU"}}

proc w0batch::session {} {
    if {[configparams force-mem-accesses] ne "0"} {return {forced access configured}}
    set chain [jtag targets]
    if {![regexp {\m210512180081\M} $chain] || ![regexp -nocase {\m(?:0x)?23727093\M} $chain]} {
        return {board or part differs}
    }
    return {}
}

proc w0batch::boot {} {
    apu
    set latch [w0cold::word 0xf800025c -address-space AP0 -size w]
    puts [format {W0_BOOT latch=%08x} $latch]
    if {$latch != 0} {return {JTAG boot latch differs}}
    return {}
}

proc w0batch::release {} {
    w0cold::fabric_state {FPGA is configured}
    w0cold::cpu
    w0cold::halted 0xe3c8
    w0cold::expect 0xe3c8 0xee070f15
    w0cold::mapping
    w0cold::expect 0x000150f0 0x43c00c02 -address-space PA
    foreach {address key} {0xf8000244 a9 0xf8006054 ddr 0xf8000240 reset 0xf8000900 shifters
                           0xf8007000 devcfg 0xf800700c status} {
        dict set ps $key [w0cold::word $address -address-space PA]
    }
    puts [format {W0_RELEASE a9=%08x ddr=%08x reset=%08x shifters=%08x devcfg=%08x status=%08x} \
        {*}[dict values $ps]]
    dict with ps {
        if {$a9 != 0 || $ddr != 1 || ($reset & 15) != 0 || ($shifters & 15) != 15 ||
            ($devcfg & 0xc0000000) != 0x40000000 || !($status & 4)} {
            return {PS release predicate differs}
        }
    }
    return {}
}

proc w0batch::clock_check {} {
    apu
    foreach {address expected} {0xf8000170 0x00300600 0xf8000108 0x00036008 0xf800010c 0x3f 0xf8000178 0} {
        set value [w0cold::word $address -address-space AP0 -size w]
        puts [format {W0_CLOCK address=%08x value=%08x} $address $value]
        if {$value != $expected} {set mismatch 1}
    }
    if {[info exists mismatch]} {return {pinned cold FCLK0 words differ}}
    puts {W0_CLOCK_NOMINAL_HZ 99999999}
    return {}
}

proc w0batch::words {pairs} {
    variable mapped
    if {!$mapped} {
        apu
        if {[string trim [memmap -list]] ne {No memory regions currently set for the active target during this session}} {
            error {APU debugger map is not empty}
        }
        memmap -addr 0x43c40000 -size 0x64 -flags 1 -alignment 4
        w0cold::limit
        set map [memmap -list]
        if {![regexp -lineanchor {^0x43c40000[ \t]+0x64[ \t]+0x0[ \t]+1[ \t]*$} $map] ||
            ![regexp -lineanchor {^    properties \{Alignment 4\}$} $map]} {
            error {APU local debugger map did not report the expected aperture}
        }
        set mapped 1
    }
    set differences {}
    foreach {address expected} $pairs {
        w0cold::limit
        puts "W0_AP0_CHECK_BEGIN address=$address count=1 size=4 unforced=1"
        flush stdout
        set actual [w0cold::word $address -address-space AP0 -size w]
        w0cold::limit
        puts [format {W0_AP0_CHECK_WORD address=%08x value=%08x} $address $actual]
        if {$actual != $expected} {lappend differences [format %08x $address]}
    }
    if {[llength $differences]} {return "unexpected words at [join $differences ,]"}
    return {}
}

proc w0batch::run {selected} {
    variable groups
    variable outcome
    variable uncertain
    set dependencies {session {} boot session release boot clock boot identity {release clock}
                      idle identity irq-source identity}
    set commands {session session boot boot release release clock clock_check
        identity {words {0x43c40000 0x4d4a5631 0x43c40004 0xf6060002 0x43c40008 0xf6064001 0x43c4000c 1}}
        idle {words {0x43c40014 0 0x43c40018 0 0x43c40048 0 0x43c4004c 0}}
        irq-source {words {0x43c40060 0x00010000}}}
    foreach group $groups {
        if {$group ni $selected} {result $group SKIP unselected; continue}
        if {$uncertain} {result $group SKIP {transport unresolved}; continue}
        foreach prerequisite [dict get $dependencies $group] {
            if {[dict get $outcome $prerequisite] ne "PASS"} {
                result $group SKIP "prerequisite $prerequisite"
                break
            }
        }
        if {[dict exists $outcome $group]} {continue}
        if {[catch {w0cold::limit; {*}[dict get $commands $group]} reason]} {
            set uncertain 1
            result $group FAIL [string map [list \n { } \r { }] $reason]
        } elseif {$reason ne {}} {
            result $group FAIL $reason
        } else {
            result $group PASS checked
        }
    }
}

proc w0batch::main {argv} {
    variable groups
    variable mapped
    variable uncertain
    if {[lindex $argv 0] ne $w0cold::consent || [llength $argv] < 2} {error {missing cold-session confirmation or groups}}
    set selected [lrange $argv 1 end]
    foreach group $selected {if {$group ni $groups} {error {unknown group}}}
    set w0cold::deadline [expr {[clock milliseconds] + 25000}]
    connect -url tcp:localhost:3121
    run $selected
    if {$uncertain} {error {transport unresolved; stop and preserve logs}}
    if {$mapped} {
        w0cold::limit
        memmap -addr 0x43c40000 -clear
        w0cold::cpu
        w0cold::halted 0xe3c8
    }
    w0cold::limit
    disconnect
    puts {W0_BATCH_END}
}

if {![info exists w0_batch_fixture]} {
    set rc [catch {w0batch::main $argv} message]
    if {$rc} {puts stderr "BLOCKED: $message"}
    exit $rc
}
