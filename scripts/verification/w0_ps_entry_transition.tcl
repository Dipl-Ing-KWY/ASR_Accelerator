# Root-only PS transition from the pinned FSBL halt. Preflight is read-only.
proc ps_read {address} {
    set raw [mrd -arm-ap 0 $address 1]
    if {![regexp {^\s*(?:0x)?([0-9a-fA-F]+):\s+([0-9a-fA-F]{8})\s*$} $raw -> where hex] ||
        [scan $where %llx] != $address} {error "unrecognized AP0 response at $address"}
    return [scan $hex %llx]
}

proc ps_expect {address expected} {
    set actual [ps_read $address]
    if {$actual != $expected} {
        error [format {AP0 %08x expected %08x got %08x} $address $expected $actual]
    }
}

proc reg_value {raw name} {
    set pattern [format {\m%s\s*:\s*(?:0x)?([0-9a-f]{1,8})\M} $name]
    if {![regexp -nocase $pattern $raw -> hex]} {error "cannot read $name"}
    return [scan $hex %llx]
}

proc cpu_reg {name} {
    return [reg_value [rrd -no-bits $name] $name]
}

proc stopped_at {pc} {
    if {![regexp {^Stopped(?:: \(.*\))?$} [state]] || [cpu_reg pc] != $pc} {
        error [format {CPU0 not stopped at %08x} $pc]
    }
}

proc ps_baseline {} {
    foreach {address word} {0xf800025c 0 0xf8000170 0x00300600 0xf8000108 0x00036008
                            0xf800010c 0x3f 0xf8000178 0 0xf8006054 1
                            0xf8000910 0x18 0xf8005000 0x1c0} {
        ps_expect $address $word
    }
}

proc fsbl_entry {} {
    stopped_at 0xe3c8
    if {[cpu_reg cpsr] != 0x4000005f || [cpu_reg sp] != 0xffff5ff0} {
        error {CPU0 CPSR or SP differs from the witnessed FSBL state}
    }
    set cp15 [rrd -no-bits cp15 1]
    if {[reg_value $cp15 sctlr] != 0x08c51879 || [reg_value $cp15 actlr] != 0x47} {
        error {CPU0 SCTLR or ACTLR differs from the witnessed FSBL state}
    }
    foreach {address opcode} {0xe3c8 0xee070f15 0xe3cc 0xee070fd5 0xe3d0 0xf57ff04f
                             0xe3d4 0xf57ff06f 0xe3d8 0xe3a04000 0xe3dc 0xee014f10
                             0xe3e0 0xf57ff06f 0xe3e4 0xe320f002} {
        ps_expect $address $opcode
    }
}

proc tail_translation {} {
    ps_expect 0xf8f02100 0
    set cp15 [rrd -no-bits cp15 2]
    set ttbr0 [reg_value $cp15 ttbr0]
    set ttbcr [reg_value $cp15 ttbcr]
    if {($ttbr0 & 0xffffc000) != 0x14000 || $ttbcr != 0} {
        error {CPU0 does not use the pinned short-descriptor TTBR0 mapping}
    }
    set dacr [reg_value [rrd -no-bits cp15 3] dacr]
    if {(($dacr >> 30) & 3) ni {1 3}} {error {FSBL section domain 15 is inaccessible}}
    ps_expect 0x00014000 0x00015de6
    puts [format {TAIL_TRANSLATION ttbr0=%08x ttbcr=%08x dacr=%08x descriptor=00015de6} $ttbr0 $ttbcr $dacr]
}

proc cpu1_contain {} {
    ps_expect 0xf8000244 0
    ps_expect 0xf800000c 1
    # Restore the observed lock on any attempted unlock, including errors.
    set rc [catch {
        mwr -arm-ap 0 0xf8000008 0xdf0d
        ps_expect 0xf800000c 0
        ps_expect 0xf8000244 0
        mwr -arm-ap 0 0xf8000244 0x02
        ps_expect 0xf8000244 0x02
        mwr -arm-ap 0 0xf8000244 0x22
        ps_expect 0xf8000244 0x22
    } msg opts]
    if {[catch {mwr -arm-ap 0 0xf8000004 0x767b; ps_expect 0xf800000c 1} relock]} {
        error "SLCR re-lock failed: $relock; transition result: $msg"
    }
    if {$rc} {return -options $opts $msg}
    ps_expect 0xf8000244 0x22
    ps_baseline
    stopped_at 0xe3c8
    puts {OBSERVED_CPU1_RESET_CLOCK_STOP_ONLY cpu0_pc=0000e3c8}
}

proc fsbl_tail {} {
    ps_expect 0xf8000244 0x22
    ps_expect 0xf800000c 1
    tail_translation
    stopped_at 0xe3c8
    # Mask asynchronous aborts, IRQ and FIQ without switching register banks.
    rwr cpsr 0x400001df
    foreach next {0xe3cc 0xe3d0 0xe3d4 0xe3d8 0xe3dc 0xe3e0 0xe3e4} {
        if {[cpu_reg cpsr] != 0x400001df} {error {CPU0 interrupt/mode guard failed}}
        stpi -timeout 3000
        stopped_at $next
    }
    set sctlr [reg_value [rrd -no-bits cp15 1] sctlr]
    if {($sctlr & 0x1005) != 0 || [cpu_reg cpsr] != 0x400001df} {
        error {CPU0 tail did not leave M, C and I clear with the pinned CPSR}
    }
    ps_baseline
    ps_expect 0xf8000244 0x22
    ps_expect 0xf800000c 1
    ps_expect 0xf8f02100 0
    puts [format {OBSERVED_FSBL_TAIL_ONLY pc=0000e3e4 cpsr=400001df sctlr=%08x linux_abi_unqualified} $sctlr]
}

set connected 0
set rc [catch {
    set mode [lindex $argv 0]
    if {$argv ni {{--preflight} {--cpu1-stop --confirm-cold-fsbl-only-sd-absent} {--cpu0-tail --confirm-cold-fsbl-only-sd-absent}}} {
        error {expected --preflight or one transition plus --confirm-cold-fsbl-only-sd-absent}
    }
    connect
    set connected 1
    set chain [jtag targets]
    if {![string match {*210512180081*} $chain] || ![string match {*23727093*} $chain]} {
        error {expected board JTAG chain missing}
    }
    targets -set -filter {name =~ "*Cortex-A9*#0"}
    fsbl_entry
    ps_baseline
    ps_expect 0xf800000c 1
    if {$mode eq {--preflight}} {
        set reset [ps_read 0xf8000244]
        if {$reset ni {0 34}} {error {unexpected CPU reset/clock state}}
        if {[catch {tail_translation} msg]} {puts "CPU0 tail guard unavailable: $msg"}
        puts [format {PREFLIGHT_ONLY cpu0_pc=0000e3c8 cpu_reset_clock=%08x} $reset]
    } elseif {$mode eq {--cpu1-stop}} {
        cpu1_contain
    } else {
        fsbl_tail
    }
} message]
if {$connected} {disconnect}
if {$rc} {puts stderr "BLOCKED: $message; preserve state, no automatic retry or reset"}
exit $rc
