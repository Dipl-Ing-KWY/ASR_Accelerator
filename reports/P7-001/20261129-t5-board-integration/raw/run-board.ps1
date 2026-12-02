param([string] $Package='build/t5-navigator-board-pair', [int] $Run=1, [switch] $UsePrestage, [switch] $ResumeVerifiedStage, [ValidateRange(0,99)][int] $AssetRun=0)
$ErrorActionPreference='Stop'
if($Run -lt 1 -or $Run -gt 99){throw 'Choose a fresh run number between 1 and 99.'}
if($AssetRun -and !$ResumeVerifiedStage){throw 'Asset reuse requires a verified existing stage.'}
if(!$AssetRun){$AssetRun=$Run}
if($UsePrestage -and $AssetRun -ne 1){throw 'The verified ARM prestage is reserved for asset stage 01.'}
$number='{0:00}' -f $Run
$uart='scripts/benchmark/p1_004_board_uart.ps1'
$report=Split-Path -Parent $PSCommandPath
$stage="/tmp/t5-board-run-$('{0:00}' -f $AssetRun)"
$remotePackage="/tmp/t5-delta-$number.tgz"
$remoteEvidence="/tmp/t5-ab-evidence-$number.tgz"
$destination="$report/t5-ab-evidence-$number.tgz"
$campaign="/tmp/t5-ab-$number"
$baseline='/tmp/t3-board-run-01/t3-navigator-board-pair'
if(!$UsePrestage){
    $leaf=Split-Path -Leaf $Package
    if($leaf -notmatch '^[A-Za-z0-9_-]+$'){throw 'Invalid package name for UART extraction.'}
}else{
    $leaf=''
}
if(!$ResumeVerifiedStage){
    $archive="$Package.tgz"
    if($UsePrestage){
        $archive="$Package-bit-delta.tgz"
        & tar.exe -czf $archive -C $Package panel16.bin asr_projection_full_replay.ko manifest.json SHA256SUMS run_t5_navigator_board_pair.sh run_p6_002_full_projection.sh
        if($LASTEXITCODE){exit $LASTEXITCODE}
    }
    & $uart -Action Send -LocalFile $archive -RemoteFile $remotePackage -TimeoutSeconds 500 |
        Tee-Object "$report/upload-$number.log"
    $unpack="set -e; mkdir $stage"
    if($UsePrestage){$unpack+="; tar -xzf /tmp/t5-arm-prestage-01.tgz -C $stage"}
    $unpack+="; tar -xzf $remotePackage -C $stage"
    & $uart -Action Run -TimeoutSeconds 30 -RemoteCommand $unpack
}
if($leaf){$stage+="/$leaf"}
$manifestHash=(Get-FileHash -LiteralPath "$Package/manifest.json").Hash.ToLowerInvariant()
$verifyStage='set -e; cd {0}; printf "%s  manifest.json\n" {1} | sha256sum -c -; sha256sum -c SHA256SUMS' -f $stage,$manifestHash
& $uart -Action Run -TimeoutSeconds 30 -RemoteCommand $verifyStage -PassThru |
    Tee-Object "$report/unpack-$number.log"
$campaignCommand='cd {0}; rc=0; sh ./run_t5_navigator_board_pair.sh {1} --run-t5-board-pair {2} || rc=$?; echo CAMPAIGN_EXIT=$rc; if test -d {1}; then tar -czf {3} -C /tmp {4} && sha256sum {3}; fi' -f `
    $stage,$campaign,$baseline,$remoteEvidence,("t5-ab-"+$number)
$messages=& $uart -Action Run -RemoteCommand $campaignCommand -TimeoutSeconds 300 -PassThru
$messages | Set-Content "$report/campaign-$number.log" -Encoding utf8
if(-not ($messages -match ('^[a-f0-9]{64}  '+[regex]::Escape($remoteEvidence)+'$'))){
    throw "No evidence archive was reported. See campaign-$number.log."
}
$expected=($messages -match ('^[a-f0-9]{64}  '+[regex]::Escape($remoteEvidence)+'$'))[0].Split(' ')[0]
& $uart -Action Receive -RemoteFile $remoteEvidence -LocalFile $destination -TimeoutSeconds 180 |
    Tee-Object "$report/download-$number.log"
if((Get-FileHash $destination).Hash -ne $expected){throw 'Received evidence SHA-256 mismatch.'}
& tar.exe -xzf $destination -C $report
if($LASTEXITCODE){exit $LASTEXITCODE}
$messages | Where-Object { $_ -match 'CAMPAIGN_EXIT=' }
if('CAMPAIGN_EXIT=0' -notin $messages){exit 1}
