param([Parameter(Mandatory=$true)][string] $Constants)
$ErrorActionPreference='Stop'
$root=(Get-Location).Path
$constants=(Resolve-Path $Constants).Path
$originRoot='D:/Github_Project/ASR_Accelerator'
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
$work=Join-Path $root 'build/throughput-t5-feeder'
$raw=Join-Path $PSScriptRoot 'feeder-synth'
New-Item -ItemType Directory -Path $work,$raw -Force | Out-Null
$native=Join-Path $root 'reports/P4-005/20261125-projection-core-ooc/raw/native-env.tcl'
$flow=Join-Path $PSScriptRoot 't5_feeder_ooc.tcl'
$sources=@((Get-FileHash $constants); (Get-FileHash $(foreach($name in 'tile_ram','operand_reader','m7_projection_feed_overlap','m7_a_panel_cache'){"$root/pl/rtl/dataflow/$name.sv"})))
$args0=@('-mode','batch','-source',$native,'-journal','vivado.jou','-log','vivado.log','-tclargs',$flow,$root,$raw,$constants)
@{cwd=$work;source_commit=(git -C $root rev-parse HEAD).Trim();source_sha256=$sources;
  command=@($vivado)+$args0} | ConvertTo-Json -Depth 5 | Set-Content "$raw/execution.json" -Encoding utf8
Push-Location $work
try {
    & $vivado @args0 *> "$raw/console.log"
    $result=$LASTEXITCODE
    Set-Content "$raw/exit.txt" $result
    exit $result
} finally { Pop-Location }
