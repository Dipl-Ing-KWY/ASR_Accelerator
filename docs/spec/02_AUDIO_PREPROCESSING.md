# M2 — Audio Preprocessing Specification

> v0.4 · 2026-11-15 · PS / ARM32 Linux · 连续音频处理与 sherpa 特征配置

导航：[总体设计](../OVERALL_DESIGN.md) · [接口契约](00_INTERFACE_CONTRACT.md) · [M1](01_AUDIO_CAPTURE.md) · [M3](03_MODEL_PREPARATION.md) · [M4](04_ASR_RUNTIME.md) · [测试计划](../verification/TEST_PLAN.md)

## 工程阅读入口（统一质量结构）

| 质量项 | 本模块的明确答案 / 权威位置 |
|---|---|
| Overview & Scope | PCM到连续模型采样；不拥有sherpa stream；原第1节保留 |
| Dependencies & Architecture | M5 period→M2→M4；M3提供feature配置；内部 6项：lease、normalize、resample、queue、epoch、feature |
| Interface Specification | [公共类型/端口/API](00_INTERFACE_CONTRACT.md)是权威，本文既有接口/格式章节细化本模块 |
| Functional Requirements | 正文M02-FR/IF/TM/NUM/ERR编号；旧编号只作兼容别名 |
| Timing & Concurrency | 正文v0.2行为章节的FSM/事件；本次补充关闭边界分歧 |
| Memory & Dataflow | 正文布局/生命周期及[子模块实现](implementation/02_AUDIO_PREPROCESSING_IMPL.md)的角色/容量表 |
| Configuration & Parameters | 本文末配置状态表；状态与运行时可变性分开 |
| Performance & Resource | 原预算章节及实现指标；F为期望、D为公式、M为待测，不填假结果 |
| Verification & Acceptance | [逐项追踪](../verification/REQUIREMENTS_TRACEABILITY.md)与[测试执行合同](../verification/TEST_PLAN.md)；NOT_RUN |
| Open Issues & Risks | P1-002、P2-003；整段/随机切分PC/ARM对照；影响M4状态与延迟；[TBD登记](../decisions/ARCHITECTURE_DECISIONS.md)不因本次修订关闭 |

## 1. 范围与执行归属

M2 负责 PCM 到模型音频输入的语义：格式检查、归一化、单声道处理、连续重采样、WaveBlock 队列、特征参数和参考验证。V1 采集 48 kHz、模型输入 16 kHz 为已有目标；实际配置必须在 TBD-01/03 核对。

<a id="m02-fr-001"></a>
**M02-FR-001**（兼容别名 `M2-001`）：V1 线程路径为 `Audio Worker: PcmPeriod → 独立 PCM/float buffer → 连续重采样 → WaveBlock queue`；`Inference Worker: dequeue → sherpa waveform API → 内部在线 Fbank → Decode`。Fbank 语义属于 M2，运行对象由 M4 独占。不能要求 sherpa 的 waveform API 接受已算好的 Fbank，也不能在两个线程对同一 stream 调用输入和 decode 而默认线程安全。

## 2. 输入输出和生命周期

输入为 [M00-IF-003 PcmPeriod](00_INTERFACE_CONTRACT.md)。M2 检查 epoch、sequence、样本数量、长度、采样率和有效位宽；只在 M5 授予消费权时读取 DMA period。复制出软件独立存储后及时归还 period，禁止在其重新被 DMA 覆盖后保留裸指针。

输出为 [M00-IF-004 WaveBlock](00_INTERFACE_CONTRACT.md)，独立存储一直有效到 Inference Worker 消费完毕。内存池可复用，但释放责任唯一；队列入队/出队必须具有明确的线程同步。

<a id="m02-num-001"></a>
**M02-NUM-001**（兼容别名 `M2-002`）：有符号 W 位 PCM 先验证符号扩展，再按 `2^(W-1)` 归一化为 float32；不能把 24-bit 右对齐数据除以 `2^31`。若源改为无符号或左对齐，必须版本化格式并先转换；无效格式直接拒绝。

## 3. 连续重采样

<a id="m02-num-002"></a>
**M02-NUM-002**（兼容别名 `M2-003`）：使用带低通滤波的流式重采样器，跨 period 保留滤波历史和分数相位。不能把 48→16 kHz 实现为直接每三个样本取一个，也不能每个 period 重建滤波器。

