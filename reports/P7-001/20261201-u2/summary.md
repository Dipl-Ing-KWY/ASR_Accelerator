# U2 static backing and buffer reuse evidence

Date: 2026-12-01
Source commit: `5a2c91813939b79d7fb999b9145ec79c4570bf57`
Baseline: `dc5dc52e934d5825425d86250ee38384beaf823a`
Specification: `55d0b34:docs/ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md`, section 6; U0a reference `reports/P7-001/20261201-u0a-int8/summary.md`.

## Implementation contract

The HAL owns an immutable `PacketTemplate` and a PS-only `ReusablePacketBuffer`. The buffer has write-once template identity backed by a shared token, preventing pointer ABA. A `PreparedJob` acquires an atomic exclusive lease and holds it through synchronous execution; the object is non-copyable and non-movable. Inspection uses the same atomic lease and fails while a job is active. Buffer identity cannot be reset; the kernel replaces the buffer when its immutable template owner changes.

M4 retains at most one TX backing slot per eligible fixed projection kernel (OUT or FFN3), not a process-wide or HAL pool. A busy slot uses a call-local overflow buffer, which is not retained. Each eligible slot retains exactly its full TX length: OUT 1,011,904 B, FFN3 266,432 B; both retained slots total 1,278,336 B. Conv1/null-schedule remains on the existing owned `PreparedJob(template)` path and baseline cache key (projection plus exact B bytes), without retaining a reusable slot. CPU fallback and the M5 ioctl snapshot are unchanged.

On template creation, M4 checks B against the M3-emitted SHA-256 identity. On every cache lookup, the full B byte array is compared once; a private `WeightValidation` token carries that successful identity/pointer/length check to `PreparedJob`, avoiding a second memcmp on a cache hit. New templates still validate their B bytes in the constructor. M3 derives the weight SHA from packet B segments, verifies duplicate tiles and complete coverage, and checks it against the fixed model configuration. Scale is not a custom-op input; its identity remains bound by the source model/configuration manifest.

Each invocation dynamically writes all A and Za payload bytes. Trace-on dynamic byte counts are OUT 77,848 B/call and FFN3 20,504 B/call. This count loop runs only when profiling is enabled.

## Frozen identity and generated tables

The T5 bundle was read from the archived pinned checkout:
`D:/Github_Project/ASR_Accelerator-throughput-20261128T235649Z-t5/build/t5-product-final`.

- Manifest SHA-256: `e7867aadeefe61af95fc46571c69d587199f6db37bb298c80e98cc0923eb0ab2` (strict validator unchanged; no path-variant bypass).
- Generated HAL include SHA-256: `fe917e8f2414554958a683e5c25aada9379a36e70c4627540e17ee0b40bd8674`, matching the archived frozen include byte-for-byte.
- Generated M4 shape include SHA-256: `5645fb441761232a775c309fd5eebe7049d797c063c1f634be4661065331ab6e`; archived into `generated/fixed_projection_op_shapes.inc` and uploaded to the ARM guest.

Generation command:

```powershell
D:\Github_Project\ASR_Accelerator\build\host\m3_pc_venv\Scripts\python.exe scripts/model_preparation/generate_hal_projection_tables.py --bundle D:\Github_Project\ASR_Accelerator-throughput-20261128T235649Z-t5\build\t5-product-final --t5-panel-cache --output build/tests/u2-adapter-pinned/hal_projection_tables.inc --t5-adapter --shape-output build/tests/u2-adapter-pinned/fixed_projection_op_shapes.inc
```

A previous attempt regenerated the T5 package from a different absolute path and failed strict manifest validation because historical metadata embeds paths. This known pre-existing path dependence was preserved; the adapter was generated from the exact pinned bundle above.

## Checks

- `python scripts/verification/run_u2_reusable_buffer.py --output-dir reports/P7-001/20261201-u2-host-13 --build-dir build/tests/u2-host-13 --cxx C:\MinGW\bin\g++.exe` — PASS. C++11 strict warnings; tests exact packet bytes, alternating A/Za overwrite, stable allocation, overlapping lease and inspection rejection, and template identity non-rebinding.
- `python scripts/verification/run_p6_002_prepared_job_reuse.py --output-dir reports/P7-001/20261201-u2-host-14 --build-dir build/tests/u2-host-14 --python D:\Github_Project\ASR_Accelerator\build\host\m3_pc_venv\Scripts\python.exe --cxx C:\MinGW\bin\g++.exe` — PASS for OUT and FFN3; ownership, B change, padding, invalid shape, and direct/frozen bytes.
- `python -m unittest tests.ps_only.model_preparation.test_u2_weight_identity` — PASS (1 test); packet-derived weight hash and missing coverage.
- T5 independent byte harness `reports/P7-001/20261201-u2-t5-byte-02/check-result.json` — PASS. All 24 works per projection match direct, immutable-template, and reused-buffer bytes, and the independent P1-006 packet oracle. OUT TX: 1,011,904 B, SHA-256 `44a7a962c2cabfacf600c927d18f894dcff6222b4dcaac0187dcc95f5d271d17`; FFN3 TX: 266,432 B, SHA-256 `d187f737507a5d94867713b8e2ad1c4bebfcfbf5b56beeed9ddd3c12eb5bb4a9`. Frozen total: TX 1,278,336 B, RX 49,152 B, FILL 4, HIT 44.
- ARM32 cross-build command:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/build/build_p6_002_navigator_runtime.ps1 -RunId u2-int8-20261201-r8 -HalTable build/tests/u2-adapter-pinned/hal_projection_tables.inc -ShapeTable build/tests/u2-adapter-pinned/fixed_projection_op_shapes.inc
```

  PASS, exit 0. Both artifacts are ARM EABI5 32-bit executables. Full log: `arm-build-r8.log`. Remote and local SHA-256 match: `asr-sherpa-hybrid` `58fddd665fe269402897aeb3bb9034d2b518a92aa6123b061249d54fc3910355`; `mic-live-stream` `4c2722cf29057dde0d2896a2b2409857ce42fb03e40b4cf5b0d6e81c7f9a912f`. The guest input hashes confirm that the pinned HAL and shape tables were uploaded unchanged.

Earlier diagnostic attempt `arm-build-r4-failed-crlf-argument.log` compiled and linked both binaries but returned failure because PowerShell emitted a CR in the `mic-live-stream` hash argument. The build transport now writes an explicit UTF-8 no-BOM/LF script, separates remote build status from log transfer, and r8 completes successfully. No board serial or hardware execution was performed.

## Evidence files

- `arm-build-r8.log`: complete successful ARM build log.
- `arm-build-r4-failed-crlf-argument.log`: complete failed transport diagnostic log.
- `generated/hal_projection_tables.inc`: exact frozen T5 HAL include.
- `generated/fixed_projection_op_shapes.inc`: M4 node/shape/weight/schedule identities used in the ARM build.
- Host/T5 result JSON and logs remain under their run-specific `reports/P7-001/20261201-u2-*` directories.