# Read-only checker for a completed Navigator W0 implementation checkpoint.
# Usage: vivado -mode batch -source check_navigator_w0_routed.tcl -tclargs <routed.dcp> <evidence-dir>
if {$argc != 2} {
    error "usage: check_navigator_w0_routed.tcl <routed.dcp> <evidence-dir>"
}
set dcp [file normalize [lindex $argv 0]]
set evidence [file normalize [lindex $argv 1]]
if {![file isfile $dcp]} {
    error "routed checkpoint does not exist: $dcp"
}
file mkdir $evidence
open_checkpoint $dcp

proc save_report {name script} {
    set path [file join $::evidence $name]
    if {[catch {uplevel 1 [list {*}$script -file $path]} message]} {
        set f [open $path w]
        puts $f "REPORT_COMMAND_FAILED: $message"
        close $f
        puts "REPORT_COMMAND_FAILED $name: $message"
    } else {
        puts "REPORT_WRITTEN $path"
    }
}

proc object_names {objects} {
    set names {}
    foreach object $objects {
        lappend names [get_property NAME $object]
    }
    return $names
}

set trace [open [file join $evidence w0_routed_endpoints.txt] w]
puts $trace "CHECKPOINT $dcp"
puts $trace "PART [get_property PART [current_design]]"

# Find the physical PS7 endpoint by primitive pin identity instead of relying
# on a synthesized hierarchical instance name.
set ps_cells [get_cells -hier -filter {REF_NAME == PS7}]
if {[llength $ps_cells] != 1} {
    puts $trace "PS7_CELLS [object_names $ps_cells]"
    close $trace
    error "expected one PS7 primitive"
}
set ps [lindex $ps_cells 0]
set irq_pins {}
foreach pin [get_pins -of_objects $ps] {
    if {[get_property REF_PIN_NAME $pin] eq {IRQF2P[2]}} {
        lappend irq_pins $pin
    }
}
if {[llength $irq_pins] != 1} {
    puts $trace "PS7_IRQ_F2P_PINS [object_names [get_pins -of_objects $ps]]"
    close $trace
    error "could not uniquely identify PS7 IRQ_F2P\[2\]"
}
set irq_pin [lindex $irq_pins 0]
set irq_pin_name [get_property NAME $irq_pin]
set irq_nets [get_nets -of_objects $irq_pin]
set irq_segments [get_nets -segments -of_objects $irq_pin]
puts $trace "PS7_IRQ_PIN $irq_pin_name"
puts $trace "PS7_IRQ_NETS [object_names $irq_nets]"
puts $trace "PS7_IRQ_SEGMENTS [object_names $irq_segments]"

# IRQ is a registered output in matrix_w0_mmio and is wired through the
# concat's bit 2. In the placed checkpoint that boundary is net aliasing, so
# the IRQ flop Q segment must be one of the PS pin's resolved net segments.
set irq_source_pins [get_pins -leaf -of_objects $irq_segments -filter {DIRECTION == OUT}]
set irq_candidates {}
foreach pin $irq_source_pins {
    set refpin [get_property REF_PIN_NAME $pin]
    set cell [get_cells -of_objects $pin]
    if {$refpin ni {"Q" "QN"} || ![llength $cell]} {
        continue
    }
    set cell_name [get_property NAME [lindex $cell 0]]
    if {[string match -nocase "*irq*" $cell_name] &&
        ([string match -nocase "*engine*" $cell_name] ||
         [string match -nocase "*control*" $cell_name])} {
        lappend irq_candidates $pin
    }
}
puts $trace "PS7_IRQ_LEAF_DRIVERS [object_names $irq_source_pins]"
puts $trace "W0_IRQ_REGISTER_CANDIDATES [object_names $irq_candidates]"
set matched_irq_sources {}
foreach pin $irq_candidates {
    set nets [get_nets -segments -of_objects $pin]
    set common 0
    foreach net $nets {
        if {[lsearch -exact $irq_segments $net] >= 0} {
            set common 1
        }
    }
    if {$common} {
        lappend matched_irq_sources $pin
    }
}
if {[llength $matched_irq_sources] != 1} {
    close $trace
    error "expected one W0 IRQ register Q segment reaching PS7 IRQ_F2P\[2\]"
}
set irq_q [lindex $matched_irq_sources 0]
puts $trace "W0_IRQ_REGISTER_Q [get_property NAME $irq_q]"
foreach net $irq_segments {
    puts $trace "IRQ_SEGMENT [get_property NAME $net] nodes=[llength [get_nodes -quiet -of_objects $net]]"
}

