# M4 子模块实现设计

> v0.2 · 2026-11-15 · 7 个子模块 · ARM32 库与真实运行尚未验证

导航：[实现入口](00_IMPLEMENTATION_INDEX.md) · [M4 行为规格](../04_ASR_RUNTIME.md) · [M2 实现](02_AUDIO_PREPROCESSING_IMPL.md) · [M5 实现](05_SHARED_MEMORY_DMA_IMPL.md) · [测试计划](../../verification/TEST_PLAN.md)

> **适用状态：Proposed 实现参考。** 公共合同/父规格定义可观察行为；本文的内部结构和空载周期只约束选择该 reference profile 的实现，不是已测性能或生产冻结。不同内部代码须通过相同接口、数值、ownership 和异常测试。参数证据及状态以父规格配置表和公共合同为准。

## 1. 对象与线程边界

```text
RuntimeSupervisor → BundleLoader / SessionAdapter
                  → AudioWorker → M2 → WaveQueue
                  → InferenceWorker → SessionAdapter → ORT CustomOp → M5 HAL
                                      └→ ResultPublisher
```

Audio/Inference 是应用主要工作线程；Supervisor 可运行在 main 线程；ResultPublisher 优先采用非阻塞有界输出接口，不强制再开线程。ORT 自身线程配置必须记录，不能将图中对象数理解为核数。只有 InferenceWorker 访问 sherpa stream。

| ID | 源码目标 / 职责 | 入口和输出 | 任务 / 测试 |
|---|---|---|---|
| M4.S01 | `ps/app/runtime/bundle_loader.cc`：部署配置校验 | load(bundle,mode) → immutable RuntimeConfig | P1-003，P5-001；T-RUNTIME-01 |
| M4.S02 | `ps/app/runtime/sherpa_adapter.cc`：库/会话/stream 包装 | create/feed/ready/decode/finish/result/destroy | P1-003/004；T-RUNTIME-01/03 |
| M4.S03 | `ps/app/runtime/audio_worker.cc`：驱动 M2 | period/control → DATA/EOF/RESET | P6-001；T-PRE-03、T-E2E-02 |
| M4.S04 | `ps/app/runtime/inference_worker.cc`：唯一状态所有者 | WaveBlock/control → chunk/result/ACK | P1-004，P6-001/002；T-RUNTIME-02/03 |
| M4.S05 | `ps/ort_custom_op/pl_custom_op.cc`：同步 Custom Op | ORT tensors → M3 pack/M5 job → ORT outputs | P1-003/005，P5-001/002；T-RUNTIME-01/03 |
| M4.S06 | `ps/app/runtime/result_publisher.cc`：结果和计时 | versioned result → application sink | P6-001/002；T-E2E-01/02 |
| M4.S07 | `ps/app/runtime/runtime_supervisor.cc`：创建/停止/恢复 | run/EOF/abort/fault → lifecycle/control | P5-003，P6-003；T-RUNTIME-02/03 |

## 2. 实现细节

<a id="m4-s01"></a>
### M4.S01 — BundleLoader

校验模型/tokens/manifest/schema/hash 与模式；HYBRID 查询 M5 caps 并匹配 build/config/table，CPU_ONLY/CUSTOM_REF 不打开设备。checked arithmetic 计算所有 Tensor 大小；启动前验证 M2 feature contract。对缺文件、版本、shape、dtype、动态参数来源分别给具体错误。

对象构造后不可变，stream 内不热换模型。更新需先销毁旧会话并重新运行身份/容量验证。

Windows PS 离线入口在启动链接 ORT 的子进程前完成外部清单摘要、载荷和样本格式合同校验。见 [P5-002 离线启动](M4_P5_002_OFFLINE_STARTUP.md)。

<a id="m4-s02"></a>
### M4.S02 — SherpaAdapter

