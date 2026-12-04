# Volatile FSBL-only witness for a separately authorized JTAG-mode session.
# No PL configuration, Linux, media, U-Boot, FIT, or DDR payload commands.
proc w0_read32 {address} {
    set raw [mrd $address 1]
    if {![regexp {:[[:space:]]+([0-9A-Fa-f]{8})[[:space:]]*$} $raw -> hex]} {
        error "unrecognized register response at $address"
    }
    return [scan $hex %x]
}

set connected 0
set touched_cpu 0
set rc [catch {
    if {$argc != 1} {error {usage: w0_fsbl_clock_only.tcl <pinned-fsbl.elf>}}
    set elf [file normalize [lindex $argv 0]]
    set expected a507af4e2ee974594cac4dfa940ce522c18c2180867d4eadfe02cfc3dced1e1f
    set actual [string trim [exec python -c {import hashlib,sys; print(hashlib.file_digest(open(sys.argv[1], 'rb'), 'sha256').hexdigest())} $elf]]
    if {$actual ne $expected} {error {FSBL hash mismatch}}
    connect
    set connected 1
    after 500
    set chain [jtag targets]
    if {![string match {*210512180081*} $chain] || ![string match {*23727093*} $chain]} {
        error {expected board JTAG chain missing}
    }
    targets -set -filter {name =~ "*Cortex-A9*#0"}
    if {[w0_read32 0xf800025c] != 0} {error {expected latched JTAG boot mode}}
    set touched_cpu 1
    stop
    dow $elf
    bpadd -addr 0xe3c8 -type hw -temp
    con -block -timeout 8
    if {![regexp -nocase {^\s*pc\s*:\s*(?:0x)?0*e3c8\s*$} [rrd pc]]} {
        error {unexpected FSBL handoff PC}
    }
    set mode [w0_read32 0xf800025c]
    set ctrl [w0_read32 0xf8000170]
    set pll [w0_read32 0xf8000108]
    set lock [w0_read32 0xf800010c]
    set gate [w0_read32 0xf8000178]
    set bypass [expr {($pll & 0x10) != 0 || (($pll & 0x8) != 0 && ($mode & 0x10) != 0)}]
    puts [format {FSBL_CLOCK mode=%08x ctrl=%08x pll=%08x lock=%08x gate=%08x bypass=%d} $mode $ctrl $pll $lock $gate $bypass]
    if {$mode != 0 || ($ctrl & 0x03f03f30) != 0x00300600 ||
        (($pll >> 12) & 0x7f) != 54 || ($pll & 3) != 0 ||
        ($lock & 4) == 0 || ($gate & 1) != 0 || $bypass} {
        error {nominal 100 MHz FSBL clock guard failed}
    }
    puts {PASS_FSBL_CLOCK_ONLY pc=0000e3c8 nominal_hz=99999999}
} message]
if {$rc && $touched_cpu} {catch {stop}}
if {$connected} {disconnect}
if {$rc} {puts stderr "BLOCKED: $message"}
exit $rc
