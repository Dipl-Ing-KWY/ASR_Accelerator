# V06-08 FFN3 Custom Op replay

Baseline `99bf97ddea1ad87157d30fd9d391854963978d78`. This offline entry point explicitly injects a test MatrixPort into the current `fixed::Registration` and `MatrixJobBackend`. Its graph contains one FFN3 `asr.test.hal::FixedMatMulInteger` node. ONNX Runtime uses its CPU execution provider to invoke the Custom Op. The port supplies the result of the XSim run. The ordinary runtime and its backend selection remain unchanged.

## Result

```text
RETIRE PASS: generation=1 IRQ/status quiesced; 6144 exact INT32 words match independent golden; C published once
RETIRE PASS: generation=2 IRQ/status quiesced; 6144 exact INT32 words match independent golden; C published once
PASS ORT Custom Op FFN3 HOST/XSim replay: B installs=1; two changing sample-derived A; 2 XSim terminal/ACK retirements; exact INT32 compared=12288; C publications=2; late generation quarantined; CPU fallback=0; physical DMA=0
```

Both HOST preparations rejected 50 MHz and mismatched ABI. Both HOST retirements rejected missing IRQ quiescence. Vivado XSim 2025.2 emitted its testbench task-argument sensitivity warning at `run_job`; both directed simulations reached the expected terminal and stale-generation checks. The final reviewed C++ snapshot was rebuilt and rerun against the same XSim outputs after tightening the clock-field parser. [Input hashes](inputs.json) · [Replay fixture hashes](replay.manifest)

Additional CLI checks used fresh copies of the manifest directory. The binary returned 1 and created no result JSON in each case.

| Mutation | Diagnostic |
|---|---|
| Flip the first byte of `sim-c0.i32le` | `fixture hash mismatch` |
| Set `clock.txt` ctrl to `0x00600600` and update its manifest hash | `inherited nominal 100 MHz clock guard failed` |
| Set ctrl to `0x100300600` and update its manifest hash | `clock field exceeds uint32` |
| Change `identity.txt` ABI from 1 to 2 and update its manifest hash | `XSim identity/ABI guard failed` |

Independent verification reran the built Custom Op and separately recomputed both projections with a C# scalar reference. Every output byte matched the golden, XSim private C, and HOST-published C. The supervisor separately reran the final C++ snapshot and the four fixture mutations above. Effective roles were GPT-6.2 Sol Medium supervision, GPT-6 Luna High `asr_implement`, and GPT-6 Luna High `asr_verify`.

## Reproduce on this Windows host

Put the locally installed Vivado 2025.2 `xvlog`, `xelab`, and `xsim` and a C11 compiler (`cc` or `gcc`) on PATH. The existing Python environment, LLVM-MinGW compiler and ORT 1.24.4 SDK below are read-only inputs. Use an unused output name in this checkout's ignored `build/` directory.

```powershell
$base = 'D:/Github_Project/ASR_Accelerator'
$hostTools = "$base/build/host"
& "$hostTools/m3_pc_venv/Scripts/python.exe" -B scripts/verification/run_ffn3_runtime_replay.py `
    --assets "$base/model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01" `
    --ort-sdk "$hostTools/m4_sherpa_fixed_win02/sdk/onnxruntime-win-x64-MD-Release-1.24.4" `
    --cxx "$hostTools/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang++.exe" `
    --out build/ffn3-runtime-repro
if ($LASTEXITCODE -ne 0) { throw 'FFN3 runtime replay failed' }
```

The runner pins and checks the original graph, tokens, `test_wavs/1.wav`, archived A and B, and the new capture before using them. It checks that the original model and archived fixture use byte-identical B. The second activation is captured from the original ONNX model with the fixed WAV's first streaming chunk, including its original CPU projection result as an additional oracle. Model and audio hashes, Python versions, host tool SHA-256 values, and descriptor hashes are in `inputs.json`. The bound replay inputs and per-file hashes are in `fixture/replay.manifest` and `result.json` records Custom Op behavior.

| Input | Za | UINT8 A SHA-256 | INT32 LE C SHA-256, XSim private, HOST retired, and independent oracle |
|---|---:|---|---|
| Archived FFN3 T5 projection | 1 | `0bf74a4774196a8363057e8e89e73da4f7582cf82a2aa1ebf35b906b993c8a0c` | `7a43e98330d44143f1725f88043c0c5b6a7670f2d8865105b8aefef1bf81ddcb` |
| First streaming chunk of fixed `1.wav` | 2 | `f87ef71421c27e3f1f4de7e50b48cfaa0729fabf3b7c0e366d7c47f5f63f425f` | `b8a774e5978f907f85d847d94610453a8b094ebc63320b8a5e0f79e9f2e59412` |

Fixed B is 122,880 bytes, SHA-256 `3666fad16d5093df478272dabbde67d0745824bea90d5e17b090327bc1c8b8e3`. Its installed packed panel SHA-256 is `3d1f25e2af9b596f2fffe3b0272086eeaff7c3cd30457852204a64754dbf6f36`. A is 20,480 bytes and C is 24,576 bytes per generation. The independent oracle uses INT64 centered-A × signed-B arithmetic and checks INT32 range before serializing.

## Evidence boundary and handoff

- The HOST smoke owner checks clock and ABI before emitting node/generation/A/B/C/Za shadow writes. XSim consumes them through AXI-Lite and independently witnesses identity `4d4a5631 f6060001 f6064001 00000001`, then two terminal records `{1,2} 2 0 2 143360 24576 0 0` and IRQ ACK/READY records `1 0 0`. These jobs run in separate simulator instances. The Custom Op session reuses its B install across both invocations. Its port checks its own submitted descriptor and reproduces admission, terminal and ACK/acquire/publication gates in software using the paired XSim artifacts. Its logical handles and test-only span addresses are separate from the XSim AXI sentinels. Both sets of addresses are simulation data.
- The replay checks the nominal 100 MHz predicate using the historical snapshot as fixture input. XSim timing and HOST memory are offline evidence. The test-only port exercises retirement ordering, with physical IRQ ACK, cache visibility and lease persistence deferred to the real transport. A wrong-generation terminal replay exercises failure through the Custom Op. The prior HOST/RTL bridge also rejects missing ACK and RTL rejects a stale generation without a new transfer.
- The audio fixture establishes one real projection activation and matching CPU projection C. Full fixed-audio replay needs an FFN3-only derivative of the pinned graph, native sherpa injection of the MatrixPort, and a distinct pinned A/Za/C and ACK/terminal record for every actual FFN3 dispatch in the selected WAV. Feed `model.int8.onnx`, `tokens.txt`, and `test_wavs/1.wav` from the asset directory above to that harness. Compare its final text and decode count with the original CPU-only run of the same sample and require one retired output per expected FFN3 invocation, with zero fallback. Prior Windows `CPU_ONLY` and `OFFLINE_FIXED` transcript reports refer to software backends. [Prior startup evidence](../../P5-002/20261125-offline-startup/summary.md)
- The physical handoff is a kernel-owned FFN3-only transport behind MatrixPort, with capability/clock/ABI validation, exclusive pinned buffer and IRQ lifetime, guarded submit, and publication only after the terminal, ACK and CPU visibility checks. When implementation and board access are approved, the first acceptance is one captured FFN3 job on the functional Linux baseline, with the live clock/ABI guard, exact transfer/terminal/ACK evidence and 6,144 exact INT32 comparisons, before attempting audio. Physical acceleration, actual DMA and board transcription remain deferred.
