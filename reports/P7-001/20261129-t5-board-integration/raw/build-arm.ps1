param([string] $Output='build/t5-arm', [string] $Vectors='build/t5-full-replay-r2')
$ErrorActionPreference='Stop'
$vm='D:/Github_Project/ASR_Accelerator/build/board/navigator_linux_vm'
$key=@('-i',"$vm/guest_ssh",'-o',"UserKnownHostsFile=$vm/known_hosts",
       '-o','StrictHostKeyChecking=yes','-o','BatchMode=yes','-o','ConnectTimeout=6')
$hostName='ubuntu@127.0.0.1'
$inputFiles=@('scripts/build/build_p4_005_projection_full_replay.sh','scripts/build/build_p6_002_projection_exec.sh',
 'ps/driver/asr_m6_joint_probe.c','ps/driver/asr_projection_full_replay.c','ps/driver/asr_projection_exec.c',
 'ps/include/asr_projection_exec_uapi.h','build/t5-board-profile','build/t5-product-final/control',$Vectors)
if(Test-Path -LiteralPath $Output){throw "Output already exists"}
$dest=(New-Item -ItemType Directory -Path $Output).FullName
$archive="$dest/arm-inputs.tgz"
& tar.exe -czf $archive @inputFiles
if($LASTEXITCODE){exit $LASTEXITCODE}
$guest=(& ssh.exe -p 22422 @key $hostName 'mktemp -d "$HOME/t5-panel-board.XXXXXXXX"').Trim()
if($LASTEXITCODE -or $guest -notmatch '^/home/ubuntu/t5-panel-board\.[A-Za-z0-9]+$'){throw 'Could not allocate build location'}
@{source=(git rev-parse HEAD).Trim();driver_sha256=(Get-FileHash ps/driver/asr_m6_joint_probe.c).Hash;
  archive_sha256=(Get-FileHash $archive).Hash;guest=$guest} | ConvertTo-Json | Set-Content "$dest/identity.json" -Encoding utf8
& scp.exe -P 22422 @key $archive "${hostName}:$guest/inputs.tgz"
if($LASTEXITCODE){exit $LASTEXITCODE}
$build=@'
set -eu
cd @GUEST@
tar -xzf inputs.tgz
base="$HOME/navigator-sd-firstboot-r2/navigator-linux/build/tmp"
src="$base/work-shared/zynq-generic-7z020/kernel-source"
kernel="$base/work/zynq_generic_7z020-amd-linux-gnueabi/linux-xlnx/6.12.40+git+v2025.2"
obj="$kernel/linux-zynq_generic_7z020-standard-build"
export CROSS_COMPILE="$kernel/recipe-sysroot-native/usr/bin/arm-amd-linux-gnueabi/arm-amd-linux-gnueabi-"
"$obj/scripts/dtc/dtc" -@ -I dts -O dtb -o panel16.dtbo build/t5-board-profile/navigator-projection-replay.dtso
bash scripts/build/build_p4_005_projection_full_replay.sh "$src" "$obj" build/t5-product-final/control build/t5-board-profile @VECTORS@ diagnostic
bash scripts/build/build_p6_002_projection_exec.sh "$src" "$obj" build/t5-product-final/control build/t5-board-profile @VECTORS@ executor
sha256sum panel16.dtbo diagnostic/asr_projection_full_replay.ko executor/asr_projection_exec.ko
'@
& ssh.exe -p 22422 @key $hostName ($build.Replace('@GUEST@',$guest).Replace('@VECTORS@',$Vectors).Replace("`r`n","`n")) 2>&1 | Tee-Object "$dest/kbuild.log"
if($LASTEXITCODE){exit $LASTEXITCODE}
& scp.exe -P 22422 @key "${hostName}:$guest/panel16.dtbo" "${hostName}:$guest/diagnostic/asr_projection_full_replay.ko" "${hostName}:$guest/executor/asr_projection_exec.ko" $dest
if($LASTEXITCODE){exit $LASTEXITCODE}
Get-FileHash "$dest/panel16.dtbo","$dest/asr_projection_full_replay.ko","$dest/asr_projection_exec.ko"
