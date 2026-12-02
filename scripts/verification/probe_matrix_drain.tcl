# vivado -mode batch -source <this script> -tclargs <generated .xpr> <generated .veo>
if {$argc != 2 || ![string match "2025.2*" [version -short]]} {error "expected Vivado 2025.2, XPR and VEO"}
lassign $argv xpr veo
open_project $xpr
set f [open $veo r]
set template [read $f]
close $f
# Bind the ports actually emitted by this Vivado instance, including optional pins.
set inputs {}
foreach line [split $template "\n"] {
    if {[regexp {^\s*\.(\w+)\(.*// input wire} $line -> pin]} {
        set value '0
        if {[string match *_aclk $pin]} {set value clk}
        if {[string match *_aresetn $pin]} {set value rstn}
        if {[string match *allow_addr_req $pin]} {set value 1'b1}
        dict set inputs $pin $value
    }
}
foreach {pin value} {
    s_axis_s2mm_cmd_tvalid cmd s_axis_s2mm_cmd_tdata 72'h050000100040800008
    s_axis_s2mm_tvalid data s_axis_s2mm_tlast 1'b1 s_axis_s2mm_tkeep 8'hff
    s_axis_s2mm_tdata 64'h123456789abcdef0 m_axi_s2mm_awready 1'b1
    m_axi_s2mm_wready 1'b1 m_axi_s2mm_bvalid resp m_axis_s2mm_sts_tready 1'b1
} {
    if {![dict exists $inputs $pin]} {error "missing VEO input $pin"}
    dict set inputs $pin $value
}
set ports {}
dict for {pin val} $inputs {lappend ports ".${pin}($val)"}
set sv [file normalize [file join [get_property DIRECTORY [current_project]] matrix_drain_tb.sv]]
set f [open $sv w]
puts $f {`timescale 1ns/1ps
module matrix_drain_tb;
bit clk, rstn, cmd, data, resp;
bit passed;
always #5 clk = !clk;
integer na=0, nw=0, nb=0, ns=0;
}
puts $f "matrix_mover dut([join $ports ,]);"
puts $f {
always @(posedge clk) if (rstn) begin
  if (dut.m_axi_s2mm_awvalid) begin
    if (na || dut.m_axi_s2mm_awaddr !== 'h1000 || dut.m_axi_s2mm_awlen !== 0 ||
        dut.m_axi_s2mm_awsize !== 3) $fatal(1,"AW");
    na <= na+1;
  end
  if (dut.m_axi_s2mm_wvalid) begin
    if (nw || dut.m_axi_s2mm_wlast !== 1 || dut.m_axi_s2mm_wstrb !== 8'hff ||
        dut.m_axi_s2mm_wdata !== 64'h123456789abcdef0) $fatal(1,"W");
    nw <= nw+1;
  end
  if (resp && dut.m_axi_s2mm_bready) nb <= nb+1;
  if (dut.m_axis_s2mm_sts_tvalid) begin
    if (!(nb || (resp && dut.m_axi_s2mm_bready)) || ns ||
        dut.m_axis_s2mm_sts_tdata !== 8'h85 ||
        dut.m_axis_s2mm_sts_tkeep !== 1 || dut.m_axis_s2mm_sts_tlast !== 1)
      $fatal(1,"early, duplicate or invalid status");
    ns <= ns+1;
  end
end
initial begin
  repeat(20) @(negedge clk); rstn=1;
  repeat(20) @(negedge clk); cmd=1;
  do @(posedge clk); while (dut.s_axis_s2mm_cmd_tready !== 1);
  @(negedge clk); cmd=0; data=1;
  do @(posedge clk); while (dut.s_axis_s2mm_tready !== 1);
  @(negedge clk); data=0;
  wait(na==1 && nw==1);
  repeat(32) @(negedge clk); resp=1;
  do @(posedge clk); while (dut.m_axi_s2mm_bready !== 1);
  @(negedge clk); resp=0;
  wait(ns==1); repeat(32) @(negedge clk);
  if (nb!=1) $fatal(1,"response count");
  passed=1; $display("S2MM_DELAYED_B_DRAIN_OBSERVED"); $finish;
end
initial #20000 $fatal(1,"timeout");
endmodule}
close $f
add_files -fileset sim_1 -norecurse $sv
set_property top matrix_drain_tb [get_filesets sim_1]
set_property xsim.simulate.runtime 0ns [get_filesets sim_1]
launch_simulation -simset sim_1 -mode behavioral
run all
if {[get_value -radix unsigned /matrix_drain_tb/passed] ne "1"} {error "missing drain witness"}
