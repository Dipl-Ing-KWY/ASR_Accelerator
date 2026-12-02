# Supply a fresh copy of the generated XPR and its matching VEO.
if {$argc != 2 || ![string match "2025.2*" [version -short]]} {error "need Vivado 2025.2, xpr, veo"}
lassign $argv xpr veo
set root [file normalize [file join [file dirname [info script]] ../..]]
open_project $xpr
set sim [get_filesets sim_1]
set dir [get_property DIRECTORY [current_project]]
set f [open $veo]; set template [read $f]; close $f
set pins [dict create]
foreach line [split $template "\n"] {
    if {![regexp {^\s*\.(\w+)\(.*// (input|output) wire} $line -> pin direction]} continue
    if {$direction eq "output"} {dict set pins $pin ""; continue}
    set val '0
    if {[string match *_aclk $pin]} {set val clk}
    if {[string match *_aresetn $pin]} {set val rstn}
    if {[string match *allow_addr_req $pin]} {set val 1'b1}
    dict set pins $pin $val
}
foreach {bus prefix fields} {
    s_axis_mm2s_cmd rd_cmd {valid ready data}
    s_axis_s2mm_cmd wr_cmd {valid ready data}
    m_axis_mm2s_sts rd_sts {valid ready data keep last}
    m_axis_s2mm_sts wr_sts {valid ready data keep last}
    m_axis_mm2s rd {valid ready data keep last}
    s_axis_s2mm wr {valid ready data keep last}
} {
    foreach field $fields {
        set pin ${bus}_t${field}
        if {![dict exists $pins $pin]} {error "missing port $pin"}
        set signal ${prefix}_${field}
        if {$field eq "data" && [string match *_* $prefix]} {set signal $prefix}
        dict set pins $pin $signal
    }
}
foreach {pin val} {m_axi_mm2s_arready arready m_axi_mm2s_rvalid rvalid
    m_axi_mm2s_rlast rlast m_axi_mm2s_rdata rdata m_axi_s2mm_awready awready
    m_axi_s2mm_wready wready m_axi_s2mm_bvalid bvalid} {
    if {![dict exists $pins $pin]} {error "missing port $pin"}
    dict set pins $pin $val
}
set bindings {}
dict for {pin val} $pins {if {$val ne ""} {lappend bindings ".${pin}($val)"}}
set f [open [file join $dir matrix_mover_binding.svh] w]
puts $f "matrix_mover ip([join $bindings ,]);"
close $f
foreach src {pl/rtl/control/matrix_w0_extent.sv pl/rtl/control/matrix_w0_transfer.sv pl/tb/control/tb_matrix_w0_extent.sv} {
    add_files -fileset sim_1 -norecurse [file join $root $src]
}
set_property include_dirs [list $dir [file join $root pl/tb/control]] $sim
set_property verilog_define ACTUAL_IP $sim
set_property top tb_matrix_w0_extent $sim
set_property xsim.simulate.runtime 0ns $sim
launch_simulation -simset sim_1 -mode behavioral
run all
if {[get_value -radix unsigned /tb_matrix_w0_extent/passed] ne "1"} {error "no witness"}
