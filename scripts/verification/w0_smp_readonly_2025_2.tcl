# Read-only CPU-target preflight or separately selected APU MEM-AP PS clock read.
proc read_word {address args} {
    set raw [mrd {*}$args $address 1]
    if {![regexp {^\s*(?:0x)?([0-9a-fA-F]+):\s+([0-9a-fA-F]{8})\s*$} $raw -> where hex] ||
        [scan $where %llx] != $address} {error "unrecognized memory response at $address"}
    return [scan $hex %llx]
}

proc expect_word {address expected args} {
    set actual [read_word $address {*}$args]
    if {$actual != $expected} {error [format {address %08x expected %08x got %08x} $address $expected $actual]}
}

proc reg_word {raw name} {
    set pattern [format {\m%s\s*:\s*(?:0x)?([0-9a-f]{1,8})\M} $name]
    if {![regexp -nocase $pattern $raw -> value]} {error "cannot read CPU0 register $name"}
    return [scan $value %llx]
}

proc fsbl_halt {} {
    if {![regexp {^Stopped(?:: \(.*\))?$} [state]] ||
        [reg_word [rrd -no-bits pc] pc] != 0xe3c8} {
        error {expected CPU0 stopped at the pinned FSBL boundary}
    }
}

proc clock_words {args} {
    return [list [read_word 0xf8000170 {*}$args] [read_word 0xf8000108 {*}$args] \
                [read_word 0xf800010c {*}$args] [read_word 0xf8000178 {*}$args]]
}

proc require_nominal {words} {
    lassign $words ctrl pll lock gate
    if {($ctrl & 0x03f03f30) != 0x00300600 || (($pll >> 12) & 0x7f) != 54 ||
        ($pll & 0x13) != 0 || ($lock & 4) == 0 || ($gate & 1) != 0} {
        error {FCLK0 register predicate failed}
    }
}

proc smp_snapshot {} {
    targets -set -filter {name =~ "*Cortex-A9*#0"}
    fsbl_halt
    if {[reg_word [rrd -no-bits cpsr] cpsr] != 0x4000005f || [reg_word [rrd -no-bits sp] sp] != 0xffff5ff0} {
        error {CPU0 CPSR or SP differs from the witnessed FSBL state}
    }
    set cp15 [rrd -no-bits cp15 1]
    if {[reg_word $cp15 sctlr] != 0x08c51879 || [reg_word $cp15 actlr] != 0x47} {
        error {CPU0 SCTLR or ACTLR differs from the witnessed FSBL state}
    }
    set cp15 [rrd -no-bits cp15 2]
    set ttbr0 [reg_word $cp15 ttbr0]
    set ttbcr [reg_word $cp15 ttbcr]
    set dacr [reg_word [rrd -no-bits cp15 3] dacr]
    if {($ttbr0 & 0xffffc000) != 0x14000 || $ttbcr != 0 ||
        (($dacr >> 30) & 3) ni {1 3} || (($dacr >> 0) & 3) ni {1 3}} {
        error {unexpected CPU0 short-descriptor translation}
    }
    foreach {address word} {0x00014000 0x00015de6 0x00017e3c 0xf8f00c06
                             0xf800025c 0 0xf8000244 0 0xf8000910 0x18 0xf8006054 1
                             0xf8005000 0x1c0 0xf800000c 1} {
        expect_word $address $word -address-space PA
    }
    expect_word 0xf8f02100 0
    foreach {address opcode} {0xe3c8 0xee070f15 0xe3cc 0xee070fd5 0xe3d0 0xf57ff04f 0xe3d4 0xf57ff06f
                             0xe3d8 0xe3a04000 0xe3dc 0xee014f10 0xe3e0 0xf57ff06f 0xe3e4 0xe320f002} {
        expect_word $address $opcode
    }
    set clock [clock_words -address-space PA]
    lassign $clock ctrl pll lock gate
    if {$ctrl != 0x00300600 || $pll != 0x00036008 || $lock != 0x3f || $gate != 0} {
        error {FSBL clock fingerprint differs}
    }
    require_nominal $clock

    # Only use the halted Cortex-A9 default memory context for these SCU reads.
    # Never substitute a MEM-AP read if the selected core cannot read its private registers.
    set control [read_word 0xf8f00000]
    set config [read_word 0xf8f00004]
    set first [read_word 0xf8f00040]
    set last [read_word 0xf8f00044]
    puts [format {SMP_RESET_MAP_RAW target=cortex-a9-0 space=default scu=%08x config=%08x start=%08x end=%08x} \
              $control $config $first $last]
    if {($control & 2) == 0 || ($config & 3) != 1 || $first != 0x00100000 || $last != 0xffe00000} {
        error {SCU does not show the documented two-core OCM reset mapping}
    }
    fsbl_halt
    expect_word 0xf8000244 0 -address-space PA
    puts [format {FSBL_STATE mode=00000000 pc=0000e3c8 opcode=ee070f15 ctrl=%08x pll=%08x lock=%08x gate=%08x} {*}$clock]
    puts {OBSERVED_SMP_PREFLIGHT_ONLY launch_unqualified}
}

proc linux_clock_snapshot {} {
    targets -set -filter {name == "APU"}
    expect_word 0xf800025c 0 -address-space AP0
    set first [clock_words -address-space AP0]
    set last [clock_words -address-space AP0]
    if {$first ne $last} {error {FCLK0 changed during the nonhalting snapshot}}
    require_nominal $last
    puts [format {OBSERVED_FCLK0_PS_REGISTER_ONLY target=APU space=AP0 ctrl=%08x pll=%08x lock=%08x gate=%08x nominal_hz=99999999} {*}$last]
}

set connected 0
set rc [catch {
    if {$argv ni {{--preflight --sd-absent} {--linux-clock --sd-absent}}} {
        error {expected --preflight or --linux-clock with --sd-absent}
    }
    connect
    set connected 1
    set chain [jtag targets]
    if {![string match {*210512180081*} $chain] || ![string match {*23727093*} $chain]} {
        error {expected board JTAG chain missing}
    }
    if {[lindex $argv 0] eq {--preflight}} {smp_snapshot} else {linux_clock_snapshot}
} reason]
if {$connected} {disconnect}
if {$rc} {puts stderr "BLOCKED: $reason; leave target state unchanged"}
exit $rc
