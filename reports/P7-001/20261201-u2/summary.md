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
## 06db1b7 修正快照

在技术复核中，5a2c918 被判为未通过。独立真实 ORT 复现同地址修改 B 被误拒，另有槽构造抛错后 owner 先发布与公开校验 token 的生命周期缺口。7571a3b 修正槽发布和重试，06db1b7 移除 token 并将严格身份/复用限制到 T5 生成标记和两节点。通用固定算子和 Conv1 保留原 B 逐字节缓存规则、自有构包和计时。只有 T5 快路径由受控 runtime 检查完整已批准改图与 token SHA，构包端核对生成权重/工作表。原 scale 随图身份绑定。

- 修正后 P5-001a 的真实 ORT 变量 B 与 INT64 参照通过，原失效快照的日志保留。
- 独立 06db T5 双投影原始和交替 A/Za 包、独占、异常后重试通过。
- 独立报告见 ../20261201-u2-validation-final/summary.md。ARM32 r9 T5 和 r10 通用 adapter 均构建通过，候选物料见 final-arm-identities.json。r9 用于本轮板级 U2 单因素资格测试。


## Navigator 单因素结果

锁定 ARM32 r9，与 T5 驱动和同一物理镜像配对。30 次 Decode、31 条流式事件、305,835 样本全部与原图 CPU 相同，三路物理 IRQ 分别增加 1,440。58 次稳态槽命中，构包从 10.499 降至 5.964 ms/Decode，仍高于 2.10 ms 门。完整 Custom Op 从 41.778 降至 35.467 ms/Decode。此为单录音 trace-on 归因，完整净增益需要多轮无 trace 配对。原始归档见隔离 U6 worktree 的 reports/P4-003/20261201-u6-int8/raw/u6-int8-live-01.tgz，SHA-256 0d75a3a97824223a5ea6f561194c5ab1ee5f877ca17751369251208f985cfb34。
