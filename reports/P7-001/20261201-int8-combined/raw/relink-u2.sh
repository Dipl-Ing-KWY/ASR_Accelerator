#!/bin/sh
set -eux
root="$HOME/p3-002-work"
base="$root/m4-sherpa-fixed-guest01"
p="$root/mic-live-ps01"
t5="$root/u2-review-20261201-r9-t5-marker"
out="$root/u2-trace-off-20261201"
cxx="$p/arm-cxx"
lib="$base/obj/lib"
ort="$base/sdk/onnxruntime-linux-arm-1.24.4/lib/libonnxruntime.so"
json="$base/build/host/p1_arm/obj/_deps/json-src/include"
cd "$out"
printf 'b65aa1706ee946869a0efa48d706d15728676ef27edbce062e1e2068e3cfab1e  %s\n' "$t5/sherpa_adapter.cc" |
   sha256sum -c -
sha256sum sherpa_adapter_bench_threads.cc "$t5/asr-sherpa-hybrid" "$t5/job_planner.o" \
   "$t5/fixed_projection_op.o" "$t5/linux_projection_backend.o"
defs=$(grep -A5 -F 'sherpa_adapter.cc.o:' "$base/obj/build.ninja" | sed -n 's/^  DEFINES = //p')
includes=$(grep -A5 -F 'sherpa_adapter.cc.o:' "$base/obj/build.ninja" | sed -n 's/^  INCLUDES = //p')
test -n "$defs" && test -n "$includes"
"$cxx" -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -O1 -DNDEBUG -std=c++17 $defs $includes \
   -I "$t5" -c sherpa_adapter_bench_threads.cc -o sherpa_adapter_bench_threads.o
"$cxx" -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -O1 -DNDEBUG -std=c++17 \
   -DASR_LINUX_PROJECTION_EXEC -I "$base/ps/include" -I "$base/ps/app/runtime" -I "$base/ps/app/audio" -I "$base/ps/pl_hal" -I "$t5" \
   -isystem "$json" -pthread "$t5/sherpa_file_main.cc" "$t5/host_projection_backend.o" \
   sherpa_adapter_bench_threads.o "$t5/linux_projection_backend.o" "$t5/fixed_projection_op.o" \
   "$t5/job_planner.o" -o asr-u2-bench-threads \
   "$lib/libasr-sherpa-fixed-decode.a" "$lib/libsherpa-onnx-core.a" "$lib/libkaldi-native-fbank-core.a" \
   "$lib/libkissfft-float.a" "$lib/libkaldi-decoder-core.a" "$lib/libsherpa-onnx-kaldifst-core.a" \
   "$lib/libssentencepiece_core.a" "$ort" -lm "$lib/libsherpa-onnx-fstfar.a" "$lib/libsherpa-onnx-fst.a" -lm -ldl
file asr-u2-bench-threads
sha256sum asr-u2-bench-threads
