param(
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9-]+$')][string]$RunId,
    [string]$HalTable,
    [string]$ShapeTable,
    [string]$PointwiseModels,
    [string]$Btt19Profile
)
$ErrorActionPreference='Stop'
$out="build/arm/$RunId"
$vm='build/board/navigator_linux_vm'
$key=@('-i',"$vm/guest_ssh",'-o',"UserKnownHostsFile=$vm/known_hosts",'-o','StrictHostKeyChecking=yes','-o','BatchMode=yes','-o','ConnectTimeout=8')
$remote='ubuntu@127.0.0.1'
$inputs=@(
    'ps/app/runtime/sherpa_file_main.cc',
    'ps/app/runtime/sherpa_adapter.cc',
    'ps/app/runtime/sherpa_adapter.h',
    'ps/app/audio/mic_live_cpu_only.cc',
    'ps/pl_hal/linux_projection_backend.cc',
    'ps/pl_hal/linux_projection_backend.h',
    'ps/pl_hal/host_projection_backend.cc',
    'ps/pl_hal/job_planner.cc',
    'ps/pl_hal/job_planner.h',
    'ps/ort_custom_op/fixed_projection_op.cc',
    'ps/ort_custom_op/fixed_projection_op.h',
    'ps/ort_custom_op/fixed_projection_sha256.h',
    'ps/include/asr_projection_exec_uapi.h',
    'ps/include/asr_fixed_projection_backend.h',
    'ps/include/asr_warm_ipc.h'
)
if (!$HalTable) {
    $inputs += 'tests/dma/board/p6_002_projection_exec_numeric.c',
        'build/board/p4_005_projection_20261125/full-replay-module/asr_projection_full_replay_vectors_generated.h'
}
foreach ($path in $inputs) { if (!(Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing $path" } }
if ($HalTable -and !(Test-Path -LiteralPath $HalTable -PathType Leaf)) { throw "Missing $HalTable" }
if (!$ShapeTable) { $ShapeTable='build/host/m4_sherpa_fixed_win02/generated/fixed_projection_op_shapes.inc' }
if (!(Test-Path -LiteralPath $ShapeTable -PathType Leaf)) { throw "Missing $ShapeTable" }
if ($PointwiseModels -and (!$HalTable -or !(Test-Path -LiteralPath $PointwiseModels -PathType Leaf))) {
    throw 'Pointwise runtime requires a generated HAL table and model identities'
}
if ($Btt19Profile) {
    if (!$HalTable -or $PointwiseModels) {
        throw 'BTT19 requires a T5 HAL table and excludes the Conv1 profile'
    }
    $btt19Header = Join-Path $Btt19Profile 'asr_btt19_groups_generated.h'
    $groupProfile = Join-Path $Btt19Profile 'group_profile.json'
    $btt19Manifest = Join-Path $Btt19Profile 'manifest.json'
    $profileIdentity = Get-Content -LiteralPath $btt19Manifest -Raw | ConvertFrom-Json
    if ($profileIdentity.deployable -ne $false -or
        $profileIdentity.group_profile_sha256 -ne (Get-FileHash -LiteralPath $groupProfile).Hash.ToLowerInvariant() -or
        $profileIdentity.generated.'asr_btt19_groups_generated.h' -ne (Get-FileHash -LiteralPath $btt19Header).Hash.ToLowerInvariant()) {
        throw 'BTT19 generated HAL inputs differ from their candidate manifest'
    }
    $inputs += $btt19Header,'tests/dma/board/p7_002_btt19_numeric.c'
}
New-Item -ItemType Directory $out | Out-Null
$guest="/home/ubuntu/p3-002-work/$RunId"
& ssh.exe -p 22422 @key $remote "mkdir $guest"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& scp.exe -P 22422 @key @inputs "${remote}:$guest/"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
if ($HalTable) {
    & scp.exe -P 22422 @key $HalTable "${remote}:$guest/hal_projection_tables.inc"
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
& scp.exe -P 22422 @key $ShapeTable "${remote}:$guest/fixed_projection_op_shapes.inc"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
if ($PointwiseModels) {
    & scp.exe -P 22422 @key $PointwiseModels "${remote}:$guest/pointwise_conv1_models.inc"
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
$build=@'
set -eux
root="$HOME/p3-002-work"
base="$root/m4-sherpa-fixed-guest01"
p="$root/mic-live-ps01"
out="$root/@RUN@"
cxx="$p/arm-cxx"
lib="$base/obj/lib"
ort="$base/sdk/onnxruntime-linux-arm-1.24.4/lib/libonnxruntime.so"
json="$base/build/host/p1_arm/obj/_deps/json-src/include"
audio="$p/ps/app/audio"
third="$p/third_party/src/sherpa_resample_5572246"
cd "$out"
table="$base/build/host/m4_sherpa_fixed_win02/generated/hal_projection_tables.inc"
if [ -f hal_projection_tables.inc ]; then table=hal_projection_tables.inc; fi
pointwise=
if [ -f pointwise_conv1_models.inc ]; then
    sha256sum pointwise_conv1_models.inc
    pointwise=-DASR_POINTWISE_CONV1
fi
btt19=
if [ -f asr_btt19_groups_generated.h ]; then
    btt19=-DASR_BTT19_GROUP_EXEC
fi
sha256sum *.cc *.h "$lib/"*.a "$ort" "$table"
defs=$(grep -A5 -F 'sherpa_adapter.cc.o:' "$base/obj/build.ninja" | sed -n 's/^  DEFINES = //p')
includes=$(grep -A5 -F 'sherpa_adapter.cc.o:' "$base/obj/build.ninja" | sed -n 's/^  INCLUDES = //p')
"$cxx" -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -O1 -DNDEBUG -std=c++17 $defs $includes -c sherpa_adapter.cc -o sherpa_adapter.o
op_defs=$(grep -A8 -F 'fixed_projection_op.cc.o:' "$base/obj/build.ninja" | sed -n 's/^  DEFINES = //p')
op_flags=$(grep -A8 -F 'fixed_projection_op.cc.o:' "$base/obj/build.ninja" | sed -n 's/^  FLAGS = //p')
op_includes=$(grep -A8 -F 'fixed_projection_op.cc.o:' "$base/obj/build.ninja" | sed -n 's/^  INCLUDES = //p')
test -n "$op_flags" && test -n "$op_includes"
"$cxx" -std=c++17 $pointwise $op_defs $op_flags $op_includes -c fixed_projection_op.cc -o fixed_projection_op.o
"$cxx" -std=c++17 $pointwise $op_defs $op_flags $op_includes -c job_planner.cc -o job_planner.o
"$cxx" -std=c++17 $pointwise $op_defs $op_flags $op_includes -c host_projection_backend.cc -o host_projection_backend.o
"$cxx" -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -O2 -DNDEBUG -std=c++17 -Wall -Wextra -Werror \
 $pointwise $btt19 -I "$out" -I "$base/ps/include" -I "$base/ps/pl_hal" -c linux_projection_backend.cc -o linux_projection_backend.o
"$cxx" -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -O1 -DNDEBUG -std=c++17 -DASR_LINUX_PROJECTION_EXEC $pointwise \
 -I "$base/ps/include" -I "$base/ps/app/runtime" -I "$base/ps/app/audio" -I "$base/ps/pl_hal" \
 -isystem "$json" -pthread sherpa_file_main.cc host_projection_backend.o sherpa_adapter.o linux_projection_backend.o fixed_projection_op.o job_planner.o -o asr-sherpa-hybrid \
 "$lib/libasr-sherpa-fixed-decode.a" "$lib/libsherpa-onnx-core.a" "$lib/libkaldi-native-fbank-core.a" \
 "$lib/libkissfft-float.a" "$lib/libkaldi-decoder-core.a" "$lib/libsherpa-onnx-kaldifst-core.a" \
 "$lib/libssentencepiece_core.a" "$ort" -lm "$lib/libsherpa-onnx-fstfar.a" "$lib/libsherpa-onnx-fst.a" -lm -ldl
"$cxx" -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -O2 -DNDEBUG -std=c++17 -Wall -Wextra -Werror -pthread \
 -I "$p/ps/include" -I "$audio" -I "$third" mic_live_cpu_only.cc "$audio/pcm_normalizer.cc" "$audio/stream_resampler.cc" \
 "$third/sherpa-onnx/csrc/resample.cc" -o mic-live-stream
if [ -f p6_002_projection_exec_numeric.c ]; then
    sha256sum p6_002_projection_exec_numeric.c
    "$cxx" -x c -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -O2 -Wall -Wextra -Werror \
        p6_002_projection_exec_numeric.c -o p6-002-projection-numeric
fi
if [ -n "$btt19" ]; then
    sha256sum p7_002_btt19_numeric.c
    "$cxx" -x c -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -O2 -Wall -Wextra -Werror \
        -I "$out" p7_002_btt19_numeric.c -o p7-002-btt19-numeric
fi
file asr-sherpa-hybrid mic-live-stream
sha256sum asr-sherpa-hybrid mic-live-stream
'@
$remoteBuildFile="$out/remote-build.sh"
[System.IO.File]::WriteAllText($remoteBuildFile, (($build -replace "`r`n","`n").Replace('@RUN@',$RunId)), [System.Text.UTF8Encoding]::new($false))
& scp.exe -P 22422 @key $remoteBuildFile "${remote}:$guest/remote-build.sh"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$remoteBuildCommand="bash $guest/remote-build.sh > $guest/build.log 2>&1; echo `$? > $guest/build.rc"
& ssh.exe -p 22422 @key $remote $remoteBuildCommand
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& scp.exe -P 22422 @key "${remote}:$guest/build.log" "$out/build.log"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$buildRc = (& ssh.exe -p 22422 @key $remote "cat $guest/build.rc").Trim()
Get-Content -LiteralPath "$out/build.log"
if ($buildRc -ne '0') { exit 1 }
$outputs=@("${remote}:$guest/asr-sherpa-hybrid", "${remote}:$guest/mic-live-stream")
if (!$HalTable) { $outputs += "${remote}:$guest/p6-002-projection-numeric" }
if ($Btt19Profile) { $outputs += "${remote}:$guest/p7-002-btt19-numeric" }
& scp.exe -P 22422 @key @outputs $out
exit $LASTEXITCODE
