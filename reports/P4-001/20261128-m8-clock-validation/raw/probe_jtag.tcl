# Enumerate cable and FPGA without changing board state.
open_hw_manager
connect_hw_server -url localhost:3121
set targets [get_hw_targets -quiet]
puts "TARGET_COUNT=[llength $targets]"
foreach target $targets {
    open_hw_target $target
    foreach device [get_hw_devices -quiet] {
        puts "TARGET=$target DEVICE=$device PART=[get_property PART $device]"
    }
    close_hw_target
}
disconnect_hw_server
close_hw_manager
puts {PASS: hardware scan complete}
