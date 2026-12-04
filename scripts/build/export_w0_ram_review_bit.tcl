# Offline export from the verified run-26 checkpoint. No hardware commands.
if {$argc != 2} {
    error {usage: export_w0_ram_review_bit.tcl <run-26-routed.dcp> <new-output-dir>}
}
if {![string match {2025.2*} [version -short]]} {error {Vivado 2025.2 required}}
set dcp [file normalize [lindex $argv 0]]
set out [file normalize [lindex $argv 1]]
if {[file exists $out] || ![file isfile $dcp]} {error {requires existing DCP and fresh output}}
set expected 5929382086df8322d6c5294fb9b16421b330da0022f2945b5fd512b4933f56e6
set actual [string trim [exec python -c {import hashlib,sys; print(hashlib.file_digest(open(sys.argv[1], 'rb'), 'sha256').hexdigest())} $dcp]]
if {$actual ne $expected} {error {run-26 DCP hash mismatch}}
open_checkpoint $dcp
if {[get_property PART [current_design]] ne {xc7z020clg400-2}} {error {unexpected part}}
set clock [get_clocks -quiet clk_fpga_0]
if {[llength $clock] != 1 || abs([get_property PERIOD $clock] - 10.0) > 0.0001} {
    error {missing 10 ns W0 clock}
}
file mkdir $out
write_bitstream [file join $out w0-run26-review.bit]
close_design
