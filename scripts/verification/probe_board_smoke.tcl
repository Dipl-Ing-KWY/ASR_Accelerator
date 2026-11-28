if {$argc != 2} {
    error "usage: vivado -mode batch -source probe_board_smoke.tcl -tclargs <m8|m8_w4_clock|audio|es8388> <build-dir>"
}
set variant [lindex $argv 0]
set expected_signatures [dict create m8 4d385041 m8_w4_clock 4d385734 audio 4d315041 es8388 4d314144]
if {![dict exists $expected_signatures $variant]} { error "unknown smoke test variant: $variant" }
set expected [dict get $expected_signatures $variant]
set out [file normalize [lindex $argv 1]]
set bit [file join $out ${variant}_board_smoke.bit]
set ltx [file join $out ${variant}_board_smoke.ltx]
foreach file [list $bit $ltx] {
    if {![file isfile $file]} { error "missing board build artifact: $file" }
}

proc exactly_one {objects description} {
    if {[llength $objects] != 1} {
        error "expected one $description, found: $objects"
    }
    return [lindex $objects 0]
}

proc read_probe {probe} {
    return [string tolower [get_property INPUT_VALUE $probe]]
}

open_hw_manager
connect_hw_server -url localhost:3121
set target [exactly_one [get_hw_targets -quiet */xilinx_tcf/Digilent/*] {Digilent target}]
open_hw_target $target
set device [exactly_one [get_hw_devices -quiet -filter {PART == xc7z020}] {XC7Z020 device}]
puts "TARGET=$target DEVICE=$device"
current_hw_device $device
set_property PROGRAM.FILE $bit $device
set_property PROBES.FILE $ltx $device
set_property FULL_PROBES.FILE $ltx $device
program_hw_devices $device
refresh_hw_device $device
set vio [exactly_one [get_hw_vios -quiet -of_objects $device] {VIO core}]
set start [exactly_one [get_hw_probes -quiet -of_objects $vio -filter {NAME =~ *smoke_start}] {start probe}]
set done [exactly_one [get_hw_probes -quiet -of_objects $vio -filter {NAME =~ *smoke_done}] {done probe}]
set pass [exactly_one [get_hw_probes -quiet -of_objects $vio -filter {NAME =~ *smoke_pass}] {pass probe}]
set signature [exactly_one [get_hw_probes -quiet -of_objects $vio -filter {NAME =~ *smoke_signature*}] {signature probe}]
set diagnostics [dict create]
if {$variant eq "es8388"} {
    foreach name {sample_count first_sample last_sample diagnostics} {
        dict set diagnostics $name [exactly_one [get_hw_probes -quiet -of_objects $vio -filter "NAME =~ *smoke_${name}*"] "$name probe"]
    }
}

for {set run 1} {$run <= 3} {incr run} {
    set_property OUTPUT_VALUE 0 $start
    commit_hw_vio $start
    after 100
    refresh_hw_vio $vio
    set idle [list [read_probe $done] [read_probe $pass] [read_probe $signature]]
    if {$idle ne {0 0 00000000} && $idle ne {0 0 0}} {
        error "run $run expected cleared state, observed $idle"
    }
    puts "RUN=$run RESET=$idle"

    set_property OUTPUT_VALUE 1 $start
    commit_hw_vio $start
    for {set poll 0} {$poll < 40} {incr poll} {
        after 100
        refresh_hw_vio $vio
        if {[read_probe $done] eq "1"} { break }
    }
    set result [list [read_probe $done] [read_probe $pass] [read_probe $signature]]
    puts "RUN=$run DONE_PASS_SIGNATURE=$result"
    dict for {name probe} $diagnostics {
        puts "RUN=$run $name=[read_probe $probe]"
    }
    if {$result ne [list 1 1 $expected]} {
        set_property OUTPUT_VALUE 0 $start
        commit_hw_vio $start
        error "$variant board smoke run $run failed"
    }
}

set_property OUTPUT_VALUE 0 $start
commit_hw_vio $start
close_hw_target
disconnect_hw_server
close_hw_manager
puts "PASS: BOARD_SMOKE variant=$variant runs=3"
