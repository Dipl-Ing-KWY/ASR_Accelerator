param([string] $Candidate='build/t5-board-candidate', [string] $ImplementationRun='build/t5-board-candidate-run',
      [string] $Arm='build/t5-arm-r4', [string] $Vectors='build/t5-full-replay-r3',
      [string] $Out='build/t5-navigator-board-pair')
$ErrorActionPreference='Stop'
$python=(Get-Command python -CommandType Application | Select-Object -First 1).Source
$t3='D:/Github_Project/ASR_Accelerator-throughput-20261128T235649Z-t3'
$vivado='D:/vivado/2025.2/Vivado'
$hostBin='D:/Github_Project/ASR_Accelerator/build/vivado25-host/2025.2/Vivado/bin/unwrapped/win64.o'
$env:PATH="$vivado/lib/win64.o;$hostBin;$vivado/tps/win64;$env:PATH"
$env:RDI_DATADIR="D:/vivado/2025.2/data;$vivado/data"
$env:RDI_APPROOT=$vivado
$env:HDI_APPROOT=$vivado
$env:XILINX_VIVADO=$vivado
& $python tests/dma/board/package_t5_navigator_board_pair.py --candidate $Candidate --implementation-run $ImplementationRun `
  --arm $Arm --vectors $Vectors --t3-root $t3 --t3-kit "$t3/build/t3-navigator-board-pair-r2" --out $Out `
  --bootgen "$hostBin/bootgen.exe"
if($LASTEXITCODE){exit $LASTEXITCODE}
$folder=(Resolve-Path $Out).Path
$archive="$folder.tgz"
tar.exe -czf $archive -C (Split-Path -Parent $folder) (Split-Path -Leaf $folder)
if($LASTEXITCODE){exit $LASTEXITCODE}
Get-Item -LiteralPath $archive | Select-Object Length, FullName
Get-FileHash -LiteralPath $archive
