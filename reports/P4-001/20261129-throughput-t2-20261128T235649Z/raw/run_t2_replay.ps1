param([Parameter(Mandatory=$true)][string] $Vectors, [ValidateSet(0,1)][int] $Narrow = 0)
$ErrorActionPreference='Stop'
$root=(Get-Location).Path
$work=Join-Path $root "build/throughput-t2-replay-$Narrow"
$raw=Join-Path $PSScriptRoot "replay-$Narrow"
New-Item -ItemType Directory -Path $work,$raw -Force | Out-Null
Copy-Item -LiteralPath $Vectors -Destination "$work/w4-vectors.txt"
$files=@("$root/pl/tb/compute/tb_projection_replay.sv")
$files+=@('compute_engine_top','m8_w4_broadcast_array','systolic_array') | ForEach-Object {"$root/pl/rtl/compute/$_.sv"}
$generic=@('M_ROWS=16','N_COLS=32','DSP_ROWS=12','WEIGHT_MODE=2','BROADCAST_OPERANDS=1',
           'MAC_PIPELINE=1','W4_EXTRA_PIPELINE=1','W4_TILE_PIPELINE=1',"W4_NARROW_ACC=$Narrow")
$compile=@('xvlog','-sv')+$files
$elab=@('xelab','tb_projection_replay','-s','t2_replay','-timescale','1ns/1ps')
foreach($g in $generic){$elab+=@('-generic_top',$g)}
$sim=@('xsim','t2_replay','--runall','--testplusarg','STIM=w4-vectors.txt')
$record=@{cwd=$work;source_commit=(git rev-parse HEAD).Trim();source_sha256=@(Get-FileHash -LiteralPath $files);
    vectors_sha256=(Get-FileHash "$work/w4-vectors.txt").Hash;
    compile=$compile;elaborate=$elab;steady=$sim+@('--testplusarg','STEADY');stressed=$sim;exit=@{}}
Push-Location $work
try {
    & xvlog -sv @files *> "$raw/compile.log"
    $record.exit.compile=$LASTEXITCODE
    if($LASTEXITCODE){exit $LASTEXITCODE}
    if($Narrow){
        xelab --% tb_projection_replay -s t2_replay -timescale 1ns/1ps -generic_top "M_ROWS=16" -generic_top "N_COLS=32" -generic_top "DSP_ROWS=12" -generic_top "WEIGHT_MODE=2" -generic_top "BROADCAST_OPERANDS=1" -generic_top "MAC_PIPELINE=1" -generic_top "W4_EXTRA_PIPELINE=1" -generic_top "W4_TILE_PIPELINE=1" -generic_top "W4_NARROW_ACC=1" > elab.log 2>&1
    } else {
        xelab --% tb_projection_replay -s t2_replay -timescale 1ns/1ps -generic_top "M_ROWS=16" -generic_top "N_COLS=32" -generic_top "DSP_ROWS=12" -generic_top "WEIGHT_MODE=2" -generic_top "BROADCAST_OPERANDS=1" -generic_top "MAC_PIPELINE=1" -generic_top "W4_EXTRA_PIPELINE=1" -generic_top "W4_TILE_PIPELINE=1" -generic_top "W4_NARROW_ACC=0" > elab.log 2>&1
    }
    $record.exit.elaborate=$LASTEXITCODE
    Copy-Item elab.log "$raw/elab.log"
    if($record.exit.elaborate){exit $record.exit.elaborate}
    xsim --% t2_replay --runall --testplusarg "STIM=w4-vectors.txt" --testplusarg "STEADY" > steady.log 2>&1
    $record.exit.steady=$LASTEXITCODE
    Copy-Item steady.log "$raw/steady.log"
    xsim --% t2_replay --runall --testplusarg "STIM=w4-vectors.txt" > stressed.log 2>&1
    $record.exit.stressed=$LASTEXITCODE
    Copy-Item stressed.log "$raw/stressed.log"
    if($record.exit.steady -or $record.exit.stressed){throw 'Xsim run failed'}
    foreach($mode in 'steady','stressed'){
        if(-not (Select-String '^PASS projection replay works=4 ' -LiteralPath "$mode.log")){
            throw "Missing completion in $mode replay"
        }
    }
} finally {
    $record | ConvertTo-Json -Depth 6 | Set-Content "$raw/execution.json" -Encoding utf8
    Pop-Location
}

