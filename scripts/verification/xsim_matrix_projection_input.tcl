# Supply a fresh copy of the generated XPR and its matching VEO.
if {($argc != 3 && !($argc == 4 && [lindex $argv 3] eq "private_c")) || ![string match "2025.2*" [version -short]]} {error "need Vivado 2025.2, xpr, veo, fixture directory"}
lassign $argv xpr veo fixtures
set full [expr {$argc==4}]
set fixtures [file normalize $fixtures]
foreach node {1 2} {
    foreach kind {a b c} {
        if {![file isfile [file join $fixtures p${node}.${kind}.hex]]} {error "missing fixture"}
    }
}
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
set buses {
    s_axis_mm2s_cmd cmd {valid ready data}
    m_axis_mm2s_sts sts {valid ready data keep last}
    m_axis_mm2s rd {valid ready data keep last}
}
if {$full} {lappend buses s_axis_s2mm_cmd c_cmd {valid ready data} m_axis_s2mm_sts c_sts {valid ready data keep last} s_axis_s2mm wr {valid ready data keep last}}
foreach {bus prefix fields} $buses {
    foreach field $fields {
        set pin ${bus}_t${field}
        if {![dict exists $pins $pin]} {error "missing port $pin"}
        set signal ${prefix}_${field}
        if {$field eq "data" && $prefix ni {rd wr}} {set signal $prefix}
        dict set pins $pin $signal
    }
}
set axi {m_axi_mm2s_arready arready m_axi_mm2s_rvalid rvalid
    m_axi_mm2s_rlast rlast m_axi_mm2s_rdata rdata
}
if {$full} {lappend axi m_axi_s2mm_awready awready m_axi_s2mm_wready wready m_axi_s2mm_bvalid bvalid}
foreach {pin val} $axi {
    if {![dict exists $pins $pin]} {error "missing port $pin"}
    dict set pins $pin $val
}
set bindings {}
dict for {pin val} $pins {if {$val ne ""} {lappend bindings ".${pin}($val)"}}
set f [open [file join $dir matrix_projection_binding.svh] w]
puts $f [format {localparam fixture_root="%s/";} $fixtures]
puts $f "matrix_mover ip([join $bindings ,]);"
close $f
foreach src {pl/rtl/integration/matrix_w0_projection_input.sv pl/rtl/control/matrix_w0_panel_read.sv pl/rtl/dataflow/matrix_raw_loader.sv pl/rtl/dataflow/m7_a_panel_cache.sv pl/rtl/compute/compute_engine_top.sv pl/rtl/compute/systolic_array.sv pl/rtl/compute/m8_w4_broadcast_array.sv pl/tb/dataflow/tb_matrix_raw_loader.sv} {
    add_files -fileset sim_1 -norecurse [file join $root $src]
}
set_property include_dirs [list $dir [file join $root pl/tb/dataflow]] $sim
set defines MATRIX_ACTUAL_IP
if {$full} {
    foreach src {pl/rtl/integration/matrix_w0_projection.sv pl/rtl/dataflow/matrix_private_c_writer.sv} {
        add_files -fileset sim_1 -norecurse [file join $root $src]
    }
    lappend defines MATRIX_PRIVATE_C
}
set_property verilog_define $defines $sim
set_property top tb_matrix_raw_loader $sim
set_property xsim.simulate.runtime 0ns $sim
launch_simulation -simset sim_1 -mode behavioral
run all
if {[get_value -radix unsigned /tb_matrix_raw_loader/passed] ne "1"} {error "no witness"}
