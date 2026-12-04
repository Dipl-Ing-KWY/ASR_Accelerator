# Read-only analysis of a completed Navigator DCP. One worst setup path per endpoint.
if {$argc != 2} {
    error "usage: report_navigator_w0_setup_failures.tcl <routed.dcp> <new-output-dir>"
}
set dcp [file normalize [lindex $argv 0]]
set out [file normalize [lindex $argv 1]]
if {[file exists $out] || ![file isfile $dcp]} {
    error "requires a checkpoint and a fresh output directory"
}
file mkdir $out
open_checkpoint $dcp
set paths [get_timing_paths -delay_type max -slack_lesser_than 0 -nworst 1 -max_paths 1024]
if {[llength $paths] == 1024} {
    error "setup path collection hit its limit"
}
set csv [open [file join $out failing-setup.tsv] w]
puts $csv "slack_ns\tsource\tsink\tsource_site\tsink_site\tsink_primitive\tlogic_levels"
foreach path $paths {
    set src [get_property STARTPOINT_PIN $path]
    set dst [get_property ENDPOINT_PIN $path]
    set src_cell [get_cells -quiet -of_objects $src]
    set dst_cell [get_cells -quiet -of_objects $dst]
    puts $csv [join [list [get_property SLACK $path] $src $dst \
        [get_property LOC $src_cell] [get_property LOC $dst_cell] \
        [get_property REF_NAME $dst_cell] [get_property LOGIC_LEVELS $path]] "\t"]
}
close $csv
if {[llength $paths]} {
    report_timing -of_objects $paths -file [file join $out failing-setup.rpt]
}
puts "Examined [llength $paths] failing setup endpoints"

# Track the original path family even if it is absent from the failing set.
proc matching_pins {cells filter} {
    if {![llength $cells]} {return {}}
    return [get_pins -quiet -of_objects $cells -filter $filter]
}
set lock_cells [get_cells -hier -quiet -filter {NAME =~ *lock_sync_reg* && REF_NAME =~ FD*}]
set lock_c {}
foreach pin [matching_pins $lock_cells {REF_PIN_NAME == C}] {
    if {[regexp {(^|/)lock_sync_reg\[1\]/C$} $pin]} {
        lappend lock_c $pin
    }
}
set skid [get_cells -hier -quiet -filter {NAME =~ *ps_bd/tx_dma/*I_MM2S_SKID_BUF/* && REF_NAME =~ FD*}]
set fifo [get_cells -hier -quiet -filter {NAME =~ *tx/frames* && REF_NAME =~ RAMB*}]
set skid_ce [matching_pins $skid {REF_PIN_NAME == CE}]
set fifo_write [matching_pins $fifo {REF_PIN_NAME =~ WEBWE*}]
set stage [get_cells -hier -quiet -filter {REF_NAME =~ FD* && (NAME =~ *tx_reset_distribution* || NAME =~ *tx_axi_reset* || NAME =~ *reset_out_reg*)}]
set stage_c [matching_pins $stage {REF_PIN_NAME == C}]
set stage_async [matching_pins $stage {REF_PIN_NAME == PRE || REF_PIN_NAME == CLR}]
set stage_q [matching_pins $stage {REF_PIN_NAME == Q}]
set trace [open [file join $out playback-stage.txt] w]
puts $trace "LOCK_C $lock_c\nSKID_CE_COUNT [llength $skid_ce]\nFIFO_WRITE_COUNT [llength $fifo_write]\nSTAGE_C $stage_c\nSTAGE_ASYNC $stage_async"
foreach cell $lock_cells {
    puts $trace "LOCK_CELL $cell [get_property REF_NAME $cell] [get_property LOC $cell] ASYNC_REG=[get_property -quiet ASYNC_REG $cell]"
}
foreach cell $stage {
    puts $trace "STAGE_CELL $cell [get_property REF_NAME $cell] [get_property LOC $cell] ASYNC_REG=[get_property -quiet ASYNC_REG $cell]"
}
foreach pin $stage_q {
    set segments [get_nets -segments -of_objects $pin]
    set loads [get_pins -leaf -of_objects $segments -filter {DIRECTION == IN}]
    puts $trace "STAGE_OUTPUT $pin loads=[llength $loads]"
}
set bclk_reset_cells [get_cells -hier -quiet -filter {NAME =~ *tx/bclk_reset_reg* && REF_NAME =~ FD*}]
set bclk_reset [matching_pins $bclk_reset_cells {REF_PIN_NAME == PRE || REF_PIN_NAME == CLR}]
if {[llength $bclk_reset]} {
    puts $trace "PLAYBACK_BCLK_RESET_STARTPOINTS [all_fanin -flat -startpoints_only -to $bclk_reset]"
}
close $trace
foreach {name from to} [list lock-to-skid $lock_c $skid_ce lock-to-tx-fifo $lock_c $fifo_write \
        lock-to-stage-async $lock_c $stage_async stage-to-skid $stage_c $skid_ce \
        stage-to-tx-fifo $stage_c $fifo_write] {
    if {[llength $from] && [llength $to]} {
        report_timing -delay_type max -from $from -to $to -max_paths 3 -input_pins \
            -file [file join $out $name.rpt]
    }
}
if {[llength $skid_ce]} {
    report_timing -delay_type max -to $skid_ce -max_paths 3 -input_pins \
        -file [file join $out worst-skid-ce.rpt]
}
close_design
