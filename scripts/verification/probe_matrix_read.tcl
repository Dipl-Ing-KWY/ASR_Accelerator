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
    s_axis_mm2s_cmd_tvalid cmd s_axis_mm2s_cmd_tdata descriptor
    m_axi_mm2s_arready 1'b1 m_axi_mm2s_rvalid rv m_axi_mm2s_rlast 1'b1
    m_axi_mm2s_rdata 64'h123456789abcdef0 m_axis_mm2s_tready 1'b1
    m_axis_mm2s_sts_tready 1'b1
} {
    if {![dict exists $inputs $pin]} {error "missing VEO input $pin"}
    dict set inputs $pin $value
}
set ports {}
dict for {pin val} $inputs {lappend ports ".${pin}($val)"}
set sv [file normalize [file join [get_property DIRECTORY [current_project]] matrix_read_tb.sv]]
set f [open $sv w]
puts $f {`timescale 1ns/1ps
module matrix_read_tb;
bit clk, rstn, cmd, rv, passed;
logic [71:0] descriptor;
integer requests=0, responses=0, beats=0, statuses=0;
always #5 clk = !clk;
}
puts $f "matrix_mover dut([join $ports ,]);"
puts $f {
always @(posedge clk) if (rstn) begin
  if (dut.m_axi_mm2s_arvalid) begin
    if (requests>=2 || dut.m_axi_mm2s_araddr !== (requests==0 ? 32'h1000 : 32'h2000)
        || dut.m_axi_mm2s_arlen !== 0 || dut.m_axi_mm2s_arsize !== 3)
      $fatal(1,"unexpected read request");
    requests <= requests+1;
  end
  if (rv && dut.m_axi_mm2s_rready) responses <= responses+1;
  if (dut.m_axis_mm2s_tvalid) begin
    if (beats!=0 || dut.m_axis_mm2s_tdata !== 64'h123456789abcdef0
        || dut.m_axis_mm2s_tkeep !== 8'hff || dut.m_axis_mm2s_tlast !== 1)
      $fatal(1,"unexpected payload");
    beats <= beats+1;
  end
  if (dut.m_axis_mm2s_sts_tvalid) begin
    if (statuses!=0 || !(responses || (rv && dut.m_axi_mm2s_rready))
        || dut.m_axis_mm2s_sts_tdata !== 8'h85 || dut.m_axis_mm2s_sts_tkeep !== 1
        || dut.m_axis_mm2s_sts_tlast !== 1) $fatal(1,"unexpected read status");
    statuses <= statuses+1;
  end
end
task submit(input logic [71:0] word);
  @(negedge clk); descriptor=word; cmd=1;
  do @(posedge clk); while (dut.s_axis_mm2s_cmd_tready !== 1);
  @(negedge clk); cmd=0;
endtask
initial begin
  repeat(20) @(negedge clk); rstn=1;
  repeat(20) @(negedge clk);
  submit(72'h050000100040800008);
  wait(requests==1); repeat(16) @(negedge clk);
  if (beats || statuses) $fatal(1,"early retirement");
  rv=1; do @(posedge clk); while (dut.m_axi_mm2s_rready !== 1);
  @(negedge clk); rv=0;
  wait(beats==1 && statuses==1);
  $display("MM2S_SINGLE_READ_RETIRED");
  submit(72'h060000200040800008);
  wait(requests==2);
  // Owner cancellation point: stop issuing CMD. Slave withholds R.
  repeat(64) @(negedge clk);
  if (requests!=2 || responses!=1 || beats!=1 || statuses!=1)
    $fatal(1,"missing outstanding read witness");
  passed=1; $display("MM2S_CANCEL_WITH_R_OUTSTANDING"); $finish;
end
initial #20000 $fatal(1,"timeout");
endmodule}
close $f
add_files -fileset sim_1 -norecurse $sv
set_property top matrix_read_tb [get_filesets sim_1]
set_property xsim.simulate.runtime 0ns [get_filesets sim_1]
launch_simulation -simset sim_1 -mode behavioral
run all
if {[get_value -radix unsigned /matrix_read_tb/passed] ne "1"} {error "missing drain witness"}