# Prove the W0 IRQ register is clocked at 100 MHz from the PS7 FCLK_CLK0
# domain. Report all candidate clocks and sources to make naming auditable.
set irq_ff [get_cells -of_objects $irq_q]
set irq_clock_pins [get_pins -of_objects $irq_ff -filter {REF_PIN_NAME == C}]
if {[llength $irq_clock_pins] != 1} {
    close $trace
    error "expected one clock pin on the W0 IRQ register"
}
set irq_clocks [get_clocks -of_objects $irq_clock_pins]
set fclk_pins {}
foreach pin [get_pins -of_objects $ps] {
    if {[get_property REF_PIN_NAME $pin] eq {FCLKCLK[0]}} {
        lappend fclk_pins $pin
    }
}
set fclk_clocks [get_clocks -of_objects $fclk_pins]
set good_clock 0
foreach clk $irq_clocks {
    set name [get_property NAME $clk]
    set period [get_property PERIOD $clk]
    set sources {}
    if {![catch {set sources [get_property SOURCE_PINS $clk]}]} {}
    puts $trace "IRQ_CLOCK name=$name period_ns=$period source_pins=$sources"
    if {[expr {abs(double($period) - 10.0) < 0.0001}] &&
        [lsearch -exact $fclk_clocks $clk] >= 0} {
        set good_clock 1
    }
}
puts $trace "PS7_FCLK_CLK0_PIN [object_names $fclk_pins]"
puts $trace "PS7_FCLK_CLK0_CLOCKS [object_names $fclk_clocks]"
if {!$good_clock} {
    close $trace
    error "W0 IRQ register is not clocked by PS7 FCLK_CLK0 at 10.000 ns"
}

set w0_regs [filter [all_registers -cells -clock $irq_clocks] \
    {NAME =~ engine/* || NAME =~ ps_bd/w0_mover/*}]
if {![llength $w0_regs]} {
    close $trace
    error "no W0 registers found on the verified FCLK0 clock"
}
puts $trace "W0_FCLK0_REGISTER_COUNT [llength $w0_regs]"
save_report w0_launch_timing.rpt [list report_timing -delay_type min_max -from $w0_regs -max_paths 3]
save_report w0_capture_timing.rpt [list report_timing -delay_type min_max -to $w0_regs -max_paths 3]

# Report the actual PS7 HP interface handshake pins and their traced start
# points. This supplements the sanctioned BD ownership check and exposes
# whether the routed W0 movers remain on HP0 while audio remains on HP1.
foreach port {SAXIHP0 SAXIHP1} {
    foreach suffix {ARVALID AWVALID} {
        set wanted $port$suffix
        set pins {}
        foreach pin [get_pins -of_objects $ps] {
            if {[get_property REF_PIN_NAME $pin] eq $wanted} {
                lappend pins $pin
            }
        }
        if {[llength $pins] != 1} {
            puts $trace "HP_ENDPOINT_MISSING $wanted candidate_pins=[object_names [get_pins -of_objects $ps]]"
            close $trace
            error "could not uniquely identify PS7 $wanted endpoint"
        }
        set pin [lindex $pins 0]
        set sources [all_fanin -flat -startpoints_only -to $pin]
        if {![llength $sources]} {
            close $trace
            error "PS7 $wanted has no traced source pins"
        }
        puts $trace "HP_ENDPOINT $wanted pin=[get_property NAME $pin] startpoints=[object_names $sources]"
    }
}
close $trace

save_report clocks.rpt {report_clocks}
save_report timing_summary.rpt {report_timing_summary -report_unconstrained}
save_report check_timing.rpt {check_timing -verbose}
save_report timing_exceptions.rpt {report_exceptions -coverage}
save_report clock_interaction.rpt {report_clock_interaction -delay_type min_max}
save_report bus_skew.rpt {report_bus_skew}
save_report cdc.rpt {report_cdc -details}
save_report drc.rpt {report_drc}
save_report utilization.rpt {report_utilization -hierarchical}
save_report route_status.rpt {report_route_status}

puts "PASS W0 routed endpoint trace: $irq_pin_name <= [get_property NAME $irq_q]; W0 IRQ clock candidates [object_names $irq_clocks]; evidence $evidence"
close_design
