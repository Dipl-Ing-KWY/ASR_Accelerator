# Root-only attempt at a read-only CPU1 PC sample. No debug halt or recovery.
proc w0_cpu_reg {name} {
    set pattern [format {^\s*%s\s*:\s*(?:0x)?([0-9a-f]{1,8})\s*$} $name]
    if {![regexp -nocase $pattern [rrd -no-bits $name] -> value]} {error "cannot read $name"}
    return [scan $value %llx]
}

proc w0_ps_expect {address expected} {
    if {![regexp {^\s*(?:0x)?([0-9A-Fa-f]+):\s+([0-9A-Fa-f]{8})\s*$} [mrd $address 1] -> where value] ||
        [scan $where %llx] != $address || [scan $value %llx] != $expected} {
        error "PS/FSBL context changed at $address"
    }
}

proc w0_cpu0_guard {} {
    targets -set -filter {name =~ "*Cortex-A9*#0"}
    if {![regexp {^Stopped(?:: \(.*\))?$} [state]] || [w0_cpu_reg pc] != 0xe3c8 ||
        [w0_cpu_reg cpsr] != 0x4000005f || [w0_cpu_reg sp] != 0xffff5ff0} {
        error {CPU0 FSBL context changed}
    }
    foreach {address word} {0xf800025c 0 0xe3c8 0xee070f15 0xf8000170 0x00300600
                           0xf8000108 0x00036008 0xf800010c 0x3f 0xf8000178 0
                           0xf8006054 1 0xf8000910 0x18 0xf8000244 0 0xf8005000 0x1c0} {
        w0_ps_expect $address $word
    }
    set cp15 [rrd -no-bits cp15 1]
    foreach {name expected} {sctlr 0x08c51879 actlr 0x47} {
        set pattern [format {\m%s:\s*([0-9a-f]{8})\M} $name]
        if {![regexp -nocase $pattern $cp15 -> hex] || [scan $hex %llx] != $expected} {
            error "CPU0 $name changed or could not be read"
        }
    }
}

set connected 0
set rc [catch {
    if {$argc != 1 || [lindex $argv 0] ne {--sd-absent}} {
        error {requires physical SD removal confirmation}
    }
    connect
    set connected 1
    set chain [jtag targets]
    if {![string match {*210512180081*} $chain] || ![string match {*23727093*} $chain]} {
        error {expected board JTAG chain missing}
    }
    w0_cpu0_guard
    targets -set -filter {name =~ "*Cortex-A9*#1"}
    if {[state] ne {Running}} {error {CPU1 is not in the witnessed Running state}}
    set unreadable [catch {w0_cpu_reg pc} pc]
    set peer_state [state]
    puts "CPU1 state after sample attempt: $peer_state"
    if {$peer_state ne {Running}} {error {CPU1 debug state changed during read}}
    w0_cpu0_guard
    if {$unreadable} {error "CPU1 PC unavailable: $pc"}
    puts [format {OBSERVED_CPU1_PC_SAMPLE_ONLY pc=%08x park_unqualified placement_unqualified} $pc]
} message]
if {$connected} {disconnect}
if {$rc} {puts stderr "BLOCKED: $message; no halt or automatic recovery"}
exit $rc