封装项目逻辑 API，避免业务代码依赖不固定的库结构。实现绑定实际 sherpa/ORT commit 和 ARM32 ABI；先证明最小 Custom Op 在 sherpa 实际 session 路径执行。library/domain/custom-op 对象先构建，session 后创建；销毁顺序相反。[ORT 自定义算子文档](https://onnxruntime.ai/docs/reference/operators/add-custom-op.html) 提供注册机制，目标版本支持情况仍需 PoC。

P1-003 原型已验证 sherpa v1.12.40 与 ORT 1.24.4 的 Windows 文件加载路径。补丁在 Zipformer2 CTC 建立会话前注册最小 `AddOne`，并保证注册对象的生命周期覆盖 options 和 session。ARM32 构建通过，目标 rootfs 与实际执行待完成。[测试入口和证据](../../verification/P1_003_RUNTIME_SMOKE.md)

adapter 明确 `feed(span)` 是否借用输入；若库同步复制，可在返回后释放，若借用则延长 lease 到可证实的消费点。`ready()` 驱动 Decode，非一个 WaveBlock 一次 Decode。默认不自动 endpoint reset；finish 一次，实际尾部输入来自冻结配置。只读测试 hook 导出 feature/state，不能由另一线程同时调用。

创建、reset、destroy stream 也属于 InferenceWorker 的唯一所有权；Supervisor 发送 create 请求并等待 READY，再允许采集开始。它可以持有只读配置及 session 资源的外围生命周期管理，但不能并发操作工作线程正在使用的 session/stream。

单流 Zipformer2 CTC 的固定投影注入、显式 context 和失败后的流清理见 [sherpa 固定投影 Decode](M4_SHERPA_FIXED_DECODE.md)。

<a id="m4-s03"></a>
### M4.S03 — AudioWorker

循环先处理 stop/reset，再取得 M5 PeriodLease 调用 M2。无 period 时阻塞等待可同时被 control 唤醒。MIC 采用实时满队列策略，WAV 采用可取消背压；M2 错误立即投递 RESET 并停止进一步旧 epoch 发布。不得持 runtime/session 锁执行 period wait 或队列等待。

worker 不创建另一个重采样器；M2 实例在一个 epoch 内连续使用。正常 EOF 来源仅限输入真正结束，采集故障不转成正常 EOF。

<a id="m4-s04"></a>
### M4.S04 — InferenceWorker

每次醒来按控制优先级判断 generation，再 dequeue DATA。feed 一次后释放可释放的块，在 ready 时逐个 decode；每次库调用返回后重新检查 control/generation。只有成功且仍属于当前流的 chunk 才更新对外 committed_chunk 和结果。库内部已变状态但失败时销毁整个 stream，不假设可回滚。

RESET 路径：停止接纳 DATA → 使结果 generation 无效 → 在自己的调用栈里 cancel/drain PL → 丢弃/销毁 stream → 回收 consumer block → ACK。在不可中断 CPU decode 中收到 RESET 时，允许调用返回后再执行此路径；不得由控制线程并发 destroy。

文件输入子项复用 M2 的 WaveQueue，在单一 owner 线程驱动 backend。其输入、结果与控制边沿见[文件输入实施合同](M4_INFERENCE_WORKER_FILE.md)。

Worker 与同步 backend 之间的 RunContext 生命周期、RESET 唤醒和 ACK 顺序见 [RunContext 取消联动](M4_RUN_CONTEXT_CANCEL.md)。

<a id="m4-s05"></a>
### M4.S05 — CustomOp

调用局部上下文保存输入/输出 shape、JobPlan、Buffer leases、job token 和 stream generation；不能把一次调用的 token 放在可被另一调用覆盖的静态变量。算子注册对象可共享只读配置，单设备 busy 按 M5 合同处理。

严格执行 VALIDATE→ACQUIRE→PACK→SUBMIT→WAIT→UNPACK→RETURN。pack 使用 M3 固定 layout；M5 成功且 output_ready 后才将完整私有输出复制/转换进 ORT 输出。返回成功是所有输出完成后的唯一发布点。错误返回时已分配 ORT 输出由 ORT 生命周期处理，不能向上层当作部分成功。

WAIT 监听 job 和 control；WAIT_EXPIRED 只是重获控制权，可以继续等或调用 cancel_and_drain。submit 后任意异常、unpack 失败、流取消均走必要的安全回收；如果设备 OFFLINE 且 buffers_reusable=false，保持内核隔离引用，不要求用户析构强制 free。CPU Ref 模式复用同一边界校验和独立 reference kernel，不发 DMA。

P5-001a 的固定投影在独立测试域中使用真实 ORT 和显式同步后端，验证输入、固定打包、完整结果核验以及取消与提交的先后顺序。[P5-001a 实现合同](M4_P5_001_FIXED_PROJECTION_BACKEND.md)

Worker 的 context 通过 [固定投影 ORT Run 绑定](M4_FIXED_ORT_RUN_BINDING.md) 覆盖一次同步 session 调用及其所有 Compute。回调只暂存结果，解绑后把结果交回 owner。

<a id="m4-s06"></a>
### M4.S06 — ResultPublisher

输入对象含 capture_epoch、stream_generation、chunk_seq、partial/final、文本、最后相关音频索引和单调时刻。发布前再校验 generation；正常 EOF final 恰一次，故障输出单独 marked interrupted。partial 可按声明策略覆盖过时 partial，final/错误不能悄悄丢弃；输出 sink 失败显式报错。

已标准化 PS 波形可通过 [stdin 与 JSON Lines](M4_STDIN_STREAMING.md) 接入文件程序。它复用 InferenceWorker 的结果门禁，在锁外向 stdout 刷新结果。

诊断队列有界，拥堵时可丢低优先级 profiling 并累计 dropped_logs，不能反向阻塞 Audio Worker。音频采样时间与 host monotonic 的映射误差单列，不用 PL cycle 与 host 时间直接相减。

<a id="m4-s07"></a>
### M4.S07 — RuntimeSupervisor

拥有启动/停止全局状态，但只投递 worker control，不操作 stream。初始化失败按逆序清理已创建资源；正常关闭先停生产者、发 EOF、等 drain，再销毁；紧急停止走 ABORT/RESET。等待不持 worker 所需的锁。

HYBRID 故障后默认结束失败流；选择 CPU_ONLY 必须新建流并记录模式切换。重放只在保存完整原始输入且显式标记 replay 时允许。进程信号先转成可同步处理的事件，不在信号处理器里调用库/DMA/析构。

## 3. 指标与可观测性

| 子模块 | F：验收指标 | D / M：测量项 |
|---|---|---|
| M4.S01 | 不匹配包启动拒绝；CPU 两模式设备 open 次数=0 | 启动时间和加载峰值内存 TBD-05/09 |
| M4.S02 | 每 stream 同时操作线程数=1；注册确实生效；finish 一次 | ORT sequential/inter-op=1；intra-op=1/2 对照，实际性能待测 |
| M4.S03 | 不阻塞于 PL；period 及时归还；停止可唤醒 | AudioWorker CPU/等待时间、period hold p99 |
| M4.S04 | chunk 状态有序；旧 generation 发布数=0；RESET 后 ACK 次数正确 | decode/Fbank/CTC、输入 ready→结果可用，TBD-09 |
| M4.S05 | 返回成功时所有输出有效；失败无半输出；lease 不提前释放 | full call=校验/pack/submit/wait/unpack 等实际区间；不重加重叠时间 |
| M4.S06 | EOF final 恰一次；旧流 final 不冒充新流 | partial/final 延迟、日志丢弃数、队列高水位 |
| M4.S07 | 无 join 锁环；失败清理无悬空资源；模式变更可追溯 | 重建/停止延迟与内存残留 TBD-05/09 |

总内存拆为模型/arena/state/软件池/DMA/线程栈；RSS 与 DMA 用户映射去重。RTF、CER、连续负载目标、长稳时长均由既有 TBD-08/09 冻结；双核不构成任意两线程实时保证。

## 4. 实施顺序

S01/S02 最小 ARM32 session 与 Custom Op → S05 CPU Ref → S04 文件输入 → S03/S06 MIC CPU_ONLY → S05 真 DMA → S07 故障/关闭 → HYBRID 全模型。接口 mock 先覆盖 submit 前、WAIT 中、完成未发布时三类取消点。

## 规范需求与验收入口

本模块实现受以下父规格规范性需求约束；内部参考结构不能替代它们：

[M04-ERR-001](../04_ASR_RUNTIME.md#m04-err-001)、[M04-ERR-201](../04_ASR_RUNTIME.md#m04-err-201)、[M04-FR-001](../04_ASR_RUNTIME.md#m04-fr-001)、[M04-FR-002](../04_ASR_RUNTIME.md#m04-fr-002)、[M04-FR-003](../04_ASR_RUNTIME.md#m04-fr-003)、[M04-IF-001](../04_ASR_RUNTIME.md#m04-if-001)、[M04-IF-002](../04_ASR_RUNTIME.md#m04-if-002)、[M04-IF-003](../04_ASR_RUNTIME.md#m04-if-003)、[M04-TM-001](../04_ASR_RUNTIME.md#m04-tm-001)、[M04-TM-002](../04_ASR_RUNTIME.md#m04-tm-002)、[M04-TM-003](../04_ASR_RUNTIME.md#m04-tm-003)、[M04-TM-004](../04_ASR_RUNTIME.md#m04-tm-004)、[M04-TM-005](../04_ASR_RUNTIME.md#m04-tm-005)、[M04-TM-006](../04_ASR_RUNTIME.md#m04-tm-006)、[M04-TM-007](../04_ASR_RUNTIME.md#m04-tm-007)、[M04-TM-201](../04_ASR_RUNTIME.md#m04-tm-201)、[M04-TM-202](../04_ASR_RUNTIME.md#m04-tm-202)。

每个 S ID 到 Requirement/Test 的逐项关系见[需求追踪](../../verification/REQUIREMENTS_TRACEABILITY.md)；上下游类型和所有权以[公共合同](../00_INTERFACE_CONTRACT.md)为准。所有实现验证仍为 NOT_RUN。

### 线程适配补充

ORT工作线程调用Compute时借用本次RunContext，不使用Inference线程TLS；stream只由Inference Worker操作。WAIT_EXPIRED无论来自wait还是cancel_and_drain都不是清理完成，Compute等待安全终态/明确OFFLINE隔离并收回借用后才退出。空输入EOF走父规格空final路径，不调用Decode/尾补静音。

S06结果入队与control投递在共同run_control短同步域内线性化，检查pending/generation并更新final_once；不在此锁内调用慢速sink或等待DMA。仅做一次无锁generation检查不能代替该发布合同。
