lassign $argv root raw
set part xc7z020clg400-2
create_project -in_memory -part $part
read_verilog -sv [file join $root pl rtl dataflow m7_a_panel_cache.sv]
set fd [open panel.xdc w]
puts $fd {create_clock -name compute -period 10.000 [get_ports clk]}
close $fd
read_xdc panel.xdc
synth_design -top m7_a_panel_cache -part $part -mode out_of_context
report_utilization -file [file join $raw utilization.rpt]
set fd [open [file join $raw ram_cells.txt] w]
foreach cell [get_cells -hier -filter {REF_NAME =~ RAMB*}] {
    puts $fd "$cell [get_property REF_NAME $cell]"
}
close $fd
puts {PASS: T5_PANEL_RAM_SYNTHESIS_COMPLETED}
