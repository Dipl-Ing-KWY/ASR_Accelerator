param([Parameter(Mandatory)][ValidatePattern('^[a-z0-9-]+$')][string]$RunId)
$ErrorActionPreference='Stop'
$out="build/arm/$RunId"
$vm='build/board/navigator_linux_vm'
$key=@('-i',"$vm/guest_ssh",'-o',"UserKnownHostsFile=$vm/known_hosts",'-o','StrictHostKeyChecking=yes','-o','BatchMode=yes','-o','ConnectTimeout=8')
$remote='ubuntu@127.0.0.1'
$inputs=@(
    'ps/app/runtime/sherpa_file_main.cc',
    'ps/app/runtime/sherpa_adapter.cc',
    'ps/app/audio/mic_live_cpu_only.cc',
    'ps/pl_hal/linux_projection_backend.cc',
    'ps/pl_hal/linux_projection_backend.h',
    'ps/pl_hal/job_planner.cc',
    'ps/pl_hal/job_planner.h',
    'ps/ort_custom_op/fixed_projection_op.cc',
    'ps/include/asr_projection_exec_uapi.h',
    'tests/dma/board/p6_002_projection_exec_numeric.c',
    'build/board/p4_005_projection_20261125/full-replay-module/asr_projection_full_replay_vectors_generated.h'
)
foreach ($path in $inputs) { if (!(Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing $path" } }
New-Item -ItemType Directory $out | Out-Null
$guest="/home/ubuntu/p3-002-work/$RunId"
& ssh.exe -p 22422 @key $remote "mkdir $guest"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& scp.exe -P 22422 @key @inputs "${remote}:$guest/"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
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
projection="$base/obj/CMakeFiles/asr-sherpa-fixed-decode-replay.dir${base}/ps/pl_hal/host_projection_backend.cc.o"
audio="$p/ps/app/audio"
third="$p/third_party/src/sherpa_resample_5572246"
cd "$out"
sha256sum *.c *.cc *.h "$lib/"*.a "$ort" \
 "$base/build/host/m4_sherpa_fixed_win02/generated/hal_projection_tables.inc"
defs=$(grep -A5 -F 'sherpa_adapter.cc.o:' "$base/obj/build.ninja" | sed -n 's/^  DEFINES = //p')
includes=$(grep -A5 -F 'sherpa_adapter.cc.o:' "$base/obj/build.ninja" | sed -n 's/^  INCLUDES = //p')
"$cxx" -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -O1 -DNDEBUG -std=c++17 $defs $includes -c sherpa_adapter.cc -o sherpa_adapter.o
op_defs=$(grep -A8 -F 'fixed_projection_op.cc.o:' "$base/obj/build.ninja" | sed -n 's/^  DEFINES = //p')
op_flags=$(grep -A8 -F 'fixed_projection_op.cc.o:' "$base/obj/build.ninja" | sed -n 's/^  FLAGS = //p')
op_includes=$(grep -A8 -F 'fixed_projection_op.cc.o:' "$base/obj/build.ninja" | sed -n 's/^  INCLUDES = //p')
test -n "$op_flags" && test -n "$op_includes"
"$cxx" -std=c++17 $op_defs $op_flags $op_includes -c fixed_projection_op.cc -o fixed_projection_op.o
"$cxx" -std=c++17 $op_defs $op_flags $op_includes -c job_planner.cc -o job_planner.o
"$cxx" -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -O2 -DNDEBUG -std=c++17 -Wall -Wextra -Werror \
 -I "$base/ps/include" -I "$base/ps/pl_hal" -c linux_projection_backend.cc -o linux_projection_backend.o
"$cxx" -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -O1 -DNDEBUG -std=c++17 -DASR_LINUX_PROJECTION_EXEC \
 -I "$base/ps/include" -I "$base/ps/app/runtime" -I "$base/ps/app/audio" -I "$base/ps/pl_hal" \
 -isystem "$json" -pthread sherpa_file_main.cc "$projection" sherpa_adapter.o linux_projection_backend.o fixed_projection_op.o job_planner.o -o asr-sherpa-hybrid \
 "$lib/libasr-sherpa-fixed-decode.a" "$lib/libsherpa-onnx-core.a" "$lib/libkaldi-native-fbank-core.a" \
 "$lib/libkissfft-float.a" "$lib/libkaldi-decoder-core.a" "$lib/libsherpa-onnx-kaldifst-core.a" \
 "$lib/libssentencepiece_core.a" "$ort" -lm "$lib/libsherpa-onnx-fstfar.a" "$lib/libsherpa-onnx-fst.a" -lm -ldl
"$cxx" -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -O2 -DNDEBUG -std=c++17 -Wall -Wextra -Werror -pthread \
 -I "$p/ps/include" -I "$audio" -I "$third" mic_live_cpu_only.cc "$audio/pcm_normalizer.cc" "$audio/stream_resampler.cc" \
 "$third/sherpa-onnx/csrc/resample.cc" -o mic-live-stream
"$cxx" -x c -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -O2 -Wall -Wextra -Werror \
 p6_002_projection_exec_numeric.c -o p6-002-projection-numeric
file asr-sherpa-hybrid mic-live-stream p6-002-projection-numeric
sha256sum asr-sherpa-hybrid mic-live-stream p6-002-projection-numeric
'@
& ssh.exe -p 22422 @key $remote (($build -replace "`r`n","`n").Replace('@RUN@',$RunId)) *>&1 | Tee-Object "$out/build.log"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& scp.exe -P 22422 @key "${remote}:$guest/asr-sherpa-hybrid" "${remote}:$guest/mic-live-stream" "${remote}:$guest/p6-002-projection-numeric" $out
exit $LASTEXITCODE
