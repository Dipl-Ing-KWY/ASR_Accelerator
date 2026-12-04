$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
$script = Join-Path $root 'scripts/verification/capture_w0_smp_uart.ps1'
$run = Join-Path $root ("build/w0-uart-fixtures-" + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $run | Out-Null
$good = @(
    '[    0.000000] Linux version 6.12.40-xilinx-g31626ef92ff1 (builder)'
    '[    0.100000] CPU1: thread -1, cpu 1, socket 0, mpidr 80000001'
    '[    0.101000] smp: Brought up 1 node, 2 CPUs'
    'ASR_SMP_DIAG_BEGIN v=1'
    'CMDLINE=console=ttyPS0,115200 earlycon rdinit=/init ip=off'
    'CPU_ONLINE=0-1'
    'CPU_AFFINITY cpu=0 observed=0 iterations=4096'
    'CPU_AFFINITY cpu=1 observed=1 iterations=4096'
    'ASR_SMP_DIAG_DONE online=0-1'
)
$cases = @(
    @{Name='good'; Lines=$good; Pass=$true}
    @{Name='truncated'; Lines=$good[0..7]; Pass=$false}
    @{Name='wrong-order'; Lines=@($good[0], $good[2], $good[1]) + $good[3..8]; Pass=$false}
    @{Name='duplicate-boot'; Lines=$good + $good[0]; Pass=$false}
)
foreach ($case in $cases) {
    $log = Join-Path $run "$($case.Name).log"
    [IO.File]::WriteAllText($log, ($case.Lines -join "`r`n") + "`r`n")
    $passed = $false
    try {
        & $script -ReviewLog $log
        $passed = $true
    } catch {
        if ($_.Exception.Message -notlike 'Required same-stream SMP witness incomplete or ambiguous*') { throw }
    }
    if ($passed -ne $case.Pass) { throw "Unexpected receipt result for $($case.Name)" }
}
Write-Host 'PASS 4 offline UART receipt fixtures'
