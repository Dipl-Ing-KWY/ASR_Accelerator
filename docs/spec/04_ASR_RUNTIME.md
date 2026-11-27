# M4 — ASR Runtime Specification

> v0.4 · 2026-11-15 · ARM32 Linux / sherpa-onnx / ONNX Runtime Custom Op  
> 构建、Custom Op 注册与真实模型运行均尚未验证。

导航：[总体设计](../OVERALL_DESIGN.md) · [接口契约](00_INTERFACE_CONTRACT.md) · [M2](02_AUDIO_PREPROCESSING.md) · [M3](03_MODEL_PREPARATION.md) · [M5](05_SHARED_MEMORY_DMA.md) · [测试计划](../verification/TEST_PLAN.md)

## 工程阅读入口（统一质量结构）

| 质量项 | 本模块的明确答案 / 权威位置 |
|---|---|
| Overview & Scope | 会话/stream/CustomOp/结果；不编程DMA；原第1节保留 |
| Dependencies & Architecture | M2→M4→M5，M3 manifest；唯一stream owner；内部 7项：loader、adapter、AudioWorker、InferenceWorker、CustomOp、publisher、supervisor |
| Interface Specification | [公共类型/端口/API](00_INTERFACE_CONTRACT.md)是权威，本文既有接口/格式章节细化本模块 |
| Functional Requirements | 正文M04-FR/IF/TM/NUM/ERR编号；旧编号只作兼容别名 |
| Timing & Concurrency | 正文v0.2行为章节的FSM/事件；本次补充关闭边界分歧 |
| Memory & Dataflow | 正文布局/生命周期及[子模块实现](implementation/04_ASR_RUNTIME_IMPL.md)的角色/容量表 |
| Configuration & Parameters | 本文末配置状态表；状态与运行时可变性分开 |
| Performance & Resource | 原预算章节及实现指标；F为期望、D为公式、M为待测，不填假结果 |
| Verification & Acceptance | [逐项追踪](../verification/REQUIREMENTS_TRACEABILITY.md)与[测试执行合同](../verification/TEST_PLAN.md)；NOT_RUN |
| Open Issues & Risks | P1-003/004、P5/P6；ARM32注册/生命周期和全模型；影响M2/M5；[TBD登记](../decisions/ARCHITECTURE_DECISIONS.md)不因本次修订关闭 |

## 1. 职责与模式

M4 负责会话创建、模型与 tokens 加载、Streaming State、sherpa 的在线特征/CTC 解码调用、Custom Op、线程协作和结果输出。DMA 地址/寄存器只由 M5 处理。V1 不实现 Custom Execution Provider、通用调度器或在线图分区。

| 模式 | 模型与后端 | 用途 |
|---|---|---|
| CPU_ONLY | 未改写原始模型 + CPU EP | 正确性、性能基线、重建流后的回退 |
| CUSTOM_REF | 改写模型 + Custom Op 的 CPU Reference | 验证静态图变换和接口 |
| HYBRID | 改写模型 + PL Custom Op + 其余 CPU 算子 | 硬件集成与全路径比较 |

<a id="m04-fr-001"></a>
**M04-FR-001**（兼容别名 `M4-001`）：模式在 stream/session 建立时确定。HYBRID 失败不能在保留部分已变更状态的同一 chunk 中静默切回原图。恢复路径为失败 stream 终止/标记中断、清状态、可选择 CPU_ONLY 新建 stream；如要完整重放，必须保留完整原始输入并记录 replay。

## 2. ARM32 构建门槛

<a id="m04-if-001"></a>
**M04-IF-001**（兼容别名 `M4-002`）：M0 必须形成版本矩阵：内核/BSP、rootfs libc、ARMv7 hard/soft-float ABI、编译器/sysroot、NEON 选项、sherpa commit、ORT version/build flags、Custom Op API version、链接方式和依赖。ARM64 包不能用于双核 A9；不假设最新 ORT 或预编译 sherpa 已支持所需 ARM32 配置。

先运行最小 ARM32 Custom Op，再加载原始模型，最后加载改图模型。注册点必须位于实际 sherpa 创建目标 ORT session 的路径，不能只在未被使用的 SessionOptions 上调用注册。若需补丁，记录最小修改及上游 commit；不能以“库能加载”代替“模型中的自定义节点已成功执行”。

