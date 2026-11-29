lassign $argv root raw constants
set part xc7z020clg400-2
create_project -in_memory -part $part
read_verilog -sv $constants
foreach leaf {tile_ram operand_reader m7_a_panel_cache m7_projection_feed_overlap} {
    read_verilog -sv [file join $root pl rtl dataflow ${leaf}.sv]
}
set fd [open feeder.xdc w]
puts $fd {create_clock -name compute -period 10.000 [get_ports clk_compute]}
close $fd
read_xdc feeder.xdc
synth_design -top m7_projection_feed_overlap -part $part -mode out_of_context -generic M_ROWS=16 -generic N_COLS=16 -generic T5_PANEL_CACHE=1
report_utilization -file [file join $raw utilization.rpt]
report_utilization -hierarchical -file [file join $raw utilization_hier.rpt]
set fd [open [file join $raw ram_cells.txt] w]
foreach cell [get_cells -hier -filter {REF_NAME =~ RAMB* || REF_NAME =~ RAMD* || REF_NAME =~ RAMS*}] {
    puts $fd "$cell [get_property REF_NAME $cell]"
}
close $fd
puts {PASS: T5_FEEDER_RAM_SYNTHESIS_COMPLETED}
