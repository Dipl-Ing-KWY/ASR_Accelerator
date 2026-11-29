param([Parameter(Mandatory)][string] $Output)
$ErrorActionPreference='Stop'
$fixture='build/t5-t3-regression'
$archive='reports/P4-003/20261129-throughput-t5-20261128T235649Z/raw/t3-regression/xsim-execution.json'
$plan=Get-Content $archive -Raw | ConvertFrom-Json
if(Test-Path $Output){throw 'Choose a new regression output path.'}
$dest=New-Item -ItemType Directory -Path $Output
$inputs=@("$fixture/packet.hex","$fixture/golden.hex","$fixture/works.txt")
Copy-Item -LiteralPath $inputs -Destination $dest.FullName
$sources=@($plan.compile[2..($plan.compile.Length-1)])
@{commit=(git rev-parse HEAD).Trim();source_sha256=@(Get-FileHash $sources);fixtures=@(Get-FileHash $inputs);
  compile=$plan.compile;elaborate=$plan.elaborate;simulation=$plan.simulation} |
  ConvertTo-Json -Depth 6 | Set-Content "$($dest.FullName)/execution.json" -Encoding utf8
Push-Location $dest.FullName
try {
    & xvlog -sv @sources *> compile.log
    if($LASTEXITCODE){exit $LASTEXITCODE}
    xelab --% tb_t3_work_replay -s t3_replay -timescale 1ns/1ps -generic_top "OVERLAP_LOAD=1" > elab.log 2>&1
    if($LASTEXITCODE){exit $LASTEXITCODE}
    xsim --% t3_replay --runall --testplusarg "packet=packet.hex" --testplusarg "gold=golden.hex" --testplusarg "schedule=works.txt" > simulation.log 2>&1
    if($LASTEXITCODE){exit $LASTEXITCODE}
    $pass=Select-String '330624' -LiteralPath simulation.log
    if(!$pass){Get-Content simulation.log -Tail 12;throw 'T3 frozen-cycle replay differs'}
    $pass.Line
} finally { Pop-Location }
