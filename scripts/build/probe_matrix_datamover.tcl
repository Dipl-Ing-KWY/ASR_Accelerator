# Run in a fresh output directory to preserve prior IP evidence.
if {![string match "2025.2*" [version -short]]} {error "Vivado 2025.2 required"}
if {$argc != 1} {error "supply a fresh output directory"}
set out [file normalize [lindex $argv 0]]
if {[file exists $out]} {error "output already exists"}
create_project matrix_probe $out -part xc7z020clg400-2
create_ip -name axi_datamover -vendor xilinx.com -library ip -version 5.1 -module_name matrix_mover
set ip [get_ips matrix_mover]
report_property -file [file join $out catalog-properties.txt] $ip
foreach direction {mm2s s2mm} {
    foreach {name value} [list c_include_$direction Full c_include_${direction}_dre 0 \
        c_m_axi_${direction}_data_width 64 c_${direction}_btt_used 23 \
        c_${direction}_burst_size 16] {
        set_property CONFIG.$name $value $ip
    }
}
set_property CONFIG.c_m_axis_mm2s_tdata_width 64 $ip
set_property CONFIG.c_s_axis_s2mm_tdata_width 64 $ip
generate_target all $ip
report_property -file [file join $out generated-properties.txt] $ip
report_ip_status -file [file join $out ip-status.txt]
puts "Generated candidate only. Review XCI, wrapper, clocks, ports and shutdown simulation before freeze."
