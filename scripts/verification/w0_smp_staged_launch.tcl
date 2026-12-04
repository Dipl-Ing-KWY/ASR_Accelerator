# Komma-only direct SMP launch. Each invocation performs one guarded stage.
set root [file normalize [file join [file dirname [info script]] .. ..]]
set custody --confirm-cold-fsbl-only-no-sd-no-competing-masters
set payloads {
    zImage 0x0a100000 5070032 8c32ac1a8d4fea42bcff0e81152853803222ee8bb3a04e9918d480b1eb3bec59
    direct-smp-diag.dtb 0x0b000000 14557 1867774484b19fe1b21a9a1a99130108c92b756beb196ee56fe4bab6117e3e74
    initrd.cpio.gz 0x0b010000 1321 bb2b5d42ae6fab7e04bbaeb9428b3a79b28d164ea52e98e15784ce991177f344
}

proc hash_file {path expected} {
    set actual [string trim [exec D:/Python/python.exe -I -B -c {import hashlib,sys; print(hashlib.file_digest(open(sys.argv[1], 'rb'), 'sha256').hexdigest())} $path]]
    if {$actual ne $expected} {error "SHA256 mismatch: $path"}
}

proc pa {addr} {
    set raw [mrd -address-space PA $addr 1]
    if {![regexp {^\s*(?:0x)?([0-9a-fA-F]+):\s+([0-9a-fA-F]{8})\s*$} $raw -> where hex] ||
        [scan $where %llx] != $addr} {error "invalid PA response at $addr"}
    return [scan $hex %llx]
}

proc core_word {addr} {
    set raw [mrd $addr 1]
    if {![regexp {^\s*(?:0x)?([0-9a-fA-F]+):\s+([0-9a-fA-F]{8})\s*$} $raw -> where hex] ||
        [scan $where %llx] != $addr} {error "invalid CPU0 default-space response at $addr"}
    return [scan $hex %llx]
}

proc expect_read {reader address expected} {
    if {[$reader $address] != $expected} {error "$reader $address differs from expected $expected"}
}

proc reg_value {raw name} {
    set pattern [format {\m%s\s*:\s*(?:0x)?([0-9a-f]{1,8})\M} $name]
    if {![regexp -nocase $pattern $raw -> value]} {error "unreadable CPU0 $name"}
    return [scan $value %llx]
}

proc reg {name} {
    return [reg_value [rrd -no-bits $name] $name]
}

proc expect_reg {name value} {
    if {[reg $name] != $value} {error "CPU0 $name differs from expected $value"}
}

proc halted {pc} {
    if {![regexp {^Stopped(?:: \(.*\))?$} [state]]} {error {CPU0 is no longer halted}}
    expect_reg pc $pc
}

proc clear_debug_boundary {} {
    # The pinned CPU0 breakpoint is hardware and temporary. Require that XSDB
    # and its agent have removed it. Never touch another client's breakpoint.
    set entries [string trim [bplist]]
    if {$entries ne {No breakpoints currently set from this session}} {
        error "breakpoint table is not empty: $entries"
    }
}

proc ps_quiet {} {
    foreach {address expected} {0xf800025c 0 0xf8000244 0 0xf8000910 0x18 0xf8006054 1
                               0xf8000170 0x00300600 0xf8000108 0x00036008 0xf800010c 0x3f 0xf8000178 0} {
        expect_read pa $address $expected
    }
    foreach {address expected} {0xf8f00000 3 0xf8f00004 0x511 0xf8f00040 0x00100000
                               0xf8f00044 0xffe00000 0xf8f02100 0} {
        expect_read core_word $address $expected
    }
    set swdt [pa 0xf8005000]
    set awdt [core_word 0xf8f00628]
    set devcfg [pa 0xf8007014]
    set ds [pa 0xf8003000]
    set dbg [pa 0xf8003d00]
    set cr0 [pa 0xf8003e00]
    set threads {}
    for {set channel 0} {$channel < 8} {incr channel} {
        lappend threads [format %08x [pa [format 0x%08x [expr {0xf8003100 + 8*$channel}]]]]
    }
    puts [format {PS_QUIET_RAW swdt=%08x awdt0=%08x devcfg=%08x dmac_ds=%08x dmac_dbg=%08x dmac_cr0=%08x dmac_cs=%s} \
              $swdt $awdt $devcfg $ds $dbg $cr0 [join $threads ,]]
    if {($swdt & 1) || ($awdt & 1) || ($devcfg & 0xc1f7f000) != 0x40000000 ||
        ($ds & 15) || ($dbg & 1) || ($cr0 & 0x70) != 0x70} {
        error {watchdog, PCAP queue/FIFOs, or PL330 manager is not quiescent}
    }
    foreach raw $threads {
        if {[scan $raw %llx] & 15} {error {a PL330 channel is not stopped}}
    }
}