输入采样率、输出采样率、滤波器参数/实现版本、边界扩展、尾部 flush、延迟与时间戳补偿必须固定为配置。PC 和 ARM32 使用同一算法/参数；允许的浮点差异 TBD-08。若 sherpa 路径还有内置重采样，必须关闭重复转换或通过输入采样率保证其不重复处理。

重采样输出计数来自累积状态，而非每段独立四舍五入。首末样本时间记录滤波延迟定义，不伪造与原采样完全零延迟对齐。输出总样本数/边缘行为根据选定实现定义，不凭理论比率替代实际 filter flush 规则。

## 4. 特征与 Chunk 契约

<a id="m02-if-001"></a>
**M02-IF-001**（兼容别名 `M2-004`）：从 M3 manifest 获取模型采样率、Fbank 维数、窗长/帧移、窗函数、dither、能量/预加重、频率范围、归一化、snip_edges 等所有实际生效参数；哪些参数由 sherpa 固定、哪些可配置必须记录。**这些具体数值均 TBD-01**，不从其他 Zipformer 模型套用。

<a id="m02-if-002"></a>
**M02-IF-002**（兼容别名 `M2-005`）：PCM period、WaveBlock、Fbank frame、模型 chunk 是四种单位。M2 可以任意合法拆分 WaveBlock，M4 必须按 sherpa readiness 驱动推理；不得每收到一次 DMA period 就强制跑一个 encoder chunk。模型 chunk、shift、right context 和尾帧规则由 M3 决定。

V1 不承诺外部特征注入 API。若需要导出 Fbank 作 Golden，应增加测试用途的只读 dump 或使用匹配版本的同源参考实现；这不改变生产线程所有权。

## 5. 队列与状态

```text
STOPPED → STARTING → RUNNING → DRAINING → STOPPED
                        ↓ discontinuity/error
                   RESETTING → 新 epoch → RUNNING
```

<a id="m02-tm-001"></a>
**M02-TM-001**（兼容别名 `M2-006`）：WaveBlock 队列必须有容量上限，以音频样本时长和字节数同时表示，容量 TBD-05。离线 WAV 模式可阻塞生产者；实时 I²S 模式不能靠阻塞软件停止 ADC。实时队列满时使旧 epoch 失效，丢弃所有尚未消费的旧块和本次未入队块，走第 9 节重新开始握手，不自行保留一部分积压块拼接。

<a id="m02-err-001"></a>
**M02-ERR-001**（兼容别名 `M2-007`）：正常 EOF 按固定重采样 flush 策略输出尾样本，再发一次 end_of_input；M4 执行 sherpa input-finished/尾部 decode。错误 discontinuity 与正常 EOF 不同，不能用补零或重复最后帧掩盖。若模型要求尾部补充静音，补充量及是否计入时长须来自固定配置且单独标记。

## 6. 错误和线程安全

输入格式变化、非法 sample_count、sequence 跳变、NaN/Inf、内存不足、队列超限必须有错误码、epoch 和计数。M2 不恢复 DMA；它通知 M5/M4 并清理自己的队列和重采样状态。停止时唤醒阻塞的生产者/消费者，防止析构等待死锁。

Audio Worker 不持有运行时大锁等待 PL，不等待完整识别结果才归还 DMA period。阻塞开销、队列高水位与不连续次数必须可观测。

## 7. 预算与交付

CPU 时间拆分为读取/复制、格式转换、重采样、队列开销；Fbank 时间在 Inference Worker 下独立计入，避免双算。队列内存约为 `排队样本数 × sizeof(float32) + 元数据`，实际缓冲复用峰值须测。延迟/峰值内存/最大稳定负载 TBD-05/09。

交付包括固定前处理配置、重采样参考、队列接口、PCM/重采样/Fbank dump 工具和跨平台比较报告。可复用 sherpa 相关实现，但必须绑定 commit 与许可。

## 8. 验证与开放项

**T-PRE-01**：同一 PCM 整段与随机 period 切分后的重采样样本、特征帧数、时间映射一致到预定容差；覆盖正负满量程、静音、脉冲、扫频、短于一个 frame 的输入、EOF。

**T-PRE-02**：PC/ARM32 对同一输入配置比较 float/Fbank；模拟队列满、采集缺口、重启和停止，确认旧 epoch 不进入新流，DMA period 无悬空引用。允许误差为 TBD-08，在测试前冻结。

详见 [验证计划](../verification/TEST_PLAN.md)。模型参数 TBD-01，MIC/采样格式 TBD-03，队列容量 TBD-05，容差 TBD-08，延迟预算 TBD-09 统一登记于 [开放项](../decisions/ARCHITECTURE_DECISIONS.md)。

