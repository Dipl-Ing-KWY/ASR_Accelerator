param([string]$Port='COM6',[Parameter(Mandatory)][string]$ExtraArchive,[Parameter(Mandatory)][string]$ExtraManifest)
$ErrorActionPreference='Stop'
$uart='scripts/benchmark/p1_004_board_uart.ps1'
$report=$PSScriptRoot
$kit='/tmp/u6-int8-live-kit'
$out='/tmp/u6-int8-live-01'
$archive="$out.tgz"
$extraHash=(Get-FileHash $ExtraManifest).Hash.ToLowerInvariant()
& $uart -Action Send -Port $Port -LocalFile $ExtraArchive -RemoteFile '/tmp/u6-int8-extra-kit.tgz' -TimeoutSeconds 200 |
    Tee-Object "$report/extra-kit-upload.log"
if (!$?) { exit 1 }
$kitHash=(Get-FileHash "$report/live-kit.sha256").Hash.ToLowerInvariant()
& $uart -Action Send -Port $Port -LocalFile "$report/run-u6-live.sh" -RemoteFile '/tmp/run-u6-int8-live.sh' -TimeoutSeconds 45 |
    Tee-Object "$report/live-runner-upload.log"
if (!$?) { exit 1 }
$preflight='set -e; mkdir {0}; tar -xzf /tmp/u6-int8-live-kit.tgz -C {0}; cd {0}; printf "%s  SHA256SUMS\n" {1} | sha256sum -c -; sha256sum -c SHA256SUMS; mkdir extra; tar -xzf /tmp/u6-int8-extra-kit.tgz -C extra; cd extra; printf "%s  SHA256SUMS\n" {2} | sha256sum -c -; sha256sum -c SHA256SUMS; sh -n /tmp/run-u6-int8-live.sh' -f $kit,$kitHash,$extraHash
& $uart -Action Run -Port $Port -RemoteCommand $preflight -PassThru -TimeoutSeconds 45 |
    Tee-Object "$report/live-kit-prestage.log"
if (!$?) { exit 1 }
$command='rc=0; sh /tmp/run-u6-int8-live.sh {0} {1} || rc=$?; echo CAMPAIGN_EXIT=$rc; if test -d {1}; then tar -czf {2} -C /tmp u6-int8-live-01 && sha256sum {2}; fi' -f $kit,$out,$archive
$messages=& $uart -Action Run -Port $Port -RemoteCommand $command -PassThru -TimeoutSeconds 850 |
    Tee-Object "$report/live-campaign-console.log"
$hash = $messages | Where-Object { $_ -match '^[0-9a-f]{64}  /tmp/u6-int8-live-01.tgz$' } | Select-Object -First 1
if (!$hash) { throw 'Board did not produce an evidence archive.' }
$destination="$report/u6-int8-live-01.tgz"
& $uart -Action Receive -Port $Port -RemoteFile $archive -LocalFile $destination -TimeoutSeconds 300 |
    Tee-Object "$report/live-evidence-download.log"
if ((Get-FileHash $destination).Hash -ne $hash.Split(' ')[0]) {
    throw 'Board evidence SHA-256 differs.'
}
tar.exe -xzf $destination -C $report
if ($LASTEXITCODE) { exit 1 }
$messages | Where-Object { $_ -match '^CAMPAIGN_EXIT=' }
if ('CAMPAIGN_EXIT=0' -notin $messages) { exit 1 }
