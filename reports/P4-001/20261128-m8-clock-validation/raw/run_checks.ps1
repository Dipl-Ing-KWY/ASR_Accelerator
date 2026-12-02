param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('route','sweep','probe','board-build','board-resume','board-export','board-probe')]
    [string] $Check,
    [ValidateSet(100,125,150,160)]
    [int] $Frequency = 100
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../../../..')).Path
$vivadoRoot = 'D:/vivado/2025.2/Vivado'
$hostTree = Join-Path $repo 'build/vivado25-host/2025.2/Vivado'
$hostBin = Join-Path $hostTree 'bin/unwrapped/win64.o'
$vivado = Join-Path $hostBin 'vivado.exe'
$env:PATH = "$vivadoRoot/lib/win64.o;$hostBin;$vivadoRoot/tps/win64;$env:PATH"
$env:RDI_DATADIR = "D:/vivado/2025.2/data;$vivadoRoot/data"
$env:RDI_APPROOT = $vivadoRoot
$env:HDI_APPROOT = $vivadoRoot
$env:XILINX_VIVADO = $vivadoRoot
$env:RDI_PLATFORM = 'win64'
$env:RDI_OPT_EXT = '.o'
$env:TCL_LIBRARY = "$vivadoRoot/tps/tcl/tcl8.6"
$env:RT_LIBPATH = "$vivadoRoot/scripts/rt/data"
$env:SYNTH_COMMON = $env:RT_LIBPATH
$env:RT_TCL_PATH = "$vivadoRoot/scripts/rt/base_tcl/tcl"
$native = Join-Path $repo 'reports/P4-005/20261125-projection-core-ooc/raw/native-env.tcl'
$checkpoint = Join-Path $repo 'build/pl/20261128-m8-clock160-optimized/m8_synth.dcp'
$work = Join-Path $repo 'build/pl/20261128-m8-clock-validation'
New-Item -ItemType Directory -Path $work -Force | Out-Null
$board = Join-Path $work "board_$Frequency"
$name = $Check
switch ($Check) {
    'route' { $flow = @((Join-Path $PSScriptRoot 'route_m8_ooc.tcl'), $checkpoint, (Join-Path $PSScriptRoot 'routed')) }
    'sweep' { $flow = @((Join-Path $PSScriptRoot 'check_synth_timing.tcl'), $checkpoint, (Join-Path $PSScriptRoot 'sweep')) }
    'probe' { $flow = @((Join-Path $PSScriptRoot 'probe_jtag.tcl')) }
    'board-build' {
        $name = "board-build-$Frequency"
        $flow = @((Join-Path $repo 'scripts/build/build_m8_w4_clock_board_smoke.tcl'), $board, '-compute_mhz', "$Frequency")
    }
    'board-resume' {
        $name = "board-resume-$Frequency"
        $nativeBuild = Join-Path $board 'project/m8_w4_clock_board_smoke.runs/impl_1/m8_w4_clock_board_smoke_top.tcl'
        $flow = @((Join-Path $PSScriptRoot 'resume_board_route.tcl'), $nativeBuild, $board, "$Frequency")
        $work = Join-Path $repo "build/pl/b$Frequency"
        New-Item -ItemType Directory -Path $work -Force | Out-Null
    }
    'board-export' {
        $name = "board-export-$Frequency"
        $savedRoute = Join-Path $repo "build/pl/b$Frequency/m8_w4_clock_board_smoke_top_routed.dcp"
        $flow = @((Join-Path $PSScriptRoot 'resume_board_route.tcl'), $savedRoute, $board, "$Frequency")
    }
    'board-probe' {
        $name = "board-probe-$Frequency"
        $flow = @((Join-Path $repo 'scripts/verification/probe_board_smoke.tcl'), 'm8_w4_clock', $board)
    }
}
Push-Location $work
try {
    & $vivado -mode batch -source $native -journal "$name.jou" -log "$name.log" -tclargs @flow *> "$name-console.log"
    if ($LASTEXITCODE -ne 0) { throw "Vivado $name exited with $LASTEXITCODE. See $work/$name-console.log" }
} finally {
    Pop-Location
}
