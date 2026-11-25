# M2 子模块实现设计

> v0.2 · 6 个子模块 · [合成配置本机整链验收](../../../reports/P2-004/20261118-host-bridge-final/summary.md)

导航：[实现入口](00_IMPLEMENTATION_INDEX.md) · [M2 行为规格](../02_AUDIO_PREPROCESSING.md) · [M4 实现](04_ASR_RUNTIME_IMPL.md) · [测试计划](../../verification/TEST_PLAN.md)

本轮 C++11 API、重采样源码身份、队列和恢复交接采用[音频实施合同](AUDIO_IMPLEMENTATION_HANDOFF.md)。

> **适用状态：Proposed 实现参考。** 公共合同/父规格定义可观察行为；本文的内部结构和空载周期只约束选择该 reference profile 的实现，不是已测性能或生产冻结。不同内部代码须通过相同接口、数值、ownership 和异常测试。参数证据及状态以父规格配置表和公共合同为准。

## 1. 分工与目录

M2 的纯处理类放在 `ps/app/audio/`，由 M4 Audio Worker 串行调用；队列供 Inference Worker 消费。M2 不创建第二个 stream，也不调用 DMAEngine。以下逻辑 API 为项目包装层合同，库 API 与二进制结构仍由固定版本生成/适配。

| ID | 源码目标 / 职责 | 输入 → 输出 | 任务 / 测试 |
|---|---|---|---|
| M2.S01 | `period_ingest.cc`：lease 与连续性检查 | PcmPeriod + lease → owned PCM | P2-003；T-PRE-02/03 |
| M2.S02 | `pcm_normalizer.cc`：格式解码和归一化 | owned PCM + W → float32 samples | P2-003；T-PRE-01/02 |
| M2.S03 | `stream_resampler.cc`：连续低通重采样 | samples/finish/reset → output spans | P2-003；T-PRE-01/03 |
| M2.S04 | `wave_queue.cc`：有界块池与队列 | owned WaveBlock/control → consumer lease | P2-003；T-PRE-02/03 |
| M2.S05 | `audio_epoch_coordinator.cc`：缺口/EOF/重启协议 | fault/stop/EOF/ACK → 控制事件及状态 | P2-003，P6-001；T-PRE-03 |
| M2.S06 | `feature_contract.cc`：特征配置校验与 dump 元数据 | manifest + runtime effective config → 比对结果 | P2-003，P1-004；T-PRE-01/02 |

## 2. 子模块实现

<a id="m2-s01"></a>
### M2.S01 — PeriodIngest

接口为 `consume(PeriodLease&&, epoch_state) -> OwnedPcm | Error`。进入时验证 bytes=4*sample_count、边界加法、采样率/W、epoch/seq/index；RAII lease guard 保证所有退出路径归还一次。只在 lease 有效时 memcpy 到独立 PCM block，拷贝完成即 release，不持 DMA 指针做重采样。分配失败/格式不符先安全释放再上报 discontinuity。

保存 expected_seq/source_index；成功拷贝和输入接纳后前进，重复 period 不重放。M5 fault 事件优先于同批 completion：未消费旧 epoch 无论数据看似连续均拒绝。测试用可控 lease mock 记录 acquire/release 轨迹，不依赖定时 sleep。

<a id="m2-s02"></a>
### M2.S02 — PcmNormalizer

逐样本以显式 little-endian load32 得到容器位型，按 W 检查 `[31:W]` 符号扩展；避免通过未对齐 `int32_t*` 强转读取。数值除以 `2^(W-1)`，输出 float32，理论范围 `[-1,1)`，但 float32 舍入可能使最大正值成为 1.0，不能据此误报越界或静默削顶。W 的支持范围来自 profile。

先实现标量路径与独立宽精度参考；NEON 仅作为后续优化，须保留同一转换/舍入合同。不得额外 AGC、去直流或增益以改变模型输入。非有限结果、无效 W、符号扩展错误均停止该 epoch。

<a id="m2-s03"></a>
### M2.S03 — StreamResampler

封装固定版本的现有流式带限重采样实现，接口 `push(span, out_sink)`、`finish(out_sink)`、`reset(profile)`。第一版优先适配与 sherpa 前处理可对照的实现；选定源码/commit、tap/滤波参数、相位、边界扩展与 flush 规则后写入 profile，当前 TBD-01/08。不在不同平台各选一个库。

对象拥有 history、全局输入计数、分数相位和输出计数，跨 period 延续；输出取决于累计输入位置，不对每个 block 单独按 Fs 比例取整。采用有理比率 FIR 时，比例由 `gcd(Fin,Fout)` 化简，输出位置/相位以整数推进，tap 系数与边界规则由冻结实现决定；此公式不能代替其尾部定义。每次 push 可以产生零个或多个正长度块，零输出不发布 DATA。

finish 仅一次，正常 EOF 产生尾数据后才发 EOF；RESET 不 flush。输入块可在 push 返回后释放的前提是 adapter 已复制所需 history；若库借用输入，wrapper 必须延长 lease 并在接口里暴露。延迟补偿记录在时间元数据，不改写 source_index 伪装零延迟。

<a id="m2-s04"></a>
### M2.S04 — WaveQueue

用单生产者/单消费者的 mutex + condition_variable + bounded deque，先保障可审计语义。数据块来自预分配有界池，唯一所有权依次为 producer→queue→consumer→pool。容量同时限制 block 数和 sample 总数，不能用可变块绕过样本上限。计数更新与 push/pop 在同一锁内，唤醒在适当解锁点执行。

