# V06-08 fixed audio through the FFN3 Custom Op

Baseline `04c20adbb2484dfc42760b646cf94449d33f3f06`. The native smoke builds the current Custom Op and MatrixJobBackend against the existing Windows x64 sherpa v1.12.40 static archives (`d795ccd164bd2360ffda6c3431b1316e2c898be2`, fixed Decode context patch) and ORT 1.24.4. The test drives the existing sherpa adapter and its Zipformer2 CTC decoder with 1,600-sample blocks and the production 10,560-sample EOF tail. Audio is the SHA-pinned `test_wavs/1.wav`, 82,449 samples at 16 kHz. The normalized f32le input is 329,796 bytes, SHA-256 `732d63891d961f0c1efa728a871f70f3e097e5c5c7c2b107a9662c97df725972`.

The original CPU graph and the FFN3-only candidate both produce 8 decodes and the transcript `重点呢想谈三个问题首先呢就是这一轮全球金融动荡的表现`. The candidate replaces `/feed_forward3/out_proj/MatMul_quant` with `asr.test.hal::FixedMatMulInteger`. The fixed Custom Op validates UINT8 A `[32,1,640]`, signed INT8 B `[640,192]`, and scalar zero points before dispatch and supplies INT32 C `[32,1,192]`. All eight selected invocations matched this profile. The rest of the original graph, including OUT, runs on the CPU execution provider. An unsupported selected-node invocation fails the smoke instead of routing to ordinary CPU.

| Route | Decodes | FFN3 evidence |
|---|---:|---|
| Original graph, native CPU | 8 | Original CPU MatMulInteger for every decode |
| FFN3-only graph, native sherpa and injected test port | 8 | 1 XSim witness match, 7 HOST INT8 references, 8 retirements and 8 publications, 1 packed-B install, zero silent fallback |

```text
PASS fixed audio CPU transcript/decode baseline matched FFN3 Custom Op run; decode_calls=8 dispatches=8 CPU fallback=0 physical DMA=0
ffn3_b_installs=1 xsim_witness=1 host_reference=7 cpu_fallback=0 physical_dma=0
```

The derived graph SHA-256 is `206097c02794c8a597ef325aab332589485692e88a397abd5c3eb46a6a264bf4`. The evidence records the pinned asset and tool fingerprints plus A, Za and C for each dispatch. [Run evidence](evidence.json)

Decode 1 matches the prior XSim audio activation byte for byte, including A and Za, and compares all 6,144 HOST INT32 results against its private C. The standalone XSim artifact generation 2 is rebound to Decode 1 after validating its recorded terminal/ACK and captured data. For decodes 2 through 8, the synchronous HOST test port evaluates centered-A × signed-B and exercises the same software admission and retirement predicates with simulated terminals. In both paths the test port acquires and publishes C only after terminal and ACK checks. Simulated ACK and CPU acquisition provide ordering coverage. The clock guard evaluates the nominal 100 MHz predicate from the hash-checked historical snapshot and the ABI guard evaluates the recorded XSim identity. Physical IRQ, cache visibility, DMA lease persistence, and silicon clock metrology remain deferred.

## Reproduce locally

Use the existing `build/ffn3-runtime-repro` generated headers and witness directory from the prior test. If needed, that directory can be reproduced with its recorded command. Run from this checkout. The model assets, LLVM-MinGW compiler and native sherpa/ORT libraries in `$base` are read-only. [Prior Custom Op/XSim command and evidence](../20261204-v06-08-ffn3-runtime-replay/summary.md)

