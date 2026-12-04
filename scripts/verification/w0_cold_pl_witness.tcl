# Komma only. Volatile cold JTAG sequence with a separate read-only W0 witness.
namespace eval w0cold {
    variable root [file normalize [file join [file dirname [info script]] .. ..]]
    variable fsbl a507af4e2ee974594cac4dfa940ce522c18c2180867d4eadfe02cfc3dced1e1f
    variable bit 7445626b2862c291bc3069688743cd9f1011f3e0c569e70b2c7aa1f8389b09e4
    variable consent --confirm-exclusive-cold-jtag-sd-absent
    variable deadline
}

proc w0cold::limit {} {
    variable deadline
    if {[clock milliseconds] >= $deadline} {error {host deadline expired; no further target command}}
}

proc w0cold::pinned {relative expected} {
    variable root
    set path [file join $root $relative]
    set actual [string trim [exec D:/Python/python.exe -I -B -c \
        {import hashlib,sys; print(hashlib.file_digest(open(sys.argv[1], 'rb'), 'sha256').hexdigest())} $path]]
    if {$actual ne $expected} {error "pinned artifact hash mismatch: $relative"}
    return $path
}

proc w0cold::word {address args} {
    limit
    set raw [mrd {*}$args $address 1]
    if {![regexp {^\s*(?:0x)?([0-9a-fA-F]+):\s+([0-9a-fA-F]{8})\s*$} $raw -> where value] ||
        [scan $where %llx] != $address} {error "invalid memory response at $address"}
    return [scan $value %llx]
}

proc w0cold::expect {address value args} {
    set actual [word $address {*}$args]
    if {$actual != $value} {error [format {address %08x expected %08x got %08x} $address $value $actual]}
}

proc w0cold::field {raw name} {
    set pattern [format {\m%s\s*:\s*(?:0x)?([0-9a-f]{1,8})\M} $name]
    if {![regexp -nocase $pattern $raw -> value]} {error "CPU0 cannot report $name"}
    return [scan $value %llx]
}

proc w0cold::reg {name} {return [field [rrd -no-bits $name] $name]}

proc w0cold::cpu {} {targets -set -filter {name =~ "*Cortex-A9*#0"}}
proc w0cold::fabric {} {targets -set -filter {name =~ "*xc7z020*"}}

proc w0cold::halted {pc} {
    limit
    if {![regexp {^Stopped(?:: \(.*\))?$} [state]] || [reg pc] != $pc} {
        error [format {CPU0 did not stop at %08x} $pc]
    }
}

proc w0cold::empty_breakpoints {} {
    if {[string trim [bplist]] ne {No breakpoints currently set from this session}} {
        error {debugger has a residual breakpoint; leave it to its owning session}
    }
}

proc w0cold::until {pc} {
    empty_breakpoints
    limit
    bpadd -addr $pc -type hw -temp
    limit
    con -block -timeout 8
    halted $pc
    empty_breakpoints
}

proc w0cold::fabric_state {expected} {
    limit
    fabric
    set actual [string trim [fpga -state]]
    if {$actual ne $expected} {error "unexpected fabric configuration state: $actual"}
}

proc w0cold::ps_state {released} {
    foreach {address value} {0xf800025c 0 0xf8000244 0 0xf8000170 0x00300600
                             0xf8000108 0x00036008 0xf800010c 0x3f 0xf8000178 0 0xf8006054 1} {
        expect $address $value -address-space PA
    }
    set reset [word 0xf8000240 -address-space PA]
    set shifters [word 0xf8000900 -address-space PA]
    set control [word 0xf8007000 -address-space PA]
    set status [word 0xf800700c -address-space PA]
    puts [format {PS_COLD_STAGE reset=%08x shifters=%08x devcfg_ctrl=%08x int_sts=%08x fclk0_nominal_hz=99999999} \
              $reset $shifters $control $status]
    if {($control & 0xc0000000) != 0x40000000} {error {PL programming reset or secure lockdown is asserted}}
    if {$released} {
        if {($reset & 15) != 0 || ($shifters & 15) != 15 || !($status & 4)} {
            error {PS did not report enabled shifters, released resets and PCFG_DONE}
        }
    } elseif {($reset & 15) != 15 || ($shifters & 15) ni {0 10}} {
        error {cold PS isolation or reset differs}
    }
}

proc w0cold::mapping {} {
    set t [rrd -no-bits cp15 2]
    set dacr [field [rrd -no-bits cp15 3] dacr]
    if {[field [rrd -no-bits cp15 1] sctlr] != 0x08c51879 ||
        ([field $t ttbr0] & 0xffffc000) != 0x14000 || [field $t ttbcr] != 0 ||
        ($dacr & 3) ni {1 3} || (($dacr >> 30) & 3) ni {1 3}} {
        error {CPU0 translation differs from pinned FSBL}
    }
    expect 0x00014000 0x00015de6 -address-space PA
    expect 0x00017e00 0xf8000c06 -address-space PA
}

