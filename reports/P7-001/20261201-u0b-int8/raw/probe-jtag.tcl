open_hw_manager
connect_hw_server
set targets [get_hw_targets -quiet]
puts "U0B_JTAG_TARGETS [llength $targets]"
foreach target $targets {
    puts "U0B_JTAG_TARGET $target"
}
disconnect_hw_server
close_hw_manager