```powershell
$base = 'D:/Github_Project/ASR_Accelerator'
$tools = "$base/build/host"
$assets = "$base/model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01"
$cache = "$tools/m4_sherpa_fixed_win02"
$ort = "$cache/sdk/onnxruntime-win-x64-MD-Release-1.24.4"
$compiler = "$tools/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin"
$deps = "$tools/p1_win/obj/_deps"
$sherpaSrc = "$cache/src/sherpa-onnx-d795ccd164bd2360ffda6c3431b1316e2c898be2"
$prior = 'build/ffn3-runtime-repro'
$dir = 'build/ffn3-audio-native-final'
New-Item -ItemType Directory $dir | Out-Null
$libs = @('sherpa-onnx-core', 'kaldi-native-fbank-core', 'kissfft-float',
    'kaldi-decoder-core', 'sherpa-onnx-kaldifst-core', 'ssentencepiece_core',
    'sherpa-onnx-fstfar', 'sherpa-onnx-fst') | ForEach-Object { "$cache/obj/lib/lib$_.a" }
$sources = @('ps/app/runtime/sherpa_adapter.cc', 'ps/ort_custom_op/fixed_projection_op.cc',
    'ps/pl_hal/job_planner.cc', 'ps/pl_hal/matrix_job_backend.cc',
    'tests/ps_only/runtime/custom_op/ffn3_replay_matrix_port.cc',
    'tests/ps_only/runtime/custom_op/test_ffn3_audio_smoke.cc')
$headers = @($sherpaSrc, "$ort/include", "$deps/kaldi_decoder-src",
    "$deps/kaldi_native_fbank-src", "$deps/kissfft-src", "$cache/kaldifst/kaldifst-1.8.0",
    "$cache/openfst/openfst-1.8.5-2026-04-11/src/include", "$deps/eigen-src",
    "$cache/sbpe/simple-sentencepiece-0.7") | ForEach-Object { '-isystem'; $_ }
& "$compiler/clang++.exe" -std=c++17 -O2 -Wall -Wextra -Werror -static `
    -D_USE_MATH_DEFINES -DASR_FIXED_ORT_DECODE -DASR_MATRIX_HOST_DEV -DNOMINMAX -DFST_NO_DYNAMIC_LINKING `
    -DSHERPA_ONNX_ENABLE_DIRECTML=0 -DSHERPA_ONNX_ENABLE_SPEAKER_DIARIZATION=0 `
    -DSHERPA_ONNX_ENABLE_TTS=0 -Dkiss_fft_scalar=float @headers `
    "-I$prior/generated" "-I$prior/rtl0/host-include" -Ireports/P7-001/20261201-u2/generated `
    -Ips/include -Ips/driver -Ips/pl_hal -Ips/ort_custom_op -Ips/app/runtime -Ips/app/audio `
    @sources '-Wl,--start-group' @libs "$ort/lib/onnxruntime.lib" '-Wl,--end-group' `
    -o "$dir/ffn3_audio_smoke.exe"
if ($LASTEXITCODE -ne 0) { throw 'native FFN3 test build failed' }
Copy-Item "$ort/lib/onnxruntime.dll","$ort/lib/onnxruntime_providers_shared.dll" $dir
$evidenceArgs = @("$compiler/clang++.exe", "$ort/lib/onnxruntime.lib",
    "$dir/onnxruntime.dll", "$dir/onnxruntime_providers_shared.dll") + $libs |
    ForEach-Object { '--tool-input'; $_ }
& "$tools/m3_pc_venv/Scripts/python.exe" -B scripts/verification/run_ffn3_audio_smoke.py `
    --assets $assets --cpu-runner "$dir/ffn3_audio_smoke.exe" --ffn3-runner "$dir/ffn3_audio_smoke.exe" `
    --witness "$prior/fixture" --out build/ffn3-audio-fixed @evidenceArgs
if ($LASTEXITCODE -ne 0) { throw 'fixed audio smoke failed' }
```

Independent verification used the pinned original model with separate ORT/Sherpa tracing. It reproduced the transcript and count, saw the fixed FFN3 shapes on every window, and matched A, Za and C for the first window. The instrumented CPU trace and native candidate produced different intermediate A hashes on later windows. The checked parity for the full sample is transcript and decode count, with explicit dispatch and retirement records for every candidate window.

The supervisor also ran the final binary in `ffn3` mode with the original graph and the fixed waveform. It returned 1 with `missing FFN3 dispatch, retirement or publication` and emitted no FFN3 dispatch or transcript. The verifier changed the ABI to 2 and separately changed the first-audio witness A bytes in scratch copies, updating the fixture hash for each run. Both returned 1, with `XSim identity/ABI guard failed` and `wrong XSim audio witness` respectively.

Effective roles were GPT-6.2 Sol Medium supervision, GPT-6 Luna High `asr_implement`, and GPT-6 Luna High `asr_verify`.

Production mode selection and deployment inputs stay as shipped. The next physical gate remains a kernel-owned FFN3 transport on the functional Linux baseline, followed by one fixed captured projection with live clock and ABI validation, proven IRQ/cache retirement and comparison of all 6,144 INT32 values. A board-accelerated transcription needs that gate before replaying the same eight-decode WAV through the physical transport. [Prior Custom Op/XSim evidence](../20261204-v06-08-ffn3-runtime-replay/summary.md)