## 9. v0.2 连续性与线程事件算法

### 9.1 一次 period 的处理事务

<a id="m02-tm-002"></a>
**M02-TM-002**（兼容别名 `M2-101`）：M2 为当前 capture_epoch 保存 `expected_period_seq, expected_source_index, output_index`，三者只在明确处理步骤成功后前进。默认新 epoch 均从 0 开始。算法为：

```text
acquire(period)                 # M5授予CPU消费权，持有lease
validate(epoch, seq, index, bytes==4*sample_count, format)
if invalid: release_lease_once; invalidate_epoch; return
copy_to_owned_pcm()             # 拷贝完成前不能归还/重新挂DMA
release_lease_once()
normalize_and_resample_continuously(owned_pcm)
construct_owned_WaveBlocks(epoch, output_index)
publish_blocks_or_invalidate_epoch()
```

seq 必须等于 expected seq，first_sample_index 必须等于 expected source index；重复、缺失或倒序均为 discontinuity，不重播重复 period。样本索引前进 sample_count；输出索引只按实际重采样输出数量前进，不每 period 按采样率比四舍五入。复制失败也必须 release 一次并明确失败，不继续使用残缺 PCM。

### 9.2 重采样状态与块发布

<a id="m02-tm-003"></a>
**M02-TM-003**（兼容别名 `M2-102`）：每个 epoch 一个 resampler context，连续调用顺序与 source_index 相同。跨 period 保留滤波历史/相位；pending output 可能为零，零输出不是丢样。输出 WaveBlock 的 `[first_model_sample_index, first+sample_count)` 必须连续且无重叠；DATA 块 sample_count>0，EOF/RESET 是控制事件而不是零长音频。

队列元素在 publish 后不可修改；消费者处理完才归还软件存储。队列 push/pop 在同一短锁/等价同步域线性化：若 pop 先发生则生产者可用释放容量；若 push 先观察到满，实时模式立即启动 invalidation，不依赖一次未同步的“再看一眼”。拆成多个块的一个 period 若部分已入队后失败，整个旧 epoch 失效，不仅丢最后一块。

### 9.3 RESET 优先控制通道

<a id="m02-tm-004"></a>
**M02-TM-004**（兼容别名 `M2-103`）：控制事件 `RESET(epoch, reason)`、`STOP_ABORT` 和 ACK 不能放在可能已满的数据队列后面。使用独立有界控制槽/事件位，至少保证一个 reset 请求不会因数据队列满而丢失；重复 reset 合并为一次并保留首因/辅助原因。

重启顺序为：标记 old epoch 无效并停止发布 → 请求 M5 停旧采集 → 清未消费旧 WaveBlock → 通知 M4 取消/排空在途推理并销毁旧 stream → M4 返回 RESET_ACK → 确认 M5 旧 DMA 停机 → M5 预留新 capture_epoch但不启动 → M2重置/绑定、M4建立新stream并READY → M5预挂period并允许M1启动。ACK和新stream READY前不得开始新采集。等待 ACK 不持有队列锁或驱动回调锁。

M4 已取走的旧块不能强制 free；其存储由消费者最终 release，结果按 stream_generation 失效。队列清空只释放队列仍拥有的块。V1 重启期间暂停采集，不积攒一条不受限的“待新 epoch 音频”旁路。

### 9.4 EOF、stop 与错误的先后

<a id="m02-tm-005"></a>
**M02-TM-005**（兼容别名 `M2-104`）：同一判定点优先级 `STOP_ABORT/RESET > EOF > DATA`。正常 EOF：先处理最后一个合法 DATA → resampler.flush 一次 → 发布尾 DATA → 在数据队列的有序位置发布 EOF；EOF 必须排在尾数据之后，不能走 RESET 的抢占通道。离线输入可阻塞等待队列容量，用户 graceful stop 的尾部等待使用已配置期限，到期转显式 abort，不伪装正常 final。

EOF 携带 `epoch, total_source_samples, total_output_samples`；相同 EOF 重复到达幂等，EOF 后新 DATA 拒绝，除非新 epoch。RESET 不调用旧 resampler.flush、不补零、不发旧流正常 EOF。模型若要求尾部补静音，M4 单独执行 manifest 规定操作并标注 synthetic，不改变真实源时长。

### 9.5 状态表与可复现轨迹

<a id="m02-fr-002"></a>
**M02-FR-002**（兼容别名 `M2-105`）：

