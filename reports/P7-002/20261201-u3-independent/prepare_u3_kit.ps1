param(
    [Parameter(Mandatory)][string]$Route,
    [Parameter(Mandatory)][string]$Module,
    [Parameter(Mandatory)][string]$Vectors,
    [Parameter(Mandatory)][string]$Overlay,
    [Parameter(Mandatory)][string]$RestoreOverlay,
    [Parameter(Mandatory)][string]$Output,
    [string]$Bootgen='D:/vivado/2025.2/Vivado/bin/bootgen.bat'
)
$ErrorActionPreference='Stop'
$root=(Get-Location).Path
$timing=Get-Content "$Route/implemented_timing.rpt" -Raw
$row=[regex]::Match($timing,'(?m)^\s*(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(\d+)\s+\d+\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(\d+)\s+\d+\s+-?\d+\.\d+\s+-?\d+\.\d+\s+\d+\s+\d+\s*$')
if (!$row.Success){throw 'Missing implemented timing summary'}
if ([double]$row.Groups[1].Value -lt 0 -or [double]$row.Groups[4].Value -lt 0 -or
    $row.Groups[2].Value -ne '0.000' -or $row.Groups[5].Value -ne '0.000' -or
    $row.Groups[3].Value -ne '0' -or $row.Groups[6].Value -ne '0') {
    throw 'U3 board test timing gate is open'
}
$checks=Get-Content "$Route/check_timing.rpt" -Raw
if ($checks -notmatch 'no_clock \(0\)' -or $checks -notmatch 'unconstrained_internal_endpoints \(0\)'){
    throw 'U3 clock or unconstrained endpoint check failed'
}
$status=Get-Content "$Route/route_status.rpt" -Raw
$n=[regex]::Match($status,'# of routable nets\.+\s*:\s*(\d+)').Groups[1].Value
$full=[regex]::Match($status,'# of fully routed nets\.+\s*:\s*(\d+)').Groups[1].Value
if (!$n -or $n -ne $full -or $status -notmatch '# of nets with routing errors\.+\s*:\s*0\s*:'){
    throw 'U3 route is incomplete'
}
$drc=Get-Content "$Route/drc.rpt" -Raw
if ($drc -match '\|\s*(?:Error|Critical Warning)\s*\|'){throw 'U3 DRC signoff failed'}
if ($timing -notmatch 'clk_fpga_0\s+\{[^}]+\}\s+10\.000\s+100\.000'){throw 'Expected 100 MHz FCLK0'}
$bit=Join-Path $Route 'navigator_u3_btt17_diagnostic.bit'
$xsa=Join-Path $Route 'navigator_u3_btt17_diagnostic.xsa'
$inputs=Get-Item $bit,$xsa,$Module,$Vectors,$Overlay,$RestoreOverlay
if(Test-Path $Output){throw 'Expected a fresh package output directory'}
New-Item $Output -ItemType Directory | Out-Null
$out=(Resolve-Path $Output).Path
Copy-Item -LiteralPath $bit -Destination "$out/fpga.bit"
[IO.File]::WriteAllText("$out/firmware.bif","all:{ fpga.bit }`n",[Text.UTF8Encoding]::new($false))
Push-Location $out
try {
    & $Bootgen -arch zynq -image firmware.bif -process_bitstream bin 2>&1 | Tee-Object "$out/bootgen.log"
    if($LASTEXITCODE){throw 'bootgen failed'}
    Move-Item -LiteralPath "$out/fpga.bit.bin" -Destination "$out/fpga.bin"
} finally { Pop-Location }
Copy-Item -LiteralPath $Module -Destination "$out/asr_u3_btt17_diag_test.ko"
Copy-Item -LiteralPath $Vectors -Destination "$out/u3_btt17_group_v1.bin"
Copy-Item -LiteralPath $Overlay -Destination "$out/panel-u3.dtbo"
Copy-Item -LiteralPath $RestoreOverlay -Destination "$out/t5-50mhz.dtbo"
Copy-Item -LiteralPath "$PSScriptRoot/check_navigator_fclk0.sh" -Destination "$out/check_navigator_fclk0.sh"
Copy-Item -LiteralPath "$root/tests/dma/board/run_u3_btt17_diag.sh" -Destination "$out/run_u3_btt17_diag.sh"
$names=@('fpga.bin','asr_u3_btt17_diag_test.ko','u3_btt17_group_v1.bin','panel-u3.dtbo','t5-50mhz.dtbo','check_navigator_fclk0.sh','run_u3_btt17_diag.sh')
$manifest=$names | ForEach-Object {"$((Get-FileHash "$out/$_").Hash.ToLowerInvariant())  $_"}
[IO.File]::WriteAllText("$out/SHA256SUMS",($manifest -join "`n")+"`n",[Text.UTF8Encoding]::new($false))
Get-FileHash $inputs.FullName | Select-Object Path,Hash | ConvertTo-Json | Set-Content "$out/host-input-hashes.json" -Encoding utf8NoBOM
tar.exe -czf "$out/u3-live-kit.tgz" -C $out SHA256SUMS @names
if($LASTEXITCODE){exit 1}
Get-FileHash "$out/u3-live-kit.tgz"
