# Read-only supplement to the shared FSBL snapshot. No target control operations.
proc smp_word {address} {
    set line [mrd $address 1]
    if {![regexp {^\s*(?:0x)?([0-9a-fA-F]+):\s+([0-9a-fA-F]{8})\s*$} $line -> where hex] ||
        [scan $where %llx] != $address} {error "unrecognized read response at $address"}
    return [scan $hex %llx]
}

proc smp_fsbl_halt {} {
    if {![regexp {^Stopped(?:: \(.*\))?$} [state]] ||
        ![regexp -nocase {^\s*pc\s*:\s*(?:0x)?0*e3c8\s*$} [rrd -no-bits pc]]} {
        error {expected CPU0 halted at the pinned FSBL boundary}
    }
}

set connected 0
set rc [catch {
    if {$argv ne {--sd-absent}} {error {requires operator confirmation of physically absent SD}}
    connect
    set connected 1
    set chain [jtag targets]
    if {![string match {*210512180081*} $chain] || ![string match {*23727093*} $chain]} {
        error {expected board JTAG chain missing}
    }
    targets -set -filter {name =~ "*Cortex-A9*#0"}
    smp_fsbl_halt
    foreach {address expected} {0xf800025c 0 0xf8000244 0 0xf8000910 0x18} {
        if {[smp_word $address] != $expected} {error "unexpected latch, A9 or OCM state at $address"}
    }
    if {[smp_word 0x00017e3c] != 0xf8f00c06} {
        error {pinned FSBL SCU section is not identity mapped}
    }
    set control [smp_word 0xf8f00000]
    set config [smp_word 0xf8f00004]
    set first [smp_word 0xf8f00040]
    set last [smp_word 0xf8f00044]
    puts [format {SMP_RESET_MAP_RAW scu=%08x config=%08x start=%08x end=%08x} $control $config $first $last]
    if {($control & 2) == 0 || ($config & 3) != 1 || $first != 0x00100000 || $last != 0xffe00000} {
        error {SCU differs from the reviewed two-core low-OCM routing}
    }
    smp_fsbl_halt
    puts {OBSERVED_SMP_RESET_MAP_ONLY launch_unqualified}
} reason]
if {$connected} {disconnect}
if {$rc} {puts stderr "BLOCKED: $reason; leave hardware state as found"}
exit $rc
