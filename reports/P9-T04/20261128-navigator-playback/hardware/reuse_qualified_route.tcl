set p9_main [lindex $argv 0]
set ::p9_reference [lindex $argv 1]
set argv [lrange $argv 2 end]
set argc [llength $argv]
rename place_design p9_place_design
proc place_design {args} {
    if {[file isfile $::p9_reference]} {
        puts "P9-T04: incremental place/route reference $::p9_reference"
        read_checkpoint -incremental $::p9_reference
    }
    p9_place_design {*}$args
}
source $p9_main
