# One read-only transport observation after the recorded cold PL release.
set w0_ap0_root [file normalize [file join [file dirname [info script]] .. ..]]
if {![info exists w0_ap0_fixture]} {
    set w0_cold_fixture 1
    source [file join $w0_ap0_root scripts verification w0_cold_pl_witness.tcl]
    unset w0_cold_fixture
}

namespace eval w0ap0 {}

proc w0ap0::observe {} {
    w0cold::limit
    if {[configparams force-mem-accesses] ne "0"} {error {XSDB force mode is enabled or unknown}}
    if {![regexp {\m210512180081\M} [set chain [jtag targets]]] ||
        ![regexp -nocase {\m(?:0x)?23727093\M} $chain]} {error {expected board JTAG chain missing}}
    targets -set -filter {name == "APU"}
    w0cold::expect 0xf800025c 0 -address-space AP0 -size w
    w0cold::fabric_state {FPGA is configured}
    w0cold::cpu
    w0cold::halted 0xe3c8
    w0cold::expect 0xe3c8 0xee070f15
    w0cold::mapping
    w0cold::ps_state 1
    w0cold::expect 0x000150f0 0x43c00c02 -address-space PA

    w0cold::limit
    targets -set -filter {name == "APU"}
    if {[string trim [memmap -list]] ne {No memory regions currently set for the active target during this session}} {
        error {APU debugger map is not empty in this session}
    }
    w0cold::limit
    memmap -addr 0x43c40000 -size 4 -flags 1 -alignment 4
    set rc [catch {
        w0cold::limit
        set map [memmap -list]
        if {![regexp -lineanchor {^0x43c40000[ \t]+0x4[ \t]+0x0[ \t]+1[ \t]*$} $map] ||
            ![regexp -lineanchor {^    properties \{Alignment 4\}$} $map]} {
            error {APU local debugger map did not report the expected word}
        }
        puts {W0_AP0_READ_BEGIN address=43c40000 count=1 size=4 unforced=1}
        flush stdout
        w0cold::expect 0x43c40000 0x4d4a5631 -address-space AP0 -size w
        w0cold::limit
    } result options]
    # Clear local debugger metadata only while within the soft deadline.
    set cleanup [catch {w0cold::limit; memmap -addr 0x43c40000 -clear} cleanup_result]
    if {$rc} {return -options $options $result}
    if {$cleanup} {error $cleanup_result}
    w0cold::cpu
    w0cold::halted 0xe3c8
}

proc w0ap0::main {argv} {
    if {$argv ne {--confirm-exclusive-cold-jtag-sd-absent}} {error {missing exact owner confirmation}}
    w0cold::pinned build/w0-ram-board-preflight/cold-pl.program.20261204-230922251.log cfa84fd2527ec532325747f543a1b0997b721a00391f21c1b0f92c3c6a84c5b8
    w0cold::pinned build/w0-ram-board-preflight/cold-release-readonly.20261204-231022630.log a91d22839d0f3f02df982bd718be50432dd1473aa126a7dfb78485525a2f4ddc
    w0cold::pinned build/w0-ram-board-preflight/identity/run26-navigator_ps.hwh a4561bcb410613bf541ebf95cb0f6693535b87a8a120b9d02e01150fc2d8a090
    set w0cold::deadline [expr {[clock milliseconds] + 25000}]
    # The installed client auto-launches a server only on its exact 127.0.0.1 URLs.
    connect -url tcp:localhost:3121
    try {observe} finally {disconnect}
    w0cold::limit
    puts {OBSERVED_W0_AP0_ID_ONLY address=43c40000 value=4d4a5631 no_dma_no_admission}
}

if {![info exists w0_ap0_fixture]} {
    set rc [catch {w0ap0::main $argv} message]
    if {$rc} {puts stderr "BLOCKED: $message; preserve target and logs, no automatic retry"}
    exit $rc
}