proc w0cold::checkpoint {} {
    halted 0xe34c
    if {[reg r3] != 0xf8007000} {error {CPU0 PCFG_DONE load base differs}}
    mapping
    foreach {address value} {0xe34c 0xe593300c 0xe350 0xe3130004 0xe354 0x1a000015 0xe3b0 0xebffd208} {
        expect $address $value
    }
    ps_state 0
    empty_breakpoints
}

proc w0cold::prepare {elf} {
    fabric_state {FPGA is not configured}
    targets -set -filter {name == "APU"}
    expect 0xf800025c 0 -address-space AP0
    puts {OBSERVED_COLD_UNCONFIGURED_JTAG}
    cpu
    limit
    if {![regexp {^Stopped(?:: \(.*\))?$} [state]]} {stop}
    if {![regexp {^Stopped(?:: \(.*\))?$} [state]]} {error {initial CPU0 stop unconfirmed}}
    puts {OBSERVED_COLD_CPU0_STOPPED}
    empty_breakpoints
    limit
    dow $elf
    puts {OBSERVED_COLD_FSBL_DOWNLOADED}
    until 0xe34c
    checkpoint
    puts {OBSERVED_COLD_PC_BEFORE_PCFG_DONE pc=0000e34c}
}

proc w0cold::program {path} {
    variable bit
    cpu
    checkpoint
    set before [list [reg cpsr] [reg sp]]
    fabric_state {FPGA is not configured}
    limit
    fpga -file $path
    fabric_state {FPGA is configured}
    puts {OBSERVED_XICOM_EOS_ONLY}
    cpu
    checkpoint
    if {[list [reg cpsr] [reg sp]] ne $before ||
        !([word 0xf800700c -address-space PA] & 4)} {
        error {CPU0 context changed or PS PCFG_DONE is clear after FPGA startup}
    }
    foreach next {0xe350 0xe354 0xe3b0} {
        limit
        stpi -timeout 3000
        halted $next
        if {$next == 0xe350} {
            set sampled [reg r3]
            puts [format {FSBL_PCFG_DONE_SAMPLE pc=0000e350 r3=%08x} $sampled]
            if {!($sampled & 4)} {error {FSBL did not load PCFG_DONE}}
        }
        if {$next == 0xe354 && ([reg cpsr] & 0x40000000)} {error {FSBL TST did not select post-config}}
    }
    until 0xe3b4
    if {[reg r0] != 0} {error {ps7_post_config did not return success}}
    ps_state 1
    until 0xe3c8
    mapping
    ps_state 1
    puts "OBSERVED_COLD_PL_RELEASE bit_sha256=$bit pc=0000e3c8"
}

proc w0cold::witness {program_log} {
    variable bit
    set file [open $program_log r]
    try {set receipt [split [read $file] \n]} finally {close $file}
    if {[llength [lsearch -all -exact $receipt "OBSERVED_COLD_PL_RELEASE bit_sha256=$bit pc=0000e3c8"]] != 1} {
        error {missing same-session release marker}
    }
    fabric_state {FPGA is configured}
    cpu
    halted 0xe3c8
    expect 0xe3c8 0xee070f15
    mapping
    ps_state 1
    expect 0x000150f0 0x43c00c02 -address-space PA
    memmap -addr 0x43c40000 -size 0x64 -flags 1 -alignment 4
    try {
        foreach {address value} {0x43c40000 0x4d4a5631 0x43c40004 0xf6060002 0x43c40008 0xf6064001
                                 0x43c4000c 1 0x43c40014 0 0x43c40018 0 0x43c40048 0
                                 0x43c4004c 0 0x43c40060 0x00010000} {
            puts "W0_READ_BEGIN $address"
            flush stdout
            expect $address $value
        }
    } finally {memmap -addr 0x43c40000 -clear}
    halted 0xe3c8
    puts {OBSERVED_COLD_W0_IDENTITY_IDLE no_dma_no_admission}
}

proc w0cold::main {argv} {
    variable consent
    variable deadline
    variable fsbl
    variable bit
    set mode [lindex $argv 0]
    if {[lindex $argv 1] ne $consent || $mode ni {--prepare --program --witness} ||
        [llength $argv] != ($mode eq "--witness" ? 3 : 2)} {error {invalid cold stage or missing owner confirmation}}
    if {$mode eq "--prepare"} {
        set argument [pinned build/w0-ram-board-preflight/identity/clock-only-fsbl.elf $fsbl]
    } elseif {$mode eq "--program"} {
        set argument [pinned build/w0-ram-board-preflight/pl/w0-run26-review.bit $bit]
    } else {
        set argument [lindex $argv 2]
    }
    set deadline [expr {[clock milliseconds] + ($mode eq "--program" ? 90000 : 25000)}]
    connect
    try {
        set chain [jtag targets]
        if {![string match {*210512180081*} $chain] || ![string match {*23727093*} $chain]} {
            error {expected board JTAG chain missing}
        }
        [string range $mode 2 end] $argument
    } finally {disconnect}
}

if {![info exists w0_cold_fixture]} {
    set rc [catch {w0cold::main $argv} message]
    if {$rc} {puts stderr "BLOCKED: $message; preserve target and logs, no automatic retry"}
    exit $rc
}
