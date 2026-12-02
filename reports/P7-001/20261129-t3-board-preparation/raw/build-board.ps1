param([string] $OriginalRoot='D:/Github_Project/ASR_Accelerator', [string] $Output='build/t3-board-candidate')
$ErrorActionPreference='Stop'
$root=(Get-Location).Path
$outputPath=[IO.Path]::GetFullPath($Output)
$runPath="$outputPath-run"
New-Item -ItemType Directory -Path $runPath -Force | Out-Null
$originRoot=$OriginalRoot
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
$env:RT_LIBPATH="$vivadoRoot/scripts/rt/data"
$env:SYNTH_COMMON=$env:RT_LIBPATH
$env:RT_TCL_PATH="$vivadoRoot/scripts/rt/base_tcl/tcl"
$inputs=@(
  "$originRoot/build/board/navigator_dma_probe_reset_fix_20261124/project/navigator_dma_probe.srcs/sources_1/bd/navigator_ps/navigator_ps.bd",
  "$originRoot/build/tests/navigator-16x16-candidate/control/m6_control_params_pkg.sv",
  "$originRoot/build/board/navigator-16x16-config/m6_joint_board.tcl",
  "$originRoot/build/tests/navigator-16x16-candidate/generated/p1006_reference_constants.sv"
)
$native="$root/reports/P4-005/20261125-projection-core-ooc/raw/native-env.tcl"
$flow="$root/scripts/build/build_navigator_m6_joint_probe.tcl"
$vivadoArgs=@('-mode','batch','-source',$native,'-log','vivado.log','-journal','vivado.jou','-tclargs',$flow,$outputPath)+$inputs+@('--overlap-load')
@{cwd=$runPath; image=$outputPath; commit=(git rev-parse HEAD).Trim(); files=@(Get-FileHash -LiteralPath ($inputs+@($native,$flow))); command=@($vivado)+$vivadoArgs} | ConvertTo-Json -Depth 6 | Set-Content "$runPath/execution.json" -Encoding utf8
Push-Location $runPath
try {
    & $vivado @vivadoArgs *> console.log
    $result=$LASTEXITCODE
    Set-Content exit.txt $result
    exit $result
} finally { Pop-Location }
