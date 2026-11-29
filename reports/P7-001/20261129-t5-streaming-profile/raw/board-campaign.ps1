param([Parameter(Mandatory)][string] $ArmRun, [ValidateRange(1,99)][int] $Number=1, [switch] $UseStagedKit, [string] $MatchedT3ArmRun)
$ErrorActionPreference='Stop'
$report=$PSScriptRoot
$run='t5-stream-profile-' + ('{0:00}' -f $Number)
$uart='scripts/benchmark/p1_004_board_uart.ps1'
$target='/tmp/t5-stream-profile-kit'
if(!$UseStagedKit){
    $directory="build/$run-kit-delta"
    $null=New-Item -ItemType Directory -Path $directory
    if($MatchedT3ArmRun){
        if((Get-FileHash "build/arm/$MatchedT3ArmRun/mic-live-stream").Hash -ne
           (Get-FileHash "build/arm/$ArmRun/mic-live-stream").Hash){throw 'Matched stream adapters differ'}
        Copy-Item "build/arm/$MatchedT3ArmRun/asr-sherpa-hybrid" "$directory/asr-t3"
        Copy-Item build/t5-stream-assets/exec-t3-matched.ko "$directory/exec-t3.ko"
        $staged=Get-Content "$report/board-kit-t5-stream-profile-01.sha256" |
            Where-Object {$_ -match '  (asr-t5|exec-t5\.ko|mic-live-stream|run\.sh)$'}
        $names=@('asr-t3','exec-t3.ko')
    }else{
        Copy-Item "build/arm/$ArmRun/asr-sherpa-hybrid" "$directory/asr-t5"
        Copy-Item build/t5-arm-guard-log-controlled/asr_projection_exec.ko "$directory/exec-t5.ko"
        Copy-Item "$report/run-stream-profile.sh" "$directory/run.sh"
        $staged=Get-Content build/t5-stream-staged/SHA256SUMS.stage |
            Where-Object {$_ -match '  (asr-t3|exec-t3\.ko|mic-live-stream)$'}
        $names=@('asr-t5','exec-t5.ko','run.sh')
    }
    $updated=foreach($name in $names){
        '{0}  {1}' -f ((Get-FileHash "$directory/$name").Hash.ToLowerInvariant()),$name
    }
    if($staged.Count -ne (6-$names.Count)){throw 'Incomplete staged kit identities'}
    [IO.File]::WriteAllText((Join-Path (Get-Location) "$directory/SHA256SUMS"),(($staged+$updated) -join "`n")+"`n")
    Copy-Item "$directory/SHA256SUMS" "$report/board-kit-$run.sha256"
    tar.exe -czf "$directory.tgz" -C $directory .
    if($LASTEXITCODE){exit $LASTEXITCODE}
    & $uart -Action Send -LocalFile "$directory.tgz" -RemoteFile "/tmp/$run-kit.tgz" -TimeoutSeconds 260 |
        Set-Content "$report/$run-upload.log" -Encoding utf8
    $unpack="set -e; cd $target; tar -xzf /tmp/$run-kit.tgz; sha256sum -c SHA256SUMS; chmod u+x asr-t3 asr-t5"
    & $uart -Action Run -RemoteCommand $unpack -PassThru -TimeoutSeconds 30 |
        Set-Content "$report/$run-kit.log" -Encoding utf8
}
$command='cd {0}; rc=0; sh ./run.sh /tmp/{1} --profile-streaming /tmp/t3-board-run-01/t3-navigator-board-pair || rc=$?; echo CAMPAIGN_EXIT=$rc; if test -d /tmp/{1}; then tar -czf /tmp/{1}.tgz -C /tmp {1} && sha256sum /tmp/{1}.tgz; fi' -f $target,$run
$lines=& $uart -Action Run -RemoteCommand $command -PassThru -TimeoutSeconds 340
$lines | Set-Content "$report/$run-console.log" -Encoding utf8
if(-not ($lines -match ('^[a-f0-9]{64}  /tmp/' + [regex]::Escape("$run.tgz") + '$'))){throw 'Missing UART evidence archive'}
& $uart -Action Receive -RemoteFile "/tmp/$run.tgz" -LocalFile "$report/$run.tgz" -TimeoutSeconds 170 |
    Set-Content "$report/$run-download.log" -Encoding utf8
tar.exe -xzf "$report/$run.tgz" -C $report
if($LASTEXITCODE){exit $LASTEXITCODE}
if('CAMPAIGN_EXIT=0' -notin $lines){exit 1}