| 状态 | 接受的事件 | 下一行为 |
|---|---|---|
| STOPPED | 绑定新 epoch + 配置完成 | RUNNING，清计数 |
| RUNNING | 合法 period | 复制→归还→连续转换→入队，状态不变 |
| RUNNING | 正常 EOF | DRAINING，flush/尾 DATA/EOF 各一次 |
| RUNNING/DRAINING | reset/错误/立即停止 | RESETTING，旧 epoch 失效，执行 M02-TM-004 |
| DRAINING | 尾事件全部发布 | STOPPED，保持总数供报告 |
| RESETTING | M4 ACK 且 M5 停机完成 | 允许新 epoch 或保持 STOPPED；旧 DATA 一律拒绝 |

T-PRE-03 使用记录 `period_seq/source_index/output_index/epoch/lease_count` 的确定性轨迹，分别安排 pop 与 full 检查、EOF 与 RESET、拷贝异常与 release、RESET 与在途推理完成的先后，验证输出数量、顺序和每个对象恰释放一次。实际 filter 参数/容差仍来自 TBD-01/08。

## 10. v0.3 子模块实现与指标

[M2 子模块实现设计](implementation/02_AUDIO_PREPROCESSING_IMPL.md) 将本模块拆为 6 个可交接单元（M2.S01～M2.S06），给出源码目标、API/端口、状态与存储所有者、具体算法、实施顺序和逐项验收指标。它收敛首版内部实现选择，不改变本文已定义的边沿、数值和异常合同。

实现时同时读取[联合参数与指标入口](implementation/00_IMPLEMENTATION_INDEX.md)，按同一 profile 生成常量、接口和测试配置。功能硬约束、参数推导值与待实测门槛分别记录。PCM 到 WaveBlock/EOF 已通过合成配置的本机整链验证。PC 原模型验证使用 8 kHz WAV 经 M2 生成连续 16 kHz WaveBlock，并与 sherpa 的实际特征配置及原始 WAV 流式识别结果对照。ARM32 与实板录音待验收。[合成整链](../../reports/P2-004/20261118-host-bridge-final/summary.md) · [原模型 PC 桥接](../../reports/P1-002/20261118-pc-asr-baseline/summary.md)

## 11. 审查补充与配置状态

| 分类 | 状态 / 可变性 | 依据、前置与影响 |
|---|---|---|
| 用户架构与职责 | Fixed；不允许内部实现改变边界 | 公共合同第12节；PCM到连续模型采样；不拥有sherpa stream |
| 逻辑API/协议、本文行为 | Proposed Contract；同版本profile内必须兼容 | 先生成共同header/package与负例，TBD-07冻结；不等同于实测通过 |
| 本模块参数 | 重采样库/filter/容差与feature：TBD-01/08；queue容量TBD-05；实时/离线模式只建流时选 | P1-002、P2-003；整段/随机切分PC/ARM对照；影响M4状态与延迟 |
| 内部结构/周期 | Proposed参考；选择后绑定profile；不得随运行任意改 | 53个S ID保留；替代代码必须通过同一接口/数值/异常测试 |

### 音频事件与重启门槛

<a id="m02-if-201"></a>
**M02-IF-201**：DATA/EOF/RESET/ACK 使用公共 tagged AudioEvent。DATA 的 sample_rate_hz 必须等于本流 manifest 的模型输入率；索引单位为该率下的真实输出样本，不硬编码16k。EOF 的 total_source/output 必须与累计值一致，否则按 discontinuity 结束旧流；没有源样本时不得凭 resampler flush 生成 DATA。归一化是 f32 数值合同，正满量程经舍入可能为1.0，不以理论实数区间误判。

<a id="m02-tm-201"></a>
**M02-TM-201**：恢复后重新采集的唯一顺序为：旧流 RESET_ACK 且 M5 停写完成 → M5 预留新 capture_epoch但不启动 → M2 绑定并重置 resampler/计数 → M4 新 stream READY → M5 预挂period并允许M1 START。任一配置/READY失败保持STOPPED，不开启无消费者的采集旁路。控制槽合并同epoch请求，不覆盖首因；ACK request_id/old_epoch不匹配时无重启副作用。

验证：T-PRE-03/T-RUNTIME-03 用事件 barrier 安排 ACK、DMA停机、stream READY 的所有先后及失败，观测 START。只在三条件全部满足后出现一次新 START；零样本 EOF 无 DATA，尾部/源计数完全相符。