RESET/ABORT 独立 control slot + generation 标志，不占 DATA 容量；EOF 必须排在所有已接纳 DATA 后，不能走 RESET 的超车路径。实时 push 容量不足返回 FULL 给 S05，不能无限阻塞 ADC；离线模式允许可取消等待。清队列只回收 queue-owned 块，consumer-owned 块等消费者释放。

<a id="m2-s05"></a>
### M2.S05 — EpochCoordinator

状态与优先级继承 M02-TM-002、M02-TM-003、M02-TM-004、M02-TM-005、M02-FR-002。故障动作：标旧 epoch invalid → 通知停止捕获 → 清未消费队列 → 发布 RESET → 等 Inference Worker 停止/回收并销毁流 ACK → 重置 S01/S03 → 请求 M5 新 epoch 并重启。ACK 携带旧 epoch/generation，重复/晚到 ACK 不解锁新一轮恢复。

协调器不持队列锁等待 ACK、DMA 或库调用。控制线程只能投事件，Audio Worker 执行该状态机；ACK 可在独立控制队列到达。正常 EOF 与强制 stop 分开：前者 flush+有序 EOF，后者 RESET/ABORT。实时队列中途发布部分数据再 FULL，整个旧 epoch 的剩余数据失效，不只撤销最后一块。

<a id="m2-s06"></a>
### M2.S06 — FeatureContract

将 manifest 中所有生效字段规范化后与 sherpa adapter 导出的 effective config 比较；不支持读取的库固定项必须有源码位置/commit 证据。发现采样率、dither、snip_edges、窗/移、维数或尾部策略不匹配，在采集启动前失败。

特征 dump 是只读诊断，由 M4 唯一 stream owner 触发，M2 提供对比器。相同 waveform 不再在 Audio Worker 生产 Fbank。记录输入 sample 范围与 frame/chunk 索引映射，禁止将三个计数混用。

## 3. 指标

| 子模块 | F：验收要求 | D / M：具体指标与确定方式 |
|---|---|---|
| M2.S01 | 每 lease 归还一次；无 DMA 指针逃逸；缺口/重复全检出 | copy bytes=4*sample_count；copy/lease hold p99 TBD-09 |
| M2.S02 | 标量输出与冻结参考一致到预设浮点容差；输入格式负例拒绝 | 每输入样本一次转换；转换吞吐 samples/s、CPU ns/sample 实测 |
| M2.S03 | 整段与任意合法分段输出计数相同；数值差异按 TBD-08；finish/reset 各语义唯一 | 比率、history bytes、群延迟来自固定实现；push/flush 时延实测 |
| M2.S04 | 容量永不超限；无 double-free；RESET 满队列仍可达 | 数据内存下限 `4*Q_samples` 加池/元数据；排队音频时长 `Q_samples/Fout` |
| M2.S05 | 新 epoch 首数据只能在旧流 ACK 后；无旧 final 混入 | 恢复时间及 ACK deadline TBD-09，超时保持停止而非假成功 |
| M2.S06 | 不匹配配置启动前拒绝；不重复 Fbank | 特征比较容差 TBD-08；Fbank 时间计入 M4，M2 不重复累计 |

持续负载选型必须满足长期处理速率超过输入速率并验证尾部服务停顿可容纳。`mean_audio_worker_time < P/Fs_capture` 仅是必要的平均能力检查，不保证最坏调度下无丢样；结合 ring free periods、FIFO free slots、queue 高水位及实测调度空窗验收。

## 4. 实施顺序

S01/S02 lease 与格式 mock → S03 分段一致性 → S04 容量和所有权 → S05 精确事件竞争 → S06 与真实 CPU 基线对齐 → ARM32/MIC 集成。并发 tests 使用 barrier/事件注入控制次序，报告在 Host 与 ARM 的实际执行环境。

## 规范需求与验收入口

本模块实现受以下父规格规范性需求约束；内部参考结构不能替代它们：

[M02-ERR-001](../02_AUDIO_PREPROCESSING.md#m02-err-001)、[M02-FR-001](../02_AUDIO_PREPROCESSING.md#m02-fr-001)、[M02-FR-002](../02_AUDIO_PREPROCESSING.md#m02-fr-002)、[M02-IF-001](../02_AUDIO_PREPROCESSING.md#m02-if-001)、[M02-IF-002](../02_AUDIO_PREPROCESSING.md#m02-if-002)、[M02-IF-201](../02_AUDIO_PREPROCESSING.md#m02-if-201)、[M02-NUM-001](../02_AUDIO_PREPROCESSING.md#m02-num-001)、[M02-NUM-002](../02_AUDIO_PREPROCESSING.md#m02-num-002)、[M02-TM-001](../02_AUDIO_PREPROCESSING.md#m02-tm-001)、[M02-TM-002](../02_AUDIO_PREPROCESSING.md#m02-tm-002)、[M02-TM-003](../02_AUDIO_PREPROCESSING.md#m02-tm-003)、[M02-TM-004](../02_AUDIO_PREPROCESSING.md#m02-tm-004)、[M02-TM-005](../02_AUDIO_PREPROCESSING.md#m02-tm-005)、[M02-TM-201](../02_AUDIO_PREPROCESSING.md#m02-tm-201)。

每个 S ID 到 Requirement/Test 的逐项关系见[需求追踪](../../verification/REQUIREMENTS_TRACEABILITY.md)；上下游类型和所有权以[公共合同](../00_INTERFACE_CONTRACT.md)为准。主机数值子项按验收记录登记，连续前处理及 ARM32 结果待验收。

### 事件类型补充

使用公共tagged AudioEvent及first_model_sample_index；EOF总数校验，空源不产生flush DATA。S05按父规格要求等待旧ACK/停写和新stream READY后才允许M5启动；不能先采集再创建消费者。
