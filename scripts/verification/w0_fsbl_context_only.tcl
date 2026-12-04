# Root-only read-only snapshot of the separately witnessed, halted FSBL.
proc w0_word {address} {
    set raw [mrd $address 1]
    if {![regexp {^\s*(?:0x)?([0-9A-Fa-f]+):\s+([0-9A-Fa-f]{8})\s*$} $raw -> where value] ||
        [scan $where %llx] != $address} {error "unexpected read response at $address"}
    return [scan $value %llx]
}

proc w0_cpu_word {name args} {
    set raw [rrd -no-bits {*}$args $name]
    set pattern [format {^\s*%s\s*:\s*(?:0x)?([0-9a-f]{1,8})\s*$} $name]
    if {![regexp -nocase $pattern $raw -> hex]} {
        error "unrecognized CPU register $name"
    }
    return [scan $hex %llx]
}

proc w0_halted_fsbl {} {
    if {![regexp {^Stopped(?:: \(.*\))?$} [state]]} {error {CPU0 is not stopped}}
    if {[w0_cpu_word pc] != 0xe3c8} {error {unexpected FSBL PC}}
}

set connected 0
set rc [catch {
    if {$argc != 1 || [lindex $argv 0] ne {--sd-absent}} {error {requires operator confirmation of physically absent SD}}
    connect
    set connected 1
    set chain [jtag targets]
    if {![string match {*210512180081*} $chain] || ![string match {*23727093*} $chain]} {
        error {expected board JTAG chain missing}
    }
    targets -set -filter {name =~ "*Cortex-A9*#0"}
    w0_halted_fsbl
    if {[w0_word 0xf800025c] != 0} {error {expected latched JTAG boot mode}}
    if {[w0_word 0xe3c8] != 0xee070f15} {error {FSBL instruction does not match pinned ELF}}
    set ctrl [w0_word 0xf8000170]
    set pll [w0_word 0xf8000108]
    set lock [w0_word 0xf800010c]
    set gate [w0_word 0xf8000178]
    if {($ctrl & 0x03f03f30) != 0x00300600 || (($pll >> 12) & 0x7f) != 54 ||
        ($pll & 0x13) != 0 || ($lock & 4) == 0 || ($gate & 1) != 0} {
        error {nominal 100 MHz witness changed}
    }
    puts [format {FSBL_STATE mode=00000000 pc=0000e3c8 opcode=ee070f15 ctrl=%08x pll=%08x lock=%08x gate=%08x} $ctrl $pll $lock $gate]
    set ddr [w0_word 0xf8006054]
    puts [format {PS_CONTEXT ddrc_mode=%08x ocm_cfg=%08x a9_cpu_rst=%08x wdt_mode_raw=%08x} \
        $ddr [w0_word 0xf8000910] [w0_word 0xf8000244] [w0_word 0xf8005000]]
    if {($ddr & 7) != 1} {error {DDRC did not report expected normal mode}}
    set cpsr [w0_cpu_word cpsr]
    puts [format {CPU0 cpsr=%08x sp=%08x} $cpsr [w0_cpu_word sp]]
    if {$cpsr & 0x20} {error {CPU0 is not in ARM instruction state}}

    set sctlr_known 0
    foreach group {{} cp15} {
        if {![catch {w0_cpu_word sctlr {*}$group} sctlr]} {
            set sctlr_known 1
            puts [format {CPU0 sctlr=%08x M=%d C=%d I=%d} $sctlr \
                [expr {($sctlr & 1) != 0}] [expr {($sctlr & 4) != 0}] [expr {($sctlr & 0x1000) != 0}]]
            break
        }
    }
    if {!$sctlr_known} {
        puts {CPU0 SCTLR unresolved; debugger register definitions follow}
        foreach group {{} cp15} {
            if {![catch {rrd -defs {*}$group} defs]} {puts $defs}
        }
    }
    if {[catch {targets -set -filter {name =~ "*Cortex-A9*#1"}; state} peer]} {
        puts "CPU1 state unavailable: $peer"
    } else {
        puts "CPU1 state: $peer"
    }
    targets -set -filter {name =~ "*Cortex-A9*#0"}
    w0_halted_fsbl
    if {[w0_word 0xf800025c] != 0} {error {JTAG latch changed during snapshot}}
    if {!$sctlr_known} {error {partial snapshot; SCTLR was not read}}
    puts {OBSERVED_FSBL_CONTEXT_ONLY placement_unqualified}
} message]
if {$connected} {disconnect}
if {$rc} {puts stderr "BLOCKED: $message"}
exit $rc