proc before_tail {{expected_cpsr 0x4000005f}} {
    halted 0xe3c8
    expect_reg cpsr $expected_cpsr
    expect_reg sp 0xffff5ff0
    set controls [rrd -no-bits cp15 1]
    if {[reg_value $controls sctlr] != 0x08c51879 || [reg_value $controls actlr] != 0x47 ||
        [reg_value $controls scr] != 0} {error {unexpected CPU0 control or security state}}
    set translation [rrd -no-bits cp15 2]
    set dacr [reg_value [rrd -no-bits cp15 3] dacr]
    if {([reg_value $translation ttbr0] & 0xffffc000) != 0x14000 ||
        [reg_value $translation ttbcr] != 0 || (($dacr >> 30) & 3) ni {1 3} || ($dacr & 3) ni {1 3}} {
        error {CPU0 translation does not prove identity-mapped tail and private PS view}
    }
    expect_read pa 0x00014000 0x00015de6
    expect_read pa 0x00017e3c 0xf8f00c06
    foreach {addr opcode} {0xe3c8 0xee070f15 0xe3cc 0xee070fd5 0xe3d0 0xf57ff04f 0xe3d4 0xf57ff06f
                           0xe3d8 0xe3a04000 0xe3dc 0xee014f10 0xe3e0 0xf57ff06f 0xe3e4 0xe320f002} {
        expect_read core_word $addr $opcode
    }
    clear_debug_boundary
    ps_quiet
}

proc after_tail {} {
    halted 0xe3e4
    expect_reg cpsr 0x400001df
    set controls [rrd -no-bits cp15 1]
    if {([reg_value $controls sctlr] & 0x1005) != 0 || [reg_value $controls scr] != 0} {
        error {CPU0 MMU/cache or security state does not match the tail exit}
    }
    expect_read core_word 0xe3e4 0xe320f002
    clear_debug_boundary
    ps_quiet
}

proc run_tail {} {
    before_tail
    rwr cpsr 0x400001df
    foreach next {0xe3cc 0xe3d0 0xe3d4 0xe3d8 0xe3dc 0xe3e0 0xe3e4} {
        expect_reg cpsr 0x400001df
        stpi -timeout 3000
        halted $next
    }
    after_tail
    puts {OBSERVED_CPU0_ONLY_TAIL_DONE pc=0000e3e4 cpu1_reset_clock_unchanged}
}

proc checked_payloads {} {
    global root payloads
    set ready {}
    set prev_end 0x08000000
    foreach {name addr count digest} $payloads {
        if {$addr < $prev_end || $addr % 4 || $count <= 0 || $addr + $count > 0x10000000} {
            error {payload interval is outside or overlaps the pinned DDR staging ranges}
        }
        set prev_end [expr {$addr + $count}]
        set source [file join $root build w0-smp-diag-review-03 $name]
        if {![file isfile $source] || [file size $source] != $count} {error "unexpected file size: $source"}
        hash_file $source $digest
        lappend ready $name $addr $count $digest $source
    }
    return $ready
}

proc transfer_chunks {addr count} {
    if {$addr % 4 || $count <= 0} {error {unaligned PA transfer or empty payload}}
    set chunks {}
    set bulk [expr {$count & ~3}]
    for {set offset 0} {$offset < $bulk} {incr offset $size} {
        set size [expr {min(32768, $bulk - $offset)}]
        lappend chunks [format 0x%08x [expr {$addr + $offset}]] w [expr {$size / 4}] $size
    }
    if {$count > $bulk} {
        set tail [expr {$count - $bulk}]
        lappend chunks [format 0x%08x [expr {$addr + $bulk}]] b $tail $tail
    }
    return $chunks
}

proc check_run_deadline {} {
    global env
    if {[info exists ::w0_smp_launch_fixture]} {return}
    if {![info exists env(W0_SMP_RUN_DIR)] || ![info exists env(W0_SMP_DEADLINE_MS)] ||
        [file exists [file join $env(W0_SMP_RUN_DIR) abort]] ||
        [clock milliseconds] >= $env(W0_SMP_DEADLINE_MS)} {
        error {detached run expired or aborted; no further target action}
    }
}

proc chunk_log {kind address width units size} {
    puts [format {PA_CHUNK %s address=%s width=%s count=%d bytes=%d} $kind $address $width $units $size]
    flush stdout
}

