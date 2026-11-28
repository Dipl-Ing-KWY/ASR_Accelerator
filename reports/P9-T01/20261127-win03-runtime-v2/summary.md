# P9-T01 Windows host verification, runtime-v2

## Frozen snapshot

- Spec baseline: `origin/main` commit `68fedf9817bde693e6ac3b7ded8fa589ce3e2e50`.
- Workspace HEAD: `cf90696c73876d43f8353c0809c93a6776dab7bd`. Build manifest binds modified source files and the clean base manifest.
- Patch under test: `third_party/patches/sherpa-onnx-v1.12.40-tts-frontend-preflight.patch`, SHA-256 `5b8b64b38b03a67a9c7de419a2967e0c8a16d65075338ed1cc1e60f7e17bfc59`.
- Build record: `build/host/tts_win03/runtime-v2/build_manifest.json`, SHA-256 `d62da91d924ed1e7883e84f5998d249bb15cf936529e67334cf2aa876aaa3ed7`; status PASS, Windows x64, `deployable=false`.
- `tts_demo.exe` SHA-256 `7c97cb428beef7a94f6f7cec9eac8883fc79621a55c0225a78a1bd1084dac769`.
- `tts_engine_contract.exe` SHA-256 `84d0929a79bc20c17fb5e33fdbcd95db0598868b7393d6b7b09988d6e64b7cff`.
- Profile SHA-256: AISHELL3 `3e3730a9a657a2619fd1635d07354b7c996c60b983934bb165f6f175ec4f0571`; Huayan `beee14a9aa38462c39bfb75ba789c6c32188b68e942fc4655923cfc5e488814c`. Both are exploratory profiles with `deployable=false`.
- Asset/source lock: `model/metadata/tts/candidate_sources.json`, SHA-256 `cb3cfa17cb89f146a44f13cd6d88159cd85638772b3caed2055bfc5b25d338de`.

## Results

| Acceptance area | Status | Evidence |
|---|---|---|
| T-TTS-01 source/profile asset identity | PASS for required host assets; ARM/licensing deployment gate remains open | Independent verifier checks each candidate’s six required files against source revision/hash; CLI rejects wrong model hash and altered numeric fields. |
| T-TTS-02 UTF-8, bounds, token plan, late OOV | PASS for these host profiles | Both CLI suites pass 15/15. Invalid UTF-8, empty/NUL/control, 201-scalar and 1025-byte negatives reject. `你好#$|世界` rejects. A 43-scalar request with 39 valid-prefix scalars then U+10FFFF, absent from both lexicons, rejects before `plan`, Generate, or output creation. Each negative has `generate_calls=0`. |
| T-TTS-03 PC WAV/container checks | PASS for format and ownership checks; Chinese listening review NOT_RUN | Typical and numeric-date positives produce mono WAVs whose independent frame/rate/amplitude checks pass. No human listening decision is claimed. |
| T-TTS-05 host engine subitems | PASS for tested API contract | C++ contract passes on both profiles: request/generation/sequence identity, cancel before Generate and from progress callback, two-block backpressure/release, deep-copied PCM after engine destruction, stale prepared handle rejected as `STALE_GENERATION` with zero Generate calls. This does not sign off M9 mode control or playback ACK. |
| T-TTS-06 host capacity subitems | PARTIAL | Two-live-block limit/backpressure tested; 2 MiB saturation and full M9 queue/real ACK integration remain NOT_RUN. |
| ARM32 / real playback / target performance | NOT_RUN | This run is Windows x64 host only. No deployability or hardware result is inferred. |

## Commands and logs

All commands ran from `D:\Github_Project\ASR_Accelerator` using Python 3.11.5 / PowerShell.

```powershell
python -m unittest discover -s tests/ps_only/tts -p "test_*.py" -v
```

Exit code 0; 14 tests passed. Full log: `oracle-tests.log`.

```powershell
& 'D:\Github_Project\ASR_Accelerator\build\host\tts_win03\runtime-v2\tts_engine_contract.exe' 'D:\Github_Project\ASR_Accelerator\build\host\tts_profiles\aishell3-low\profile.json'
& 'D:\Github_Project\ASR_Accelerator\build\host\tts_win03\runtime-v2\tts_engine_contract.exe' 'D:\Github_Project\ASR_Accelerator\build\host\tts_profiles\huayan-x-low\profile.json'
```

Exit code 0 for both profiles. Full stdout/stderr: `raw/cpp/aishell3-low.log`, `raw/cpp/huayan-x-low.log`; exit codes are recorded alongside.

```powershell
python tests/ps_only/tts/run_cli_acceptance.py --binary build/host/tts_win03/runtime-v2/tts_demo.exe --profile build/host/tts_profiles/aishell3-low/profile.json --evidence-dir reports/P9-T01/20261127-win03-runtime-v2/raw/cli/aishell3-low --source-head cf90696c73876d43f8353c0809c93a6776dab7bd
python tests/ps_only/tts/run_cli_acceptance.py --binary build/host/tts_win03/runtime-v2/tts_demo.exe --profile build/host/tts_profiles/huayan-x-low/profile.json --evidence-dir reports/P9-T01/20261127-win03-runtime-v2/raw/cli/huayan-x-low --source-head cf90696c73876d43f8353c0809c93a6776dab7bd
```

Both exit code 0; each candidate passes 15/15. Per-case raw inputs, exact argv/cwd, hashes, JSONL stdout, stderr, WAVs, and result JSON are retained under `raw/cli/<candidate>/`.

## Limits

This verifies the host implementation/profile combination in the bound Windows build only. Both candidate profiles remain non-deployable. No ARM32 ABI/runtime, production pronunciation policy, manual listening, latency threshold, board playback, or full M9/M11 lifecycle gate is signed off.
