param(
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9][a-z0-9-]{0,40}$')][string]$RunId,
    [switch]$RamReview,
    [string]$ReviewDtb = 'build/w0-ram-board-preflight/linux-review/disabled-review.dtb',
    [string]$RamInitElf = 'build/w0-ram-linux-candidate/init.arm',
    [string]$VBox = 'D:/VirtualBox/VBoxManage.exe',
    [string]$SSHDirectory = 'D:/Github_Project/ASR_Accelerator/build/board/navigator_linux_vm'
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$repo = (Resolve-Path "$PSScriptRoot/../..").Path
$vm = 'Navigator-PetaLinux-2025.2'
$remote = 'ubuntu@127.0.0.1'
$guest = "/home/ubuntu/asr-ffn3-builtin-$RunId"
$kernelProject = '/home/ubuntu/navigator-sd-firstboot-r2/navigator-linux'
$kernelSource = "$kernelProject/build/tmp/work-shared/zynq-generic-7z020/kernel-source"
$sdk = "$kernelProject/build/tmp/work/zynq_generic_7z020-amd-linux-gnueabi/linux-xlnx/6.12.40+git+v2025.2/recipe-sysroot-native/usr/bin/arm-amd-linux-gnueabi/arm-amd-linux-gnueabi-"
$cfg = 'reports/P7-001/20261202-v05-03-kbuild/raw/navigator-kernel.config.gz'
$runner = 'scripts/build/build_w0_ffn3_builtin_review.sh'
$sshOptions = @('-i', "$SSHDirectory/guest_ssh", '-o', "UserKnownHostsFile=$SSHDirectory/known_hosts",
    '-o', 'StrictHostKeyChecking=yes', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=5')

function Get-BuildVMState {
    $current = & $VBox showvminfo $vm --machinereadable
    if ($LASTEXITCODE) { throw 'Could not query PetaLinux VM state' }
    $state = $current | Select-String '^VMState="([^"]+)"$'
    if ($null -eq $state) { throw 'Missing PetaLinux VM state' }
    $state.Matches[0].Groups[1].Value
}

if ((Get-BuildVMState) -ne 'poweroff') { throw 'Existing VM is in use or is not powered off' }
if (Get-Process -Name vivado -ErrorAction SilentlyContinue) { throw 'Wait for Vivado to exit' }
$out = (New-Item -ItemType Directory -Path "$repo/build/ffn3-builtin-$RunId").FullName
$payload = "$out/inputs.tar"
$inputPaths = @($runner, $cfg, 'ps/driver', 'ps/include')
$reviewDtbRelative = $null
if ($RamReview) {
    $ramInitPath = (Resolve-Path -LiteralPath (Join-Path $repo $RamInitElf)).Path
    $reviewDtbPath = (Resolve-Path -LiteralPath (Join-Path $repo $ReviewDtb)).Path
    $repoPrefix = $repo.TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
    if (-not $reviewDtbPath.StartsWith($repoPrefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Review DTB must be inside this isolated checkout'
    }
    $reviewDtbHash = (Get-FileHash -LiteralPath $reviewDtbPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($reviewDtbHash -ne 'cf909cc3e8f153fd7750df76b3f6e9158ae28260d638b6fa28d87a903fa0511a') {
        throw "Unexpected review DTB hash: $reviewDtbHash"
    }
    $reviewDtbRelative = [IO.Path]::GetRelativePath($repo, $reviewDtbPath).Replace('\', '/')
    $inputPaths += $reviewDtbRelative
}
& tar.exe -cf $payload -C $repo @inputPaths
if ($LASTEXITCODE) { throw 'Could not archive scoped review inputs' }
& git.exe -C $repo rev-parse HEAD | Set-Content -LiteralPath "$out/source-base.txt"
Get-FileHash -LiteralPath $payload | Select-Object -ExpandProperty Hash |
    Set-Content -LiteralPath "$out/payload.sha256"

& $VBox startvm $vm --type headless
if ($LASTEXITCODE) { throw 'PetaLinux VM startup failed' }

try {
    $sshReady = $false
    for ($i = 0; $i -lt 24; $i++) {
        & ssh.exe -p 22422 @sshOptions $remote true
        if ($LASTEXITCODE -eq 0) { $sshReady = $true; break }
        Start-Sleep -Seconds 5
    }
    if (-not $sshReady) { throw 'Loopback PetaLinux SSH was unavailable' }
    & ssh.exe -p 22422 @sshOptions $remote "mkdir -- '$guest'"
    if ($LASTEXITCODE) { throw 'Cannot create private guest build directory' }
    & scp.exe -P 22422 @sshOptions $payload "$($remote):$guest/inputs.tar"
    if ($LASTEXITCODE) { throw 'Cannot stage private guest build inputs' }

    $choosePrepared = @'
while read -r hash path; do
    prepared=$(dirname -- "$path")
    if [ "$hash" = 5ecd00489905f2c56a59cfa9ed4ee1b97ee5928b157de9a6d3b9be1e45b4ee96 ] &&
       [ -f "$prepared/include/generated/autoconf.h" ] &&
       [ -f "$prepared/.config" ] &&
       [ "$(sha256sum "$prepared/.config" | cut -d ' ' -f1)" = 486ed2baa718eca6aa3ed18e50c7ec1fbe84956615f3b6592d55ad5429bd9486 ] &&
       [ -z "$(find "$prepared" -mindepth 1 -type l ! -path "$prepared/source" -print -quit)" ]; then
        export ASR_W0_PREPARED="$prepared"
        break
    fi
done < prepared-candidates.txt
printf 'Prepared input: %s\n' "${ASR_W0_PREPARED:-none matching}"
'@
    $build = "set -eu; cd '$guest'; " +
        "sha256sum inputs.tar; mkdir inputs; tar -xf inputs.tar -C inputs; " +
        "sed -i 's/\r$//' 'inputs/$runner'; " +
        "find '$kernelProject/build/tmp/work/zynq_generic_7z020-amd-linux-gnueabi/linux-xlnx' " +
        "'$kernelProject/build/tmp/work-shared/zynq-generic-7z020' " +
        "-maxdepth 7 -type f -name Module.symvers -exec sha256sum {} + > prepared-candidates.txt; " +
        "cat prepared-candidates.txt; " + ($choosePrepared -replace "`r", '') + "`n" +
        "bash 'inputs/$runner' --kernel-git '$kernelSource' --config-gz 'inputs/$cfg' " +
        "--repo-root inputs --output review --cross-compile '$sdk' --jobs 2"
    if ($RamReview) {
        $build += " --ram-review --review-dtb 'inputs/$reviewDtbRelative'"
    }
    & ssh.exe -p 22422 @sshOptions $remote $build 2>&1 |
        Tee-Object -FilePath "$out/build.log"
    $buildStatus = $LASTEXITCODE
    & ssh.exe -p 22422 @sshOptions $remote "cd '$guest/review' && tar -czf '$guest/evidence.tar.gz' evidence"
    if ($LASTEXITCODE -eq 0) {
        & scp.exe -P 22422 @sshOptions "$($remote):$guest/evidence.tar.gz" "$out/evidence.tar.gz"
        if ($LASTEXITCODE) { throw 'Could not export guest evidence' }
        Get-FileHash -LiteralPath "$out/evidence.tar.gz" | Select-Object -ExpandProperty Hash |
            Set-Content -LiteralPath "$out/evidence-archive.sha256"
    }
    if ($buildStatus) { throw "Guest build failed with exit $buildStatus" }
    if (-not (Test-Path -LiteralPath "$out/evidence.tar.gz")) { throw 'Missing guest evidence archive' }
    if ($RamReview) {
        # Use the U-Boot tools already installed on this same local VM, then
        # allow the existing finally block to request graceful shutdown.
        & tar.exe -xf "$out/evidence.tar.gz" -C $out
        if ($LASTEXITCODE) { throw 'Could not extract kernel evidence' }
        $zsha = (Select-String '^zImage_sha256=([0-9a-f]{64})$' "$out/evidence/ram-review-artifacts.txt").Matches[0].Groups[1].Value
        $ub = Join-Path $repo '../target-linux-evidence/uboot-nomedia-check-03'
        $fit = "$out/fit-review"
        & python -B "$repo/scripts/verification/stage_w0_ram_linux_fit.py" --kernel "$out/evidence/zImage" `
            --kernel-sha256 $zsha --dtb "$out/evidence/disabled-review.dtb" `
            --reference "$repo/../target-linux-evidence/effective-maintenance.dtb" --init $ramInitPath `
            --uboot "$ub/evidence.tar.gz" --uboot-inputs "$ub/inputs" --output $fit
        if ($LASTEXITCODE) { throw 'Review FIT staging failed' }
        & scp.exe -P 22422 @sshOptions "$fit/review.itb" "$($remote):$guest/review.itb"
        if ($LASTEXITCODE) { throw 'Could not stage FIT for independent U-Boot tool verification' }
        $verify = "set -eu; cd '$guest'; dumpimage -l review.itb; " +
            'for n in 0 1 2; do dumpimage -T flat_dt -p "$n" -o "fit-payload-$n" review.itb >/dev/null; done; ' +
            'sha256sum review.itb fit-payload-0 fit-payload-1 fit-payload-2'
        $receipt = & ssh.exe -p 22422 @sshOptions $remote $verify
        if ($LASTEXITCODE) { throw 'Independent U-Boot FIT inspection failed' }
        $receipt | Set-Content -LiteralPath "$out/fit-dumpimage.log"
        $files = @('review.itb', 'kernel.payload', 'ramdisk.payload', 'fdt.payload')
        $labels = @('review.itb', 'fit-payload-0', 'fit-payload-1', 'fit-payload-2')
        for ($i = 0; $i -lt $files.Count; $i++) {
            $sha = (Get-FileHash -LiteralPath "$fit/$($files[$i])" -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($receipt -cnotcontains "$sha  $($labels[$i])") {
                throw "Independent FIT extraction hash mismatch for $($files[$i])"
            }
        }
        'PASS review FIT and three extracted payload hashes' | Tee-Object -FilePath "$out/fit-verified.txt"
    }
}
finally {
    if ((Get-BuildVMState) -eq 'running') {
        & $VBox controlvm $vm acpipowerbutton
        if ($LASTEXITCODE) { Write-Warning 'Could not request graceful guest ACPI shutdown' }
    }
    for ($i = 0; $i -lt 24; $i++) {
        $state = Get-BuildVMState
        if ($state -eq 'poweroff') { break }
        Start-Sleep -Seconds 5
    }
    $state = Get-BuildVMState
    $state | Set-Content -LiteralPath "$out/vm-final-state.txt"
    if ($state -ne 'poweroff') { throw "Guest did not power off gracefully ($state)" }
}
