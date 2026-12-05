# Same guarded cold checks, CPU0 tail, PA loader and SMP entry as resource-only.
set w0_resource_launch_fixture 1
source [file join [file dirname [info script]] w0_resource_launch.tcl]
unset w0_resource_launch_fixture

proc owner_payloads {data} {
    set rows [split [string trimright $data "\n"] "\n"]
    set files {zImage reference-one-job.dtb initrd.cpio.gz}
    set addresses {0a100000 0b000000 0b010000}
    set limit {15728640 65536 1048576}
    set payloads {}
    if {[llength $rows] != 3} {error {exactly three owner transfers required}}
    foreach row $rows file $files address $addresses max $limit {
        if {![regexp {^([^ ]+) ([0-9a-f]{8}) ([1-9][0-9]{0,7}) ([0-9a-f]{64})$} $row -> name addr count digest] ||
            $name ne $file || $addr ne $address || $count > $max} {
            error {invalid fixed owner transfer plan}
        }
        lappend payloads $name 0x$addr $count $digest
    }
    return $payloads
}

proc owner_main {argv} {
    set plan [file join $::env(W0_SMP_RUN_DIR) owner-pa.txt]
    check_run_deadline
    hash_file $plan $::env(W0_OWNER_PA_SHA256)
    set fd [open $plan rb]
    try {set data [read $fd 512]} finally {close $fd}
    set w0resource::payloads [owner_payloads $data]
    set w0resource::consent --confirm-fresh-exclusive-owner-cold-jtag-no-sd
    w0resource::main $argv
}

if {![info exists w0_owner_launch_fixture]} {
    set rc [catch {owner_main $argv} message]
    if {$rc} {puts stderr "BLOCKED: $message; preserve session and logs, no retry"}
    exit $rc
}
