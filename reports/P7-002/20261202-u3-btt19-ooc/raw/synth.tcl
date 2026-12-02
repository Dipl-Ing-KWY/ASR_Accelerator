lassign $argv root constants profile group_constants xdc out
if {$argc != 6} {
    error {expected worktree, T5 constants, control package, group package, XDC and output}
}
set part xc7z020clg400-2
set top navigator_u3_btt19_group_trial
create_project -in_memory -part $part
read_verilog -sv [list $constants $profile $group_constants]
foreach file {
    control/axil_frontend.sv control/register_file.sv control/work_validator.sv
    control/work_sequencer.sv control/event_irq.sv control/control_counters.sv
    control/accelerator_control_top.sv
    dataflow/tile_ram.sv dataflow/operand_reader.sv dataflow/axis_tx_packer.sv
    dataflow/result_store.sv dataflow/m7_projection_feed.sv
    dataflow/m7_projection_feed_overlap.sv dataflow/m7_a_panel_cache.sv
    compute/systolic_array.sv compute/compute_engine_top.sv
    integration/navigator_projection_core.sv dataflow/m7_projection_work.sv
    dataflow/m7_u3_btt19_group_trial.sv integration/navigator_u3_btt19_group_trial.sv
} {
    read_verilog -sv [file join $root pl rtl $file]
}
read_xdc $xdc
synth_design -top $top -part $part -mode out_of_context
report_utilization -hierarchical -file [file join $out utilization.rpt]
report_timing_summary -report_unconstrained -file [file join $out timing.rpt]
report_clocks -file [file join $out clocks.rpt]
check_timing -verbose -file [file join $out check_timing.rpt]
puts {PASS U3_BTT19_OOC_SYNTH}
