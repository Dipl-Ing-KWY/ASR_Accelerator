param([Parameter(Mandatory=$true)][string] $OutputDirectory, [switch] $Stress, [switch] $EdgeOnly)
$ErrorActionPreference='Stop'
$stage=[System.IO.Path]::GetFullPath($OutputDirectory)
$prep=@('python',"$PSScriptRoot/prepare_t5_xsim.py",'--oracle','build/t5-panel-oracle',
       '--bundle','build/t5-product-final','--out',$stage)
& python @($prep[1..($prep.Length-1)])
if($LASTEXITCODE){exit $LASTEXITCODE}
$src=Get-Content "$stage/fixture.json" -Raw | ConvertFrom-Json
$sources=@($src.sources.PSObject.Properties.Name)
$commands=@{prepare=$prep;compile=@('xvlog','-sv')+$sources;
  elab=@('xelab','tb_t5_projection_m6','-s','t5_m6','-timescale','1ns/1ps');
  sim=@('xsim','t5_m6','--runall','--testplusarg','packet=packet.hex','--testplusarg','gold=golden.hex','--testplusarg','schedule=schedule.txt')}
if($Stress -and $EdgeOnly){throw 'Stress and EdgeOnly target different scenarios'}
if($EdgeOnly){$commands.sim+=@('--testplusarg','EDGE_ONLY')}
if($Stress){$commands.sim+=@('--testplusarg','STRESS')}
$exits=@{}
Push-Location $stage
try {
    & xvlog -sv @sources *> compile.log
    $exits.compile=$LASTEXITCODE
    if($LASTEXITCODE){exit $LASTEXITCODE}
    & xelab tb_t5_projection_m6 -s t5_m6 -timescale 1ns/1ps *> elab.log
    $exits.elab=$LASTEXITCODE
    if($LASTEXITCODE){exit $LASTEXITCODE}
    if($Stress){
        xsim --% t5_m6 --runall --testplusarg "packet=packet.hex" --testplusarg "gold=golden.hex" --testplusarg "schedule=schedule.txt" --testplusarg "STRESS" > sim.log 2>&1
    }elseif($EdgeOnly){
        xsim --% t5_m6 --runall --testplusarg "packet=packet.hex" --testplusarg "gold=golden.hex" --testplusarg "schedule=schedule.txt" --testplusarg "EDGE_ONLY" > sim.log 2>&1
    }else{
        xsim --% t5_m6 --runall --testplusarg "packet=packet.hex" --testplusarg "gold=golden.hex" --testplusarg "schedule=schedule.txt" > sim.log 2>&1
    }
    $exits.sim=$LASTEXITCODE
    $expected=if($EdgeOnly){'^PASS T5_EDGE '}else{'^PASS T5_COMPLETE works=48 '}
    $pass=Select-String $expected -LiteralPath sim.log
    if($exits.sim -or -not $pass){Get-Content sim.log -Tail 8; throw 'T5 replay did not pass'}
    $pass.Line
} finally {
    @{cwd=$stage;command=$commands;exit=$exits;fixture=$src} | ConvertTo-Json -Depth 7 | Set-Content execution.json -Encoding utf8
    Pop-Location
}
