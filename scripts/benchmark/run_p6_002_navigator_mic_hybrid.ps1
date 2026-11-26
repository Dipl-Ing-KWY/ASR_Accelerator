param(
    [Parameter(Mandatory)][ValidateSet('short','live')][string]$Mode,
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9_]+$')][string]$RunId,
    [Parameter(Mandatory)][ValidatePattern('^/tmp/[a-z0-9_]+$')][string]$TargetBundle,
    [Parameter(Mandatory)][string]$EvidenceDirectory,
    [string]$StimulusWav = 'artifacts/deploy/20261122-p1-003/p1-003-smoke/0.wav',
    [string]$Port = 'COM3',
    [ValidateSet(8,16)][int]$ArraySide = 8
)

$ErrorActionPreference = 'Stop'
$uart = Join-Path $PSScriptRoot p1_004_board_uart.ps1
$target = "/tmp/$RunId"
$raw = (New-Item -ItemType Directory -Path $EvidenceDirectory).FullName
$player = $null
$started = $false
$stopped = $false
$passed = $true

try {
    if ($Mode -eq 'live') {
        $wavPath = (Resolve-Path -LiteralPath $StimulusWav).Path
        $player = [System.Media.SoundPlayer]::new($wavPath)
        $player.Load()
        "sha256=$((Get-FileHash -LiteralPath $wavPath).Hash.ToLowerInvariant()) path=$wavPath" |
            Set-Content "$raw/stimulus.log" -Encoding utf8
    }
    & $uart -Action Run -Port $Port -TimeoutSeconds 240 `
        -RemoteCommand "sh $TargetBundle/run_p6_002_mic_hybrid.sh $Mode $target $ArraySide" *>&1 |
        ForEach-Object {
            $line = [string]$_
            if ($player -and $line -match '^ASR_STIMULUS_START(?:\s|$)' -and !$started) {
                $player.PlayLooping()
                $started = $true
                "host_start_utc=$([DateTime]::UtcNow.ToString('o')) board_cue=$line" |
                    Add-Content "$raw/stimulus.log" -Encoding utf8
            }
            if ($player -and $line -match '^ASR_STIMULUS_STOP(?:\s|$)' -and $started -and !$stopped) {
                $player.Stop()
                $stopped = $true
                "host_stop_utc=$([DateTime]::UtcNow.ToString('o')) board_cue=$line" |
                    Add-Content "$raw/stimulus.log" -Encoding utf8
            }
            $line
        } | Tee-Object "$raw/board.log"
} catch {
    $passed = $false
    $_ | Out-String | Add-Content "$raw/board.log"
} finally {
    if ($player) {
        $player.Stop()
        $player.Dispose()
    }
}

& $uart -Action Run -Port $Port -TimeoutSeconds 45 `
    -RemoteCommand "set -e; cd $target; tar czf $target.tgz .; wc -c $target.tgz" *>&1 |
    Tee-Object "$raw/archive.log"
& $uart -Action Receive -Port $Port -TimeoutSeconds 480 `
    -RemoteFile "$target.tgz" -LocalFile "$raw/target.tgz" *>&1 |
    Tee-Object "$raw/download.log"
New-Item -ItemType Directory "$raw/target" | Out-Null
tar.exe -xzf "$raw/target.tgz" -C "$raw/target"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
if (!$passed -or ($Mode -eq 'live' -and (!$started -or !$stopped))) {
    throw "Capture or speaker cue failed. Inspect $raw."
}