## 3. 初始化与对象生命周期

启动顺序：读取配置 → 校验模型/manifest/hash → HYBRID 查询 M5 硬件能力/身份 → 注册 Custom Op → 创建 ORT/sherpa 会话与 stream → 配置前处理 → 创建有界队列/worker → 开始采集或 WAV 输入。

<a id="m04-tm-001"></a>
**M04-TM-001**（兼容别名 `M4-003`）：Custom Op library/domain/算子对象必须活到相关 session 销毁之后，具体依固定 ORT API 管理。构造失败应逆序释放；停止时先停生产者、通知输入完成或取消、等待所有在途作业退出、再释放 stream/session/Custom Op/M5 资源。禁止有 DMA 在途时析构可达 Buffer。

依据：[ORT Custom operators](https://onnxruntime.ai/docs/reference/operators/add-custom-op.html)。运行时 API 选择须以 TBD-02 的固定版本为准，不假定某个新版轻量接口可在目标环境使用。

## 4. 双核多线程

<a id="m04-tm-002"></a>
**M04-TM-002**（兼容别名 `M4-004`）：Linux SMP，Audio Worker 负责采集消费/重采样，Inference Worker 独占同一 stream 的 waveform 输入、状态、decode 和结果生成。Fbank 在 Inference Worker 的 sherpa 路径执行。第一版不绑定 CPU affinity，不为音频独占一核。

ORT 配置实验为 `ORT_SEQUENTIAL`、`inter_op_num_threads=1`、`intra_op_num_threads=1` 与 `2` 两组；记录实际生效值。ORT 内部 worker 加上应用线程可能超过两个可运行线程，必须测争用，不能把双核等同于两个完全独立的流水级。

<a id="m04-tm-003"></a>
**M04-TM-003**（兼容别名 `M4-005`）：PL 等待为可超时的中断/阻塞等待，不忙轮询。Audio Worker 不持有 inference/session 锁等待 PL；M5 的在途独占锁不得反向依赖 Audio Worker。可重叠下一段音频准备与当前推理，单流相邻 encoder chunk 依赖状态，不允许无依赖证明地并行执行。

## 5. 流式状态与结果

<a id="m04-fr-002"></a>
**M04-FR-002**（兼容别名 `M4-006`）：按 M3 指定的状态初值/形状/更新顺序建立流。循环消费 WaveBlock，调用 waveform 输入，再在 sherpa readiness 成立时解码；正常 EOF 通知输入结束并按固定尾部策略 drain。endpoint、discontinuity、显式 reset 分别记录，不把采集缺口当正常句末。

CTC blank、tokens、重复折叠、解码方式和 endpoint 参数必须与 CPU 基线一致。不得混用 Transducer 的 decoder/joiner 配置。结果对象包含 stream/epoch、文本、partial/final、输出 monotonic 时间、所依据的最后音频 sample index；词级时间戳仅在模型/接口支持且语义已验证时提供。

<a id="m04-err-001"></a>
**M04-ERR-001**（兼容别名 `M4-007`）：Streaming State 仅在成功的 chunk 后提交。Custom Op/ORT 错误可能使中间状态不可恢复，须丢弃该流；除非实现了经过验证的状态快照/回滚，不声称可以原地重试同一 chunk。

## 6. Custom Op 调用合同

一次调用依次完成：校验边界 shape/dtype/量化/版本 → 按 manifest 获得输出 shape → 分配 ORT 输出 → 获得 M5 Buffer → pack/stage 输入和权重 → submit → wait 联合完成 → unpack/copy 输出 → 释放引用。

<a id="m04-if-002"></a>
**M04-IF-002**（兼容别名 `M4-008`）：Custom Op `Compute` 语义为同步返回；返回成功前输出必须有效，不向 ORT 暴露仍由 DMA 写入的内存。V1 允许 ORT Tensor 与 DMA Buffer 双向复制。不能将 ORT allocator 的普通内存直接作为 DMA 地址。

<a id="m04-if-003"></a>
**M04-IF-003**（兼容别名 `M4-009`）：输入/输出支持清单来自 M3，不将概念性单输入 C++ 示例硬编码为所有 block 的接口。输出大小、溢出、未支持 shape、NaN/非法量化参数、部署身份错误在提交前拒绝。运行时不得把不认识的 shape 自动发送给 FPGA。

## 7. 错误与可观测性

启动失败给出实际不匹配项；设备 busy 可以有界阻塞；DMA/compute/timeout 按 M5 恢复完成后报告原错误，不能只报告“识别失败”。日志字段至少包括模式、构建 ID、stream/epoch/chunk、job/work、排队时间、前处理/推理/CTC 时间、复制量、DMA/PL 等待、错误码。

输出日志与 profiling 必须可关闭，并在 Benchmark 中区分计时开销。不得因同步写日志阻塞实时采集而将丢样归因于计算性能。

## 8. 预算、验收与开放项

模型/ORT arena/状态/线程栈/RSS、DMA pool、音频队列分开记录；CPU 时间、RTF、延迟和收益均 TBD-05/09。原模型与改图 Reference 验证先于板级硬件替换。

验收：[T-RUNTIME-01/02、T-E2E-01/02](../verification/TEST_PLAN.md)。必须覆盖最小 Custom Op 真实执行、两种 ORT 线程配置、长流/短流/EOF/reset、重复建销 session、HYBRID 出错重建 CPU 流、内存稳定性。精度门槛 TBD-08；ARM32 依赖与注册点 TBD-02。详细性能方法见 [Benchmark](../verification/PERFORMANCE_BENCHMARK.md)。

参考 API 可从 [sherpa-onnx C API 源码](https://github.com/k2-fsa/sherpa-onnx/blob/master/sherpa-onnx/c-api/c-api.h) 核对；此链接用于定位接口，部署须固定 commit。

## 9. v0.2 运行事件与同步语义

### 9.1 唯一 stream 所有者

<a id="m04-tm-004"></a>
**M04-TM-004**（兼容别名 `M4-101`）：Inference Worker 是唯一可操作 sherpa stream/decoder/state 的线程；控制线程只投递事件，不能直接调用 reset/destroy。每个异步结果绑定 `(capture_epoch, stream_generation, chunk_seq)`。恢复或销毁将 generation 递增，旧 generation 的结果即使后端成功也不得作为新流文本发布。

V1 默认自动 endpoint reset **关闭**，连续输入仅产生 partial，正常 EOF 后产生一次 final。若启用 endpoint，必须由版本化 adapter 明确最后消费的音频索引和未消费音频保留方法，并通过测试后启用；不能用尚未验证的 reset API 静默丢弃已经 feed 的未来音频。

### 9.2 Worker 循环与状态提交

<a id="m04-tm-005"></a>
**M04-TM-005**（兼容别名 `M4-102`）：以逻辑 API 表述以下顺序，实际 sherpa API 名称由 TBD-02 适配；不可交换事件优先级：

```text
loop:
  service_priority_control()         # RESET/ABORT优先，不等数据队列空
  item = dequeue_ordered_audio()
  if item.epoch != active_epoch: release(item); continue
  if DATA:
      validate_contiguous_indices()
      AcceptWaveform_once(item)
      release(item)                  # 若API保留指针，须等其明确不再引用
  if EOF and total_real_samples == 0:
      publish_empty_final_once(); enter_FINISHED(); continue
  if EOF:
      apply_declared_tail_once()
      InputFinished_once()
  while IsReady():
      check_generation_and_control()
      Decode_one_step()              # 可能同步进入PL Custom Op
      if error or generation_changed: invalidate_and_recover(); break
      commit_chunk_seq_and_state_visibility()
      publish_partial_with_audio_index()
  if EOF and drain_complete:
      publish_final_once(); enter_FINISHED()
```

readiness=false 即停止当前 decode 循环，不 busy-spin。一次 DATA 只 feed 一次；模型所需 chunk 与队列块不同，不能把一个 DATA 当一个 Decode。库内部可能提前修改 state，因此“commit”指对外认可该步结果；错误时销毁整个 stream，不假定有可回滚的旧 state。

### 9.3 Custom Op 的同步返回与异常清理

<a id="m04-tm-006"></a>
**M04-TM-006**（兼容别名 `M4-103`）：一次 Compute 的阶段固定为 VALIDATE → ACQUIRE → PACK → SUBMIT → WAIT → UNPACK → RETURN。提交前任一步失败，只释放已持有对象；提交后任一步失败，必须经过 M5 cancel_and_drain/离线隔离确认，再释放该 job 的引用。WAIT_EXPIRED 不是后端失败或释放许可：应继续等待或显式取消，不能直接进入 UNPACK/RETURN。

WAIT 同时等待后端完成和可唤醒的控制事件；控制线程只置 cancellation/reset 标志并唤醒，不操作 sherpa 对象。Inference Worker/其同步 Custom Op 看见该事件后调用取消/排空。因此 RESET 不必等整段 job_deadline 才被处理。无法中断的 CPU decode 可以完成当前调用，但返回后必须先处理控制标志再发布结果；其最长返回时间仍需测量，不能承诺即时停止。

成功条件是 M5 逻辑 job 成功、全部输出 unpack/copy 完成、输出 shape/dtype 正确且 generation 仍有效。Compute 返回后 ORT 输出不得再被 DMA 修改。发生拷贝/分配异常时，上层即使已有部分 ORT 输出也必须得到失败，不能把半输出当成功结果。

每个资源使用唯一 cleanup 路径：session 引用、ORT tensor、DMA lease、job token、工作 pack buffer 分别明确持有者。CPU_ONLY 模式不打开/触碰 PL；CUSTOM_REF 不依赖设备存在；HYBRID 初始化失败不偷偷改变为 CPU_ONLY 并继续同名 Benchmark。

### 9.4 生命周期 FSM 和冲突

<a id="m04-tm-007"></a>
**M04-TM-007**（兼容别名 `M4-104`）：

| 状态 | 事件 | 行为/后继 |
|---|---|---|
| CREATED | 版本/配置/后端初始化成功 | READY；失败逆序清理到 FAILED |
| READY/RUNNING | 同 epoch DATA | feed/decode；状态 RUNNING |
| READY/RUNNING | 正常 EOF | DRAINING，尾处理一次，ready 循环直到无可解码数据 |
| DRAINING | 尾部完成 | FINISHED，发布一次 final；之后 DATA 拒绝 |
| READY/RUNNING/DRAINING | RESET/ABORT/后端错误 | RECOVERING，禁止正常文本发布，处理在途 job，销毁 stream |
| RECOVERING | DMA安全停机/隔离，stream 已销毁 | RESET_ACK；等新 epoch 建 stream，或 STOPPED/FAILED |
| 任意有对象状态 | shutdown | 先停生产者/唤醒等待，再等待工作线程退出，再销毁 session/library/HAL |

已运行 Decode 无法安全中断时，允许它返回，但生成结果先检查 pending reset/generation，再决定是否发布。RESET 与结果完成同时可见时 RESET 优先；EOF 与 RESET 同时可见时不发正常 final。重复 EOF/reset/stop 幂等，不重复销毁或重复发送 ACK。

### 9.5 事件日志与线程验证

<a id="m04-fr-003"></a>
**M04-FR-003**（兼容别名 `M4-105`）：每次 feed/decode/submit/complete/reset/publish 记录事件序号、epoch/generation/chunk/job，保证可从日志证明输入只消费一次、状态顺序、旧结果被抑制和 cleanup 顺序。计时与日志可关闭，但用于验证的事件含义不能变。

T-RUNTIME-03 用可控假后端延迟分别安排 RESET 在 SUBMIT 前、WAIT 中、DMA 已完成但文本未发布时到达；另外覆盖重复 EOF、停止时队列为空/满、CUSTOM_REF 无设备、Compute unpack 失败、wait 返回 WAIT_EXPIRED。逐事件断言而不只比较最后一句文字。

## 10. v0.3 子模块实现与指标

[M4 子模块实现设计](implementation/04_ASR_RUNTIME_IMPL.md) 将本模块拆为 7 个可交接单元（M4.S01～M4.S07），给出源码目标、API/端口、状态与存储所有者、具体算法、实施顺序和逐项验收指标。它收敛首版内部实现选择，不改变本文已定义的边沿、数值和异常合同。

实现时同时读取[联合参数与指标入口](implementation/00_IMPLEMENTATION_INDEX.md)，按同一 profile 生成常量/接口和测试配置。功能硬约束、参数推导值与待实测门槛分别记录；未完成模型/硬件证据的数值仍为 TBD。所有子模块当前尚未实现，文档拆分不代表测试通过。

## 11. 审查补充与配置状态

| 分类 | 状态 / 可变性 | 依据、前置与影响 |
|---|---|---|
| 用户架构与职责 | Fixed；不允许内部实现改变边界 | 公共合同第12节；会话/stream/CustomOp/结果；不编程DMA |
| 逻辑API/协议、本文行为 | Proposed Contract；同版本profile内必须兼容 | 先生成共同header/package与负例，TBD-07冻结；不等同于实测通过 |
| 本模块参数 | 库/编译ABI为TBD-02；mode建流时选；intra-op=1/2为Proposed实验；运行期不得热换模型 | P1-003/004、P5/P6；ARM32注册/生命周期和全模型；影响M2/M5 |
| 内部结构/周期 | Proposed参考；选择后绑定profile；不得随运行任意改 | 53个S ID保留；替代代码必须通过同一接口/数值/异常测试 |

### ORT 工作线程、空流与错误边界

<a id="m04-tm-201"></a>
**M04-TM-201**：Inference Worker 唯一操作 sherpa stream，但 ORT 可以在其内部工作线程调用 Custom Op。Compute 仅使用绑定该次run的线程安全 RunContext、Tensor和M5，不操作sherpa，不依赖Inference线程的thread_local。V1同一stream/session一次仅一个正在执行的run；run开始前安装context，所有Compute返回后才撤销。cancel控制标志/唤醒对所有该run的Compute可见；等待PL独占槽也可取消且受同一截止时间约束。

控制事件投递和结果发布共享短 `run_control` 同步域：控制方在其中置pending reset/abort；发布方在同一域检查pending/generation并将不可变结果放入有界输出队列，final_once也在此更新。该入队是发布线性化点，不能先无锁检查再无条件发布。RESET先取得该同步域则后续旧结果丢弃；结果先发布则属于已发布旧段，随后标interrupted。慢速sink/库调用/DMA等待/queue容量等待均在域外，禁止持此锁调用cancel_and_drain或阻塞入队。

<a id="m04-tm-202"></a>
**M04-TM-202**：READY 或 RUNNING 收到真实样本总数为0的 EOF 时，adapter直接发布一次空文本final并进入FINISHED；不执行Decode、不添加模型尾静音，也不依赖库对空输入的未验证行为。非空EOF按既定InputFinished/尾处理drain；重复EOF幂等。RESET同时可见时优先，不发布旧final。

<a id="m04-err-201"></a>
**M04-ERR-201**：Custom Op 所有异常在注册所用ORT ABI边界内转为明确失败状态，不让C++异常穿越C ABI；保留原M5错误及raw状态。只有所有后端输出、unpack和generation检查成功才返回ORT成功。取消/异常后的run先收回所有Compute借用context的引用，再销毁stream/session；不得因某个worker已返回就释放其他worker仍使用的context。

验证：T-RUNTIME-03 在与Inference不同的mock线程调用Compute，注入取消/异常/迟返回并检查context refs；T-RUNTIME-02/03检查READY空EOF、重复EOF与RESET。Golden为公开run事件账本，空流预期final text为空且Decode计数=0。

## 中文 TTS 扩展的衔接（2026-11-27）

新增 [M9B](09B_SPEECH_MODE_CONTROL.md) 在 M4 之上串行调度 ASR 和独立 M10 引擎；不把本模块的“运行期不得热换模型”改为任意换图。M4 只在原 owner 线程中建立/结束 stream，并向模式控制器交付真实的 Run/引用退出事实；final 与 DMA 安全仍分别判断。常驻 recognizer 跨多轮新 stream 的能力由 P9-T05 专项验证，不能从一次性 `--stdin` CLI 推断。

模型初始化、预热、Decode/Custom Op 也纳入 [M00-TM-301](00_INTERFACE_CONTRACT.md#m00-tm-301) 的互斥范围；播放期间禁止新 ASR Run/采集。恢复时沿用 M2/M4/M5 的新 epoch、RESET/READY 和 EOF 合同，且满足 [M00-TM-302](00_INTERFACE_CONTRACT.md#m00-tm-302)。P9-T05/07 对旧文件/管道输入与既有锁定文本回归；本增补不改变当前 ASR 模型、算子分区或既有验证状态。
