lassign $argv checkpoint raw
open_checkpoint $checkpoint
proc paths {raw title from to} {
    set fd [open [file join $raw class_counts.txt] a]
    puts $fd "$title: from=[llength $from], to=[llength $to]"
    close $fd
    if {[llength $from] && [llength $to]} {
        report_timing -delay_type max -max_paths 3 -from $from -to $to -file [file join $raw "${title}.rpt"]
    }
}
set ctrl [get_cells -hier -quiet -filter {IS_SEQUENTIAL && (NAME =~ *slice_q_reg* || NAME =~ *accepted_count_reg* || NAME =~ *tile_req_tag* || NAME =~ *tag_q_reg* || NAME =~ *col_mask_reg* || NAME =~ *row_mask_reg*)}]
set ces [get_pins -hier -quiet -filter {(NAME =~ *acc_reg*/CE || NAME =~ *acc_reg*/R)}]
set dsp [get_cells -hier -quiet -filter {REF_NAME == DSP48E1}]
set a_b_ports [get_ports -quiet {mac_a* mac_b*}]
set contribution [get_cells -hier -quiet -filter {IS_SEQUENTIAL && NAME =~ *contribution*reg*}]
set acc [get_cells -hier -quiet -filter {IS_SEQUENTIAL && NAME =~ *acc_reg*}]
set acc_d [get_pins -hier -quiet -filter {NAME =~ *acc_reg*/D}]
set mux_sel [get_cells -hier -quiet -filter {IS_SEQUENTIAL && (NAME =~ row_q_reg* || NAME =~ col_q_reg*)}]
set result_value [get_ports -quiet result_value*]
paths $raw ctrl_to_ce_r $ctrl $ces
paths $raw axis_operand_to_dsp $a_b_ports $dsp
paths $raw dsp_to_contribution $dsp $contribution
paths $raw contribution_to_acc $contribution $acc_d
paths $raw feedback $acc $acc_d
paths $raw result_mux_select $mux_sel $result_value
paths $raw result_mux_data $acc $result_value
puts {PASS: PATH_CLASSES_REPORTED}

