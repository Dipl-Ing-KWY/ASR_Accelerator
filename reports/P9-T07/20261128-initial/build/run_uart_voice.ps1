param([string]$Run = 'p9-t07-live1', [int]$Cycles = 2)
$ErrorActionPreference='Stop'
if ($Run -notmatch '^[a-z0-9-]+$' -or $Cycles -notin 1,2) { throw 'Invalid run identity or count' }
$stage=$PSScriptRoot
$stimulus=(Resolve-Path 'artifacts/deploy/20261122-p1-003/p1-003-smoke/0.wav').Path
$hash=(Get-FileHash -LiteralPath $stimulus).Hash.ToLowerInvariant()
if ($hash -ne '668bf8df51a10027b84d5d8816a1ce11ae93545538dc05cfe2aa6811d399c250') { throw 'Unexpected speech fixture' }
$player=[System.Media.SoundPlayer]::new($stimulus)
$player.Load()
$port=[IO.Ports.SerialPort]::new('COM3',115200,'None',8,'One')
$port.Encoding=[Text.UTF8Encoding]::new($false)
$port.NewLine=[string][char]10
$port.ReadTimeout=500
$tag='P9_VOICE_'+[guid]::NewGuid().ToString('N').Substring(0,8)
$deadline=[DateTime]::UtcNow.AddSeconds(420)
$log=[IO.StreamWriter]::new((Join-Path $stage "$Run.uart.log"),$false,[Text.UTF8Encoding]::new($false))
$stimulusLog=[IO.StreamWriter]::new((Join-Path $stage "$Run.stimulus.log"),$false,[Text.UTF8Encoding]::new($false))
$read=0
try {
    $port.Open()
    $port.Write([string][char]13)
    Start-Sleep -Milliseconds 300
    if ($port.ReadExisting() -notmatch '[#$]\s*$') { throw 'Maintenance shell unavailable' }
    $cmd='cd /tmp/p9_voice && ( printf ''\n{0}_BEGIN\n''; code=0; mkfifo {1}.fifo && ( tee {1}.events.log <{1}.fifo & relay=$!; sh run_navigator_voice_lab.sh /tmp/p9_voice /tmp/{1} {2} >{1}.fifo 2>{1}.stderr.log || code=$?; wait "$relay"; exit "$code" ) || code=$?; printf ''\n{0}_END %s\n'' "$code" )' -f $tag,$Run,$Cycles
    $port.Write($cmd+[char]13)
    while ([DateTime]::UtcNow -lt $deadline) {
        try { $line=$port.ReadLine().TrimEnd([char]13) } catch [TimeoutException] { continue }
        $log.WriteLine($line)
        $log.Flush()
        if ($line -eq 'P9_MIC_STARTED') {
            $read++
            $player.Play()
            $stamp=[DateTime]::UtcNow.ToString('o')
            $stimulusLog.WriteLine("epoch=$read host_utc=$stamp sha256=$hash")
            $stimulusLog.Flush()
            "Acoustic fixture played for MIC epoch $read"
        } elseif ($line.StartsWith($tag+'_END ')) {
            $status=[int]$line.Substring(($tag+'_END ').Length)
            if ($status) { throw "Board runner exited $status" }
            if ($read -ne $Cycles+1) { throw "Expected $($Cycles+1) MIC markers, got $read" }
            "PASS: board runner, $read acoustic stimulus starts"
            return
        } elseif ($line.StartsWith('{') -and $line.Contains('p9_t07.voice.v1')) {
            $line
        }
    }
    throw 'Board runner did not return before host deadline'
} finally {
    $player.Stop(); $player.Dispose(); $port.Dispose(); $log.Dispose(); $stimulusLog.Dispose()
}
