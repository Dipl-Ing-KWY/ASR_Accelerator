param([Parameter(Mandatory)][ValidatePattern('^[a-z0-9][a-z0-9-]{0,40}$')][string]$RunId)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$repo = (Resolve-Path "$PSScriptRoot/../..").Path
$vbox = 'D:/VirtualBox/VBoxManage.exe'
$vm = 'Navigator-PetaLinux-2025.2'
$keys = 'D:/Github_Project/ASR_Accelerator/build/board/navigator_linux_vm'
$peer = 'ubuntu@127.0.0.1'
$guest = "/home/ubuntu/asr-resource-observer-$RunId"
$ssh = @('-i', "$keys/guest_ssh", '-o', "UserKnownHostsFile=$keys/known_hosts",
         '-o', 'StrictHostKeyChecking=yes', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=5',
         '-o', 'ServerAliveInterval=5', '-o', 'ServerAliveCountMax=2')

function Read-Vm {
    $info = & $vbox showvminfo $vm --machinereadable
    if ($LASTEXITCODE) { throw 'VM query failed' }
    $info
}
function State {
    $line = @(Read-Vm | Where-Object { $_ -match '^VMState="[^"]+"$' })
    if ($line.Count -ne 1) { throw 'VMState unavailable' }
    ($line[0] -split '"')[1]
}

$info = Read-Vm
if ($info -cnotcontains 'VMState="poweroff"' -or
    $info -cnotcontains 'Forwarding(0)="ssh,tcp,127.0.0.1,22422,,22"' -or
    (Get-Process -Name vivado -ErrorAction SilentlyContinue)) {
    throw 'Require the intended powered-off VM, its existing loopback SSH forwarding and no Vivado process'
}
foreach ($file in "$keys/guest_ssh", "$keys/known_hosts") {
    if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw 'Existing private guest SSH setup is unavailable' }
}
$out = (New-Item -ItemType Directory -Path "$repo/build/w0-resource-observer-$RunId").FullName
$archive = "$out/inputs.tar"
$script = 'scripts/build/build_w0_resource_observer.sh'
& tar.exe -cf $archive -C $repo $script tests/dma/board/w0_resource_observer `
    ps/driver/asr_w0_clock.h ps/driver/asr_w0_clock_linux.h
if ($LASTEXITCODE) { throw 'Could not archive observer-only sources' }
$hash = (Get-FileHash -LiteralPath $archive).Hash.ToLowerInvariant()
try {
    & $vbox startvm $vm --type headless
    if ($LASTEXITCODE) { throw 'Guest startup failed' }
    $ready = $false
    for ($i = 0; $i -lt 12; $i++) {
        & ssh.exe -p 22422 @ssh $peer true
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
        Start-Sleep -Seconds 2
    }
    if (!$ready) { throw 'Existing guest is unavailable over pinned loopback SSH' }
    & ssh.exe -p 22422 @ssh $peer "mkdir -- '$guest'"
    if ($LASTEXITCODE) { throw 'Guest scratch already exists or could not be created' }
    & scp.exe -P 22422 @ssh $archive "${peer}:$guest/inputs.tar"
    if ($LASTEXITCODE) { throw 'Observer source staging failed' }
    $command = "set -eu; cd '$guest'; echo '$hash  inputs.tar' | sha256sum -c -; tar -xf inputs.tar; tr -d '\015' < '$script' > observer.sh; timeout 115s bash observer.sh; tar -czf evidence.tar.gz evidence"
    & ssh.exe -p 22422 @ssh $peer $command 2>&1 | Tee-Object -FilePath "$out/guest.log"
    if ($LASTEXITCODE) { throw 'Observer build or exact ABI checks failed; inspect guest.log' }
    & scp.exe -P 22422 @ssh "${peer}:$guest/evidence.tar.gz" "$out/evidence.tar.gz"
    if ($LASTEXITCODE) { throw 'Observer evidence transfer failed' }
} finally {
    $state = State
    if ($state -eq 'running') {
        & $vbox controlvm $vm acpipowerbutton
        if ($LASTEXITCODE) { Write-Warning 'Graceful ACPI request returned an error' }
    }
    for ($i = 0; $i -lt 30 -and $state -ne 'poweroff'; $i++) {
        Start-Sleep -Seconds 3
        $state = State
    }
    [IO.File]::WriteAllText("$out/vm-final-state.txt", "$state`n")
    if ($state -ne 'poweroff') { throw "Graceful shutdown not confirmed ($state)" }
}