proc write_chunks {addr count source output} {
    set input [open $source rb]
    set chunk [file join $output current-write.chunk]
    try {
        foreach {address width units size} [transfer_chunks $addr $count] {
            set data [read $input $size]
            if {[string length $data] != $size} {error {short local input chunk}}
            set file [open $chunk wb]
            try {puts -nonewline $file $data} finally {close $file}
            check_run_deadline
            chunk_log write_begin $address $width $units $size
            mwr -address-space PA -size $width -bin -file $chunk $address $units
            chunk_log write_done $address $width $units $size
        }
    } finally {close $input}
}

proc readback {addr count path digest} {
    set output [open $path {WRONLY CREAT EXCL}]
    fconfigure $output -translation binary -encoding binary
    try {
        foreach {address width units size} [transfer_chunks $addr $count] {
            check_run_deadline
            chunk_log read_begin $address $width $units $size
            set bytes [mrd -address-space PA -size $width -bin $address $units]
            if {[string length $bytes] != $size} {error "short target readback at $address"}
            puts -nonewline $output $bytes
            chunk_log read_done $address $width $units $size
        }
    } finally {close $output}
    hash_file $path $digest
    puts [format {PA_READBACK address=%08x bytes=%d sha256=%s} $addr $count $digest]
}

proc transfer {ready write} {
    global root env
    check_run_deadline
    if {[info exists env(W0_SMP_RUN_DIR)] && ![info exists ::w0_smp_launch_fixture]} {
        set output [file join $env(W0_SMP_RUN_DIR) readback]
    } else {
        set output [file join $root build "w0-smp-pa-[clock milliseconds]-[pid]"]
    }
    if {[file exists $output]} {error {unexpected existing readback directory}}
    file mkdir $output
    puts "READBACK_DIRECTORY $output"
    foreach {name addr count digest source} $ready {
        if {$write} {write_chunks $addr $count $source $output}
        readback $addr $count [file join $output $name] $digest
    }
}

proc launch {} {
    # Set SVC mode first so final register reads are made in the entry bank.
    check_run_deadline
    rwr cpsr 0x400001d3
    expect_reg cpsr 0x400001d3
    foreach {name value} {r0 0 r1 0xffffffff r2 0x0b000000 pc 0x0a100000} {
        check_run_deadline
        rwr $name $value
        expect_reg $name $value
    }
    halted 0x0a100000
    expect_reg cpsr 0x400001d3
    clear_debug_boundary
    puts {SMP_LINUX_ENTRY_ARM_SVC cpu0_only pc=0a100000 r0=00000000 r1=ffffffff r2=0b000000}
    check_run_deadline
    con
    puts {OBSERVED_CPU0_RESUME_REQUESTED}
}

proc main {arguments} {
    global root custody
    set stage [lindex $arguments 0]
    switch -- $stage {
        --qualify {set allowed [list $stage --sd-absent]}
        --cpu0-tail - --load {set allowed [list $stage $custody]}
        --launch {set allowed [list $stage $custody --confirm-receive-only-console-ready]}
        default {error {expected --qualify, --cpu0-tail, --load or --launch}}
    }
    if {$arguments ne $allowed} {error {missing exact stage authorization}}
    hash_file [file join $root build w0-ram-board-preflight smp-preflight-2025-2.20261204-213520187.log] \
        cd27904b25b84ed2f4bf4adba3b4f969e87b639368e971e38c262f360e9f565b
    if {$stage in {--load --launch}} {
        check_run_deadline
        hash_file [file join $root build w0-ram-board-preflight smp-staged.cpu0-tail.20261204-221008614.log] \
            d4fe2c41aa97faa24f5e3ea83ccbb85f2d9182d4c9ab423b365d02c628227ec0
        set ready [checked_payloads]
        puts "XSDB_CLIENT_PID [pid]"
        flush stdout
    }
    connect
    try {
        set chain [jtag targets]
        if {![string match {*210512180081*} $chain] || ![string match {*23727093*} $chain]} {
            error {expected board JTAG chain missing}
        }
        targets -set -filter {name =~ "*Cortex-A9*#0"}
        switch -- $stage {
            --qualify {
                before_tail
                puts {OBSERVED_PS_QUIET_ONLY ownership_requires_operator_history}
            }
            --cpu0-tail {run_tail}
            --load - --launch {
                after_tail
                transfer $ready [expr {$stage eq "--load"}]
                after_tail
                if {$stage eq "--launch"} {launch} else {puts {OBSERVED_THREE_PA_PAYLOADS_ONLY cpu0_still_halted}}
            }
        }
    } finally {disconnect}
}

if {![info exists w0_smp_launch_fixture]} {
    set rc [catch {main $argv} message]
    if {$rc} {puts stderr "BLOCKED: $message; preserve the target and logs, no automatic retry"}
    exit $rc
}
