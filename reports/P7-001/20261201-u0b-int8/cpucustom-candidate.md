# U0b CPU_CUSTOM ARM32 candidate

## Snapshot and boundary

- Code snapshot: `e6e18088acae58312605aca106722795019330d8` (`codex/int8-u0-cpucustom-20261201`).
- Full dual-node graph: `model.offline.onnx`, SHA-256 `82328cc4f12a4c19752b44ea1c466558b0bc209ba8d1aa7c078078ad4d71eca6`.
- Original model: SHA-256 `68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a`; tokens: `6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd`.
- Raw projection source sessions: `out.onnx` SHA-256 `d9e445997a4a04d94a8bc61c0d23af3a15009499d6a38b4daa9d8738be808a87`; `ffn3.onnx` SHA-256 `ad4e72b1d04ab637475c27136a66052f0f86baf9f79c24d0ca2b653d4b380ade`.
- Boundary: stream's validated U8 activation A and U8 scalar Za, original S8 B, direct INT32 MatMulInteger output. The test branch is before packet preparation/packing. Packed `Backend::execute` throws, and the host scalar backend factory throws, so this run cannot silently route through PL packets or scalar `OFFLINE_FIXED`.
- Two persistent CPUExecutionProvider sessions use intra-op 2/inter-op 1 each; session spinning is disabled. Outer ASR stream session uses the two-thread setting from `ASR_CPU_BENCH_THREADS=2`. These are separate nested pools, not a global two-worker limit.

## Evidence

- Input preparation: `raw/input-manifest.json` under `build/u0b_cpu_custom/recheck2`; the preparation log is `build/u0b_cpu_custom/recheck2/projection-probe.log`.
- First Navigator attempt exposed a pre-ready failure in ORT session metadata validation. The test backend now retains each owning `Ort::TypeInfo` while accessing its non-owning tensor metadata view and reports observed types/ranks/counts on any repeat mismatch.
- Rebuilt ARM32 binary: `build/u0b_cpu_custom/arm/asr-cpu-custom-r2`, SHA-256 `62c502ce51237dcdbe46b0e2da665265e1ed00a36569f3123cf3c929c2866dd5`, BuildID `a19e40c529ce65d0dae7c18ae1cda6f43e9ba8ac`. Build manifest: [`raw/u0-cpucustom-build-2.json`](raw/u0-cpucustom-build-2.json); full log: [`raw/u0-cpucustom-arm-build-2.log`](raw/u0-cpucustom-arm-build-2.log), exit code 0.
- Parent is rerunning this binary on Navigator. Until that rerun completes, streaming correctness, latency, and performance are **not established**. The rerun must confirm both `ASR_CPU_CUSTOM_ORACLE ... status=PASS int64_dot=1` lines before measured results are used.
- No optimized-on-ARM session artifact hashes are available until `Ort::Session` creates the optimized files on Navigator. The source-session hashes above are not optimized-session hashes.

## Test-only source delivery

The production sources are not copied as tracked test files. The two small revision-bound patches are `tests/ps_only/runtime/custom_op/u0_cpu_custom_main.patch` and `u0_fixed_projection_op.patch`. `scripts/verification/prepare_u0_cpu_custom.py` requires exact base SHA-256 values before applying them and writes the generated sources into its output directory. Generated source SHA-256 values are main `ca934e7b80f134e35fa2385fb8bb9b209a44da7e339611aae14a732bb6f17291` and fixed op `a76570ce1a1fc624f1c480fc5e35a76b99dd0d676bec67f8144813d03d0edc08`.
