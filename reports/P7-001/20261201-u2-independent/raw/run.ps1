param([Parameter(Mandatory)][string]$BaselineRoot,
      [Parameter(Mandatory)][string]$Fixture,
      [Parameter(Mandatory)][string]$Points)
$ErrorActionPreference='Stop'
$source='5a2c91813939b79d7fb999b9145ec79c4570bf57'
git diff --quiet $source -- ps/pl_hal/job_planner.cc ps/pl_hal/job_planner.h
if ($LASTEXITCODE) { exit 1 }
$raw=$PSScriptRoot
$exe='build/u2-independent'
New-Item -ItemType Directory -Force $exe | Out-Null
$gold=Join-Path $Points 'oracle/input.bin'
python -c "from pathlib import Path; data=Path(r'$gold').read_bytes(); assert len(data)==1278336; Path(r'$exe/p1.expected.bin').write_bytes(data[:1011904]); Path(r'$exe/p2.expected.bin').write_bytes(data[1011904:])"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
g++ -std=c++11 -O2 -Wall -Wextra -Werror -static -I "$BaselineRoot/ps/pl_hal" -I $Fixture "$raw/u2_pack_timing.cc" "$BaselineRoot/ps/pl_hal/job_planner.cc" -o "$exe/baseline.exe" *> "$raw/baseline-compile.log"
if ($LASTEXITCODE) { Get-Content "$raw/baseline-compile.log"; exit $LASTEXITCODE }
g++ -std=c++11 -O2 -Wall -Wextra -Werror -static -DU2_REUSE -I ps/pl_hal -I $Fixture "$raw/u2_pack_timing.cc" ps/pl_hal/job_planner.cc -o "$exe/candidate.exe" *> "$raw/candidate-compile.log"
if ($LASTEXITCODE) { Get-Content "$raw/candidate-compile.log"; exit $LASTEXITCODE }
for ($trial=0; $trial -lt 6; $trial++) {
    $order=if($trial%2 -eq 0) {@('baseline','candidate')} else {@('candidate','baseline')}
    for ($i=1; $i -le 2; $i++) {
        $p="p$i"
        $name=if($i -eq 1) {'out'} else {'ffn3'}
        $za=(Get-Content "$Points/$p.za.txt" -Raw).Trim()
        foreach ($mode in $order) {
            & "$exe/$mode.exe" $name "$Points/$p.a.bin" "$Points/$p.b.bin" $za "$exe/$p.expected.bin" > "$raw/$p-$mode-$trial.ns"
            if ($LASTEXITCODE) { exit $LASTEXITCODE }
        }
    }
}
@{candidate=$source; baseline=(git -C $BaselineRoot rev-parse HEAD).Trim(); compiler=(g++ --version | Select-Object -First 1); timer='QueryPerformanceCounter'; assets=@(Get-FileHash "$Fixture/hal_projection_tables.inc",$gold,"$Points/p1.a.bin","$Points/p1.b.bin","$Points/p2.a.bin","$Points/p2.b.bin"); rounds=6; warmup=20; timed=200} | ConvertTo-Json -Depth 4 | Set-Content -Encoding utf8 "$raw/manifest.json"
python "$raw/summarize.py" > "$raw/summary.json"
$rc=$LASTEXITCODE
if (!$rc) { Get-Content "$raw/summary.json" }
exit $rc
