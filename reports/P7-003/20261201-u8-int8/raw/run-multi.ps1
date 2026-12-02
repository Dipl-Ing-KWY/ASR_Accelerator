param([string]$Port='COM6')
$ErrorActionPreference='Stop'
$uart='scripts/benchmark/p1_004_board_uart.ps1'
$report=$PSScriptRoot
& $uart -Action Send -Port $Port -LocalFile "$report/u8-input-kit.tgz" -RemoteFile '/tmp/u8-input-kit.tgz' -TimeoutSeconds 500 | Tee-Object "$report/kit-upload.log"
if(!$?){exit 1}
& $uart -Action Send -Port $Port -LocalFile "$report/run-multi.sh" -RemoteFile '/tmp/run-u8-multi.sh' -TimeoutSeconds 45 | Tee-Object "$report/runner-upload.log"
if(!$?){exit 1}
$prep='set -e; mkdir /tmp/u8-input-kit; tar -xzf /tmp/u8-input-kit.tgz -C /tmp/u8-input-kit; cd /tmp/u8-input-kit; printf "%s  %s\n" 60af6f29524bc20db09d4121279b39aaccba6dd75ebb71668826c603f121a557 0.pcm.gz 3da974fec51c44083ece5c28b39d22e476265e635d398944e08be402826c11a3 1.pcm.gz | sha256sum -c -; gzip -dc 0.pcm.gz > /tmp/u8-clip0.pcm; gzip -dc 1.pcm.gz > /tmp/u8-clip1.pcm; mv asr-u2-bench-threads /tmp/asr-u2-bench-threads; sh -n /tmp/run-u8-multi.sh'
& $uart -Action Run -Port $Port -RemoteCommand $prep -PassThru -TimeoutSeconds 60 | Tee-Object "$report/board-preflight.log"
if(!$?){exit 1}
$archive='/tmp/u8-int8-multi-01.tgz'
$cmd='rc=0; sh /tmp/run-u8-multi.sh /tmp/u6-int8-live-kit /tmp/u8-int8-multi-01 || rc=$?; echo CAMPAIGN_EXIT=$rc; if test -d /tmp/u8-int8-multi-01; then tar -czf /tmp/u8-int8-multi-01.tgz -C /tmp u8-int8-multi-01 && sha256sum /tmp/u8-int8-multi-01.tgz; fi'
$messages=& $uart -Action Run -Port $Port -RemoteCommand $cmd -PassThru -TimeoutSeconds 1250 | Tee-Object "$report/board-console.log"
$hash=$messages | Where-Object { $_ -match '^[0-9a-f]{64}  /tmp/u8-int8-multi-01.tgz$' } | Select-Object -First 1
if(!$hash){throw 'Evidence archive missing'}
$local="$report/u8-int8-multi-01.tgz"
& $uart -Action Receive -Port $Port -RemoteFile $archive -LocalFile $local -TimeoutSeconds 300 | Tee-Object "$report/board-download.log"
if((Get-FileHash $local).Hash -ne $hash.Split(' ')[0]){throw 'Archive SHA-256 differs'}
tar.exe -xzf $local -C $report
$messages | Where-Object { $_ -match '^CAMPAIGN_EXIT=' }
if ('CAMPAIGN_EXIT=0' -notin $messages) { exit 1 }
