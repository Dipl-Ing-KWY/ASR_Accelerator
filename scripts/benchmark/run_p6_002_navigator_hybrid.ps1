param(
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9_]+$')][string]$RunId,
    [Parameter(Mandatory)][string]$RuntimeDirectory,
    [Parameter(Mandatory)][string]$Module,
    [ValidateSet(1,2)][int]$Threads = 2,
    [switch]$ProfileProjection,
    [string]$Port = 'COM3'
)
$ErrorActionPreference='Stop'
$uart='scripts/benchmark/p1_004_board_uart.ps1'
$report="reports/P6-002/$RunId"
$raw="$report/raw"
$temp="build/board/$RunId"
$bundle="asr_${RunId}_bundle"
$target="/tmp/$bundle"
$out="/tmp/asr_${RunId}_results"
New-Item -ItemType Directory $report | Out-Null
New-Item -ItemType Directory -Path $raw,$temp | Out-Null
New-Item -ItemType Directory "$temp/$bundle" | Out-Null
foreach ($file in 'asr-sherpa-hybrid','mic-live-stream','p6-002-projection-numeric') {
    Copy-Item -LiteralPath (Join-Path $RuntimeDirectory $file) -Destination "$temp/$bundle/"
}
Copy-Item -LiteralPath $Module -Destination "$temp/$bundle/asr_projection_exec.ko"
Copy-Item -LiteralPath tests/dma/board/run_p6_002_hybrid_comparison.sh -Destination "$temp/$bundle/"
$hashes=Get-ChildItem "$temp/$bundle" -File | Sort-Object Name | ForEach-Object { '{0}  {1}' -f (Get-FileHash $_.FullName).Hash.ToLowerInvariant(), $_.Name }
[IO.File]::WriteAllText((Join-Path (Resolve-Path "$temp/$bundle").Path SHA256SUMS), ($hashes -join "`n") + "`n")
Copy-Item -LiteralPath "$temp/$bundle/SHA256SUMS" -Destination "$raw/SHA256SUMS"
Copy-Item -LiteralPath (Join-Path $RuntimeDirectory 'build.log') -Destination "$raw/runtime-build.log"
tar.exe -czf "$temp/$bundle.tgz" -C $temp $bundle
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $uart -Action Send -Port $Port -LocalFile "$temp/$bundle.tgz" -RemoteFile "/tmp/$bundle.tgz" -TimeoutSeconds 190 *>&1 | Tee-Object "$raw/upload.log"
$stage="set -e; cd /tmp; test ! -e $target; tar xzf $bundle.tgz; cd $target; sha256sum -c SHA256SUMS; chmod +x asr-sherpa-hybrid mic-live-stream p6-002-projection-numeric; sh -n run_p6_002_hybrid_comparison.sh; modinfo -F vermagic asr_projection_exec.ko"
& $uart -Action Run -Port $Port -RemoteCommand $stage -TimeoutSeconds 25 *>&1 | Tee-Object "$raw/stage.log"
$numeric=@'
set -e; cd @TARGET@; test ! -e /dev/asr-projection-exec; grep -qx operating /sys/class/fpga_manager/fpga0/state; grep -qx applied /sys/kernel/config/device-tree/overlays/asr-projection-joint/status; printf '%s  %s\n' f616a2b52135d875be356db1a5cf1928319753c403fb689971910a10bd1b26ce /lib/firmware/asr/asr-navigator-joint-probe.bin | sha256sum -c; printf '%s  %s\n' 7b4e0a0ad7f684c224a76491d2f99d2a689c3b489a4c46866f69e96875c1a963 /lib/firmware/asr/p4_005_projection_full_replay_v1.bin | sha256sum -c; read -r old_printk rest </proc/sys/kernel/printk; trap 'dmesg -n "$old_printk"' EXIT; dmesg -n 4; insmod asr_projection_exec.ko; test -c /dev/asr-projection-exec; ./p6-002-projection-numeric /lib/firmware/asr/p4_005_projection_full_replay_v1.bin; rmmod asr_projection_exec; test ! -e /dev/asr-projection-exec; echo PASS_NUMERIC_GATES_AND_UNLOAD
'@
& $uart -Action Run -Port $Port -RemoteCommand ($numeric.Trim().Replace('@TARGET@',$target)) -TimeoutSeconds 90 *>&1 | Tee-Object "$raw/numeric.log"
$passed=$true
try {
    $profileEnv = if ($ProfileProjection) { 'ASR_PROFILE_PROJECTION=1 ' } else { '' }
    & $uart -Action Run -Port $Port -RemoteCommand "${profileEnv}sh $target/run_p6_002_hybrid_comparison.sh $out $Threads" -TimeoutSeconds 400 *>&1 | Tee-Object "$raw/target.log"
} catch {
    $passed=$false
    $_ | Out-String | Add-Content "$raw/target.log"
}
& $uart -Action Run -Port $Port -RemoteCommand "set -e; cd $out; tar czf $out.tgz .; wc -c $out.tgz" -TimeoutSeconds 30 *>&1 | Tee-Object "$raw/archive.log"
& $uart -Action Receive -Port $Port -RemoteFile "$out.tgz" -LocalFile "$raw/target-evidence.tgz" -TimeoutSeconds 180 *>&1 | Tee-Object "$raw/download.log"
New-Item -ItemType Directory "$raw/target" | Out-Null
tar.exe -xzf "$raw/target-evidence.tgz" -C "$raw/target"
if (!$passed -or $LASTEXITCODE) { exit 1 }
$env:PYTHONIOENCODING='utf-8'
$checker = if ($ProfileProjection) { 'check_p6_002_hybrid_profile.py' } else { 'check_p6_002_hybrid_comparison.py' }
python "tests/dma/board/$checker" "$raw/target" | Tee-Object "$raw/comparison.json"
exit $LASTEXITCODE
