param([string] $Candidate='build/t5-board-candidate', [string] $Output='build/t5-board-refined')
$ErrorActionPreference='Stop'
$root=(Get-Location).Path
$originRoot='D:/Github_Project/ASR_Accelerator'
$outputPath=[IO.Path]::GetFullPath($Output)
$runPath="$outputPath-run"
if((Test-Path $outputPath) -or (Test-Path $runPath)){throw 'Physical refinement output already exists.'}
$null=New-Item -ItemType Directory -Path $runPath
$vivadoRoot='D:/vivado/2025.2/Vivado'
$hostBin=Join-Path $originRoot 'build/vivado25-host/2025.2/Vivado/bin/unwrapped/win64.o'
$vivado=Join-Path $hostBin 'vivado.exe'
$env:PATH="$vivadoRoot/lib/win64.o;$hostBin;$vivadoRoot/tps/win64;$env:PATH"
$env:RDI_DATADIR="D:/vivado/2025.2/data;$vivadoRoot/data"
$env:RDI_APPROOT=$vivadoRoot
$env:HDI_APPROOT=$vivadoRoot
$env:XILINX_VIVADO=$vivadoRoot
$env:RDI_PLATFORM='win64'
$env:RDI_OPT_EXT='.o'
$env:TCL_LIBRARY="$vivadoRoot/tps/tcl/tcl8.6"
$checkpoint=(Resolve-Path "$Candidate/routed.dcp").Path
$source=Get-Content "$Candidate-run/execution.json" -Raw | ConvertFrom-Json
$native="$root/reports/P4-005/20261125-projection-core-ooc/raw/native-env.tcl"
$flow=Join-Path $PSScriptRoot 'refine-routed.tcl'
$vivadoArgs=@('-mode','batch','-source',$native,'-log','vivado.log','-journal','vivado.jou',
              '-tclargs',$flow,$checkpoint,$outputPath)
@{cwd=$runPath; image=$outputPath; commit=$source.commit;
  files=@($source.files)+@(Get-FileHash -LiteralPath $checkpoint,$flow);
  original_execution=(Get-FileHash "$Candidate-run/execution.json").Hash;
  command=@($vivado)+$vivadoArgs} | ConvertTo-Json -Depth 6 | Set-Content "$runPath/execution.json" -Encoding utf8
Push-Location $runPath
try {
    & $vivado @vivadoArgs *> console.log
    $result=$LASTEXITCODE
    Set-Content exit.txt $result
    exit $result
} finally { Pop-Location }
