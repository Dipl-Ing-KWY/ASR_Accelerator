param(
    [string]$ReviewLog,
    [ValidateRange(1,330)][int]$CaptureSeconds = 60,
    [string]$CapturePath,
    [string]$OneJobRun
)
$ErrorActionPreference = 'Stop'

function Receive-SmpUart {
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$stamp = Get-Date -Format yyyyMMdd-HHmmssfff
$path = if ($CapturePath) { $CapturePath } else {
    Join-Path $root "build/w0-ram-board-preflight/smp-diag-uart.$stamp.log"
}
$port = [IO.Ports.SerialPort]::new('COM6', 115200, [IO.Ports.Parity]::None, 8, [IO.Ports.StopBits]::One)
$port.Handshake = [IO.Ports.Handshake]::None
$port.DtrEnable = $false
$port.RtsEnable = $false
$port.ReadTimeout = 100
$sent = $false
if ($OneJobRun) {
    if ($OneJobRun -cnotmatch '^\d{8}-\d{6}-[0-9a-f]{12}$' -or
        (Split-Path (Split-Path $path -Parent) -Leaf) -cne $OneJobRun) { throw 'Invalid owner run' }
    $runDir = Split-Path $path -Parent
    $permit = Join-Path $runDir 'owner-send-once'
    $abort = Join-Path $runDir 'abort'
    $done = Join-Path $runDir 'owner-capture-done'
    $port.WriteTimeout = 1000
}
$output = [IO.File]::Open($path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
try {
    $port.Open()
    Write-Host "RECEIVE_ONLY_READY $path"
    $deadline = [Diagnostics.Stopwatch]::StartNew()
    $buffer = [byte[]]::new(1024)
    while ($deadline.Elapsed.TotalSeconds -lt $CaptureSeconds -and $output.Length -lt 262144) {
        if ($OneJobRun -and ((Test-Path -LiteralPath $abort) -or
            ($sent -and (Test-Path -LiteralPath $done)))) { break }
        if ($OneJobRun -and !$sent -and (Test-Path -LiteralPath $permit)) {
            $permitText = [IO.File]::ReadAllText($permit)
            if ($permitText -cnotmatch "\A$OneJobRun ([0-9]{10})`n\z") { throw 'Invalid one-shot UART permit' }
            if ([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() -ge [long]$Matches[1] -or
                (Test-Path -LiteralPath $abort)) { throw 'Expired or aborted one-shot UART permit' }
            $sent = $true
            $port.Write("RUN W0 FFN3 ONCE`n")
            Write-Host "OWNER_UART_TOKEN_SENT $OneJobRun"
        }
        try {
            $size = $port.Read($buffer, 0, [Math]::Min($buffer.Length, 262144 - $output.Length))
        } catch [TimeoutException] {
            continue
        }
        $output.Write($buffer, 0, $size)
        $output.Flush()
    }
} finally {
    $port.Dispose()
    $output.Dispose()
}
return $path
}

$path = if ($ReviewLog) { (Resolve-Path -LiteralPath $ReviewLog).Path } else { Receive-SmpUart }
if ($OneJobRun) {
    Write-Host "OWNER_UART_CLOSED sha256=$((Get-FileHash -LiteralPath $path).Hash.ToLowerInvariant())"
    return
}
$log = [IO.File]::ReadAllText($path).Replace("`r", '')
$expected = @(
    'ASR_SMP_DIAG_BEGIN v=1'
    'CMDLINE=console=ttyPS0,115200 earlycon rdinit=/init ip=off'
    'CPU_ONLINE=0-1'
    'CPU_AFFINITY cpu=0 observed=0 iterations=4096'
    'CPU_AFFINITY cpu=1 observed=1 iterations=4096'
    'ASR_SMP_DIAG_DONE online=0-1'
) -join "`n"
$bootPattern = '(?m)^.*Linux version 6\.12\.40-xilinx-g31626ef92ff1[^\n]*\n'
$cpuPattern = '(?m)^.*CPU1:.*cpu\s+1,\s*socket\s+0,\s*mpidr\s+80000001[^\n]*\n'
$smpPattern = '(?m)^.*smp: Brought up 1 node, 2 CPUs[^\n]*\n'
$boot = [regex]::Matches($log, $bootPattern)
$cpu = [regex]::Matches($log, $cpuPattern)
$smp = [regex]::Matches($log, $smpPattern)
$witness = [regex]::Matches($log, [regex]::Escape($expected + "`n"))
if ($boot.Count -ne 1 -or $cpu.Count -ne 1 -or $smp.Count -ne 1 -or $witness.Count -ne 1 -or
    $boot[0].Index -ge $cpu[0].Index -or $cpu[0].Index -ge $smp[0].Index -or
    $smp[0].Index -ge $witness[0].Index) {
    throw "Required same-stream SMP witness incomplete or ambiguous. Preserve $path."
}
Write-Host "OBSERVED_SMP_UART_ONLY sha256=$((Get-FileHash -LiteralPath $path).Hash.ToLowerInvariant())"
