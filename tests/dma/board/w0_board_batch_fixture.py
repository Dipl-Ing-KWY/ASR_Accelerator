"""Child for the batch CLI's fixture mode. It exposes no debugger backend."""

import sys
import tkinter

from test_w0_cold_pl_witness import MOCK


def main(argv):
    script, scenario, *arguments = argv
    tcl = tkinter.Tcl()
    tcl.eval("rename puts fixture_output")
    tcl.eval(MOCK)
    tcl.eval(r"""
        rename puts {}
        rename fixture_output puts
        set w0_batch_fixture 1
        set configured 1
        set done 4
        set registers(pc) 0xe3c8
        set memory(0xf8000240) 0
        set memory(0xf8000900) 15
        set connected 0
        set ap_map 0
        proc configparams {parameter} {
            if {$parameter ne "force-mem-accesses"} {error {unknown parameter}}
            return 0
        }
        proc connect {args} {
            if {$args ne {-url tcp:localhost:3121} || $::connected} {error {unexpected connection}}
            incr ::connected
            puts FIXTURE_CONNECT
        }
        proc disconnect {} {puts FIXTURE_DISCONNECT}
        proc memmap {args} {
            if {$::target ne "APU"} {error {unexpected map target}}
            switch -exact -- $args {
                -list {
                    if {!$::ap_map} {return {No memory regions currently set for the active target during this session}}
                    return "0x43c40000  0x64  0x0  1 \n    properties {Alignment 4}"
                }
                {-addr 0x43c40000 -size 0x64 -flags 1 -alignment 4} {set ::ap_map 1}
                {-addr 0x43c40000 -clear} {set ::ap_map 0}
                default {error {unexpected map operation}}
            }
        }
        rename mrd previous_mrd
        proc mrd {args} {
            set address [lindex $args end-1]
            if {$::target eq "APU"} {
                if {[lrange $args 0 end-2] ne {-address-space AP0 -size w} || [lindex $args end] != 1} {
                    error {unsafe APU read}
                }
                if {$address < 0xf8000000} {
                    if {!$::ap_map || $address < 0x43c40000 || $address > 0x43c40060} {error {unsafe AXI read}}
                    if {$address == 0x43c40000} {
                        if {$::scenario eq "timeout"} {after 2500; error {fixture timed out}}
                        if {$::scenario eq "transport-error"} {error {fixture Memory get failed}}
                    }
                }
                return [format {%08x: %08x} $address $::memory($address)]
            }
            return [previous_mrd {*}$args]
        }
        foreach proc {stop dow bpadd con stpi mwr rwr} {
            proc $proc {args} {error {mutation unavailable in fixture}}
        }
    """)
    tcl.setvar("scenario", scenario)
    tcl.eval(r"""
        switch $scenario {
            idle-mismatch {set memory(0x43c40014) 1}
            clock-mismatch {set memory(0xf8000170) 0x00600600}
            release-mismatch {set memory(0xf8000900) 0}
        }
    """)
    tcl.call("source", script)
    try:
        tcl.call("w0batch::main", tuple(arguments))
    except tkinter.TclError as error:
        print(f"BLOCKED: {error}", file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
