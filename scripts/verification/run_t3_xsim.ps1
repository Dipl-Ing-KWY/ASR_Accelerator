param(
    [Parameter(Mandatory=$true)][string] $ScheduleBundle,
    [Parameter(Mandatory=$true)][string] $Ledger,
    [Parameter(Mandatory=$true)][string] $OutputDirectory,
    [string] $SourceRoot = '.',
    [string] $Python = 'python',
    [switch] $Overlap,
    [switch] $Stress
)
$ErrorActionPreference='Stop'
$root=(Resolve-Path "$PSScriptRoot/../..").Path
$inputFiles=(Resolve-Path $ScheduleBundle).Path
$ledgerFile=(Resolve-Path $Ledger).Path
$source=(Resolve-Path $SourceRoot).Path
$out=[System.IO.Path]::GetFullPath($OutputDirectory)
$runner=Join-Path $PSScriptRoot 'run_t3_throughput_replay.py'
$hostArgs=@($runner,'--prepare-only','--source-root',$source,'--bundle',$inputFiles,'--ledger',$ledgerFile,'--out',$out)
if($Overlap){$hostArgs+='--overlap'}
if($Stress){$hostArgs+='--stress'}
Push-Location $root
try {
    & $Python @hostArgs
    if($LASTEXITCODE){exit $LASTEXITCODE}
} finally { Pop-Location }
$snapshot=Get-Content "$out/execution.json" -Raw | ConvertFrom-Json
$sources=@($snapshot.source_sha256.PSObject.Properties.Name)
$compile=@('-sv')+$sources
$elaborate=@('tb_t3_work_replay','-s','t3_replay','-timescale','1ns/1ps','-generic_top',"OVERLAP_LOAD=$([int]$Overlap.IsPresent)")
$record=@{cwd=$out; fixture_and_source=$snapshot; compile=@('xvlog')+$compile;
    elaborate=@('xelab')+$elaborate; simulation=@('xsim','t3_replay','--runall',
    '--testplusarg','packet=packet.hex','--testplusarg','gold=golden.hex','--testplusarg','schedule=works.txt')}
if($Stress){$record.simulation+=@('--testplusarg','STRESS')}
Push-Location $out
try {
    $record | ConvertTo-Json -Depth 10 | Set-Content 'xsim-execution.json' -Encoding utf8
    & xvlog @compile *> xvlog-stdout.log
    if($LASTEXITCODE){exit $LASTEXITCODE}
    if($Overlap){
        xelab --% tb_t3_work_replay -s t3_replay -timescale 1ns/1ps -generic_top "OVERLAP_LOAD=1" > xelab-stdout.log 2>&1
    } else {
        xelab --% tb_t3_work_replay -s t3_replay -timescale 1ns/1ps -generic_top "OVERLAP_LOAD=0" > xelab-stdout.log 2>&1
    }
    if($LASTEXITCODE){exit $LASTEXITCODE}
    if($Stress){
        xsim --% t3_replay --runall --testplusarg "packet=packet.hex" --testplusarg "gold=golden.hex" --testplusarg "schedule=works.txt" --testplusarg "STRESS" > simulation.log 2>&1
    } else {
        xsim --% t3_replay --runall --testplusarg "packet=packet.hex" --testplusarg "gold=golden.hex" --testplusarg "schedule=works.txt" > simulation.log 2>&1
    }
    if($LASTEXITCODE){exit $LASTEXITCODE}
    $done=Select-String '^PASS T3_COMPLETE works=48 ' -LiteralPath simulation.log
    $rows=@(Select-String '^PASS T3_WORK ' -LiteralPath simulation.log)
    if(-not $done -or $rows.Count -ne 48){throw 'incomplete T3 results'}
    $done.Line
} finally { Pop-Location }
