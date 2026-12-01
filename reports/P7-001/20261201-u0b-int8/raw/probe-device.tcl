open_hw_manager
connect_hw_server
set targets [get_hw_targets -quiet]
puts "U0B_TARGET_COUNT [llength $targets]"
foreach target $targets {
    current_hw_target $target
    open_hw_target
    set devices [get_hw_devices -quiet]
    puts "U0B_DEVICE_COUNT [llength $devices]"
    foreach device $devices {
        puts "U0B_DEVICE [get_property PART $device]"
    }
    close_hw_target
}
disconnect_hw_server
close_hw_manager
