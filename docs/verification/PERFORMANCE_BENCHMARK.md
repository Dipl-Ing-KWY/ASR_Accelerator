# Performance Benchmark Specification

> v0.4 · 2026-11-22 · 测量协议与报告模板 · 已有 PC 与 ARM32 CPU_ONLY 探索性基线

导航：[总体设计](../OVERALL_DESIGN.md) · [接口契约](../spec/00_INTERFACE_CONTRACT.md) · [测试计划](TEST_PLAN.md) · [决策与 TBD](../decisions/ARCHITECTURE_DECISIONS.md)

## 1. 目标与比较对象

测量应回答：在固定模型和相同精度下，PL 全路径是否缩短板上 ASR 耗时；瓶颈在计算、复制/DMA、队列、前处理还是 CPU 未迁移部分；1 GB DDR 下是否稳定运行。

| 编号 | 模式 | 作用 |
|---|---|---|
| B0 | PC 原始模型 | 正确性参考；不能直接作为板上加速倍数分母 |
| B1 | ARM32 CPU_ONLY 原始模型，intra-op=1/2 分别记录 | 两组板上 CPU 基线 |
| B2 | ARM32 CUSTOM_REF 改图模型 | 区分改图/Custom Op 包装开销 |
| B3 | ARM32 HYBRID 改图模型，intra-op=1/2 分别记录 | PL 端到端收益 |
| B4 | DMA loopback / 真实工作包 / 单算子 | 隔离启动、传输、计算和拼装开销 |
| B5 | 实时 MIC + 完整应用 | 连续性、积压、响应延迟和长期稳定性 |

领航者已完成 B3 的 2 线程保存 PCM 配对分项。输入窗口 19.115 秒，`CPU_ONLY` 与 `HYBRID` 转写一致，首条非空结果分别为 1.835 秒和 4.319 秒，尾部积压分别为 9.251 秒和 84.290 秒。以驱动完成记录和物理中断核实了 5,760 个 PL work。B3 的 1 线程、输入集和其余指标仍按原门槛验收。[实测及日志](../../reports/P6-002/20261125-navigator-hybrid-ab/summary.md)

在同 PCM、同镜像和双线程下，缓冲区校验优化将带测点 HYBRID 的 HAL 累计区间从 72.705 秒降至 4.697 秒，首条非空结果从 4.425 秒缩短至 2.180 秒，尾部从 87.175 秒缩短至 19.430 秒。优化后同轮 CPU_ONLY 尾部为 9.208 秒，两种模式转写一致并通过 PL 调用独立验证。[分段剖析与复测报告](../../reports/P6-002/20261125-navigator-hybrid-profile/summary.md)

固定 B 模板复用的下一轮配对使用同一 PCM 和两线程。关闭细分测点时，HYBRID 的首条非空结果从 2.190 秒缩短至 2.100 秒，尾部从 19.863 秒缩短至 14.852 秒。每轮的 60 笔投影和 5,760 个物理 work 通过核对，所有中间及最终转写一致。[预打包实板复测](../../reports/P6-002/20261125-navigator-hybrid-prepack/summary.md)

软件、模型、decoder、特征、线程设置、输入音频必须成对一致。仅替换一个算子时还需报告其在 CPU 基线中的时间占比；不能用矩阵峰值吞吐推断完整 ASR 加速倍数。

## 2. 实验清单与复现条件

每次运行先固定以下信息，不齐全则标探索性运行：

- 板卡 revision、SoC part、DDR 配置，Linux/BSP/rootfs、设备树、驱动和 bitstream hash。
- CPU governor/实际频率、PL 时钟及测量来源、温度/散热条件、后台服务和电源；不无依据假定 A9 或 PL 固定频率。
- sherpa/ORT/编译器版本与优化选项、Custom Op ABI、原图/改图/权重/manifest/tokens hash、ORT 优化等级。
- 语料清单/音频 hash、采样率/通道/归一化、chunk/endpoint/尾部策略、文本标准化及 decoder 配置。
- Audio Worker/Inference Worker、ORT intra/inter threads、affinity（V1 默认不绑定）、队列与 DMA 池大小。
- warm-up 方法、测量重复次数、测量时长、统计方式、超时值、日志/profiling 开关；具体数量 TBD-09，不能把单次最快结果当稳定性能。

冷启动和稳态分开。模型加载、Custom Op 注册、pool 分配、首次页错误等归入冷启动；稳态 warm-up 输入不得混入测试集结果。离线回放测推理服务能力，实时 MIC 测系统行为，两类结果不混合。

## 3. 时间戳与区间

主机使用同一 monotonic 时基和明确单位；PL cycles 用已知 PL 时钟换算，主机时间与 PL cycle 不能直接相减。ADC 样本索引可锚定到主机时间，但须报告锚定方式与误差。

| 事件 | 含义 |
|---|---|
| t_capture | 相关音频样本实际采集/可追溯估计的时间；不是默认 IRQ 时间 |
| t_enqueue / t_dequeue | WaveBlock 进入/离开软件队列 |
| t_chunk_ready | sherpa 已有该次推理所需音频/特征及右上下文 |
| t_chunk_begin / t_chunk_end | 一次定义清楚的 encoder/推理调用区间 |
| t_job_submit / t_job_done | M5 逻辑任务接受到所有 work 完成、输出可用 |
| t_work_start / t_pl_done | M6 接受 START 到末输出握手的本地时间 |
| t_text | partial 或 final 文本发布的时间，类型单独记录 |

前处理 Fbank 在 Inference Worker 内执行，报告时单列；不要将其既算进 Audio Worker 又从 ORT/应用总时间中再扣一次。

## 4. 指标的精确定义

<a id="bench-001"></a>
**BENCH-001：离线吞吐 RTF**

`RTF_offline = T_service_wall / D_audio`

`D_audio` 为有效原始输入样本数/采样率，不计人为补充尾静音。`T_service_wall` 从向已初始化应用交付首个输入开始，到尾部 decode/final 结果结束，包括前处理、排队、推理、DMA、CTC；不按真实采样速度 sleep，输入文件 I/O 是否计入必须固定（默认预加载输入，预加载时间单列）。多条语料主结果使用 `ΣT / ΣD`，同时给每条分布。

<a id="bench-002"></a>
**BENCH-002：实时运行**

实时 wall duration 自带音频采集等待，不能把 `全程 wall / 音频时长≈1` 当作算法实时能力证明。报告队列随时间变化、max backlog、discontinuity/dropout、超期 chunk 比例、输入结束后的 drain time、在线结果延迟。可另报处理忙碌区间的 service RTF，但多线程重叠不能直接相加。声称稳态实时必须同时满足冻结工作条件内无丢样、积压不持续增长、延迟门槛通过。

<a id="bench-003"></a>
**BENCH-003：延迟**

- `L_queue = t_dequeue - t_enqueue`。
- `L_chunk = t_chunk_end - t_chunk_begin`，明确是否包含 Fbank/CTC，另报 `t_chunk_ready → 对应结果可用` 的应用区间。
- 结果响应延迟按 `t_text - 与该结果关联的音频边界时间` 计算，区分最后必需样本、句末、首字/partial/final；算法 lookahead 和 endpoint 等待单列。
- `L_job = t_job_done - t_job_submit` 包含所有 work、DMA 等待与组装；完整 Custom Op 延迟还包括其外部 pack/copy/ORT 输出分配。

<a id="bench-004"></a>
**BENCH-004：加速比与数据通路**

`S_e2e = T_B1 / T_B3`，使用相同语料和已注明线程配置的配对时间。另报原图→CUSTOM_REF 的差异和同型单算子的 `T_CPU_op / T_CustomOp_full`，不能以 `T_CPU_op / T_MAC_only` 代替收益。

串行解释模型为 `T_PL_path = T_pack/copy + T_dispatch + T_DMA_in + T_compute + T_DMA_out + T_wait/IRQ + T_unpack/copy`。此式仅在区间不重叠时可加；实际流水线必须报告各阶段区间和端到端 wall critical path，不能重复累计 DMA 与计算重叠时间。M6 cycle 包括本地输入/输出停顿，不等于纯 MAC cycles。

有效 DMA 吞吐为 `有效 payload bytes / 已声明传输区间`；MM2S/S2MM 分别报告。输入权重重复搬运、packet padding、descriptor 和 CPU copy 单列；只报 output bytes 会掩盖带宽成本。记录总 DDR 流量的估计来源，不能把 AXIS payload 自动称为实测 DDR 总流量。

<a id="bench-005"></a>
**BENCH-005：CPU、内存和资源**

CPU 分核、分线程报告 user/system/wait；总 CPU 百分比说明 100% 代表一核还是全双核。内存分别报告 RSS/PSS、ORT arena/Streaming State、DMA 分配、audio ring、CMA/系统余量；去重后给内存账本，不把用户映射 RSS 和物理 DMA 池重复相加。

PL 报 LUT/FF/DSP/BRAM、利用率、实现后 WNS/TNS 与约束频率。仅 timing met 的时钟是通过时序验证的工作点；若未做频率扫描，不把一次实现频率称为最大 Fmax。功耗若无合适仪器或模型仅填 TBD/N/A，并明确估计还是测量。

<a id="bench-006"></a>
**BENCH-006：精度**

`CER = (Σ substitutions + Σ deletions + Σ insertions) / Σ reference_characters`。

文本标准化固定 Unicode、标点、空白、数字/英文等规则，不分别为各后端调规则；空参考语句单独计数并按事先政策处理，不能除零或静默删除。报告原始计数与总字数，不能只平均逐句 CER。最终阈值 TBD-08；模型文件名和公开的其他模型分数不能代替本项目实测。

## 5. 实验执行顺序

1. 先完成 [正确性测试](TEST_PLAN.md)；校验部署身份和输入 hash，采集环境快照。
2. 运行 B1 两个线程配置、B2，再运行同配置 B3；顺序交错/重复，记录 warm-up 和温度漂移，保留每次原始记录。
3. 用 B4 拆解实际 shape 对应的调用与搬运开销；合成大矩阵仅作为补充，不能替代真实小 Tile/频繁调用。
4. 运行 B5，施加定义好的并发负载，观察积压、丢样、超时和资源稳定性。
5. 报告 p50/p95/p99、均值/最大值、样本数及重复次数；样本不足时不宣称尾分位稳定，注明分位估算方法。
6. 只有测得瓶颈后调整单一因素，如线程数、Tile、双缓冲或融合；改变模型/量化/ABI 时重做对应正确性测试。

## 6. 结果模板与决策门槛

| 指标 | CPU_ONLY | CUSTOM_REF | HYBRID | 接受目标 / 证据 |
|---|---|---|---|---|
| CER / 原始编辑计数 | TBD | TBD | TBD | TBD-08 |
| 离线 RTF | TBD | TBD | TBD | TBD-09；RTF≤1 是目标方向，未承诺达到 |
| chunk p50/p95/p99 / N | TBD | TBD | TBD | TBD-09 |
| 端到端加速比 | 基准 | TBD | TBD | 同口径实测；>1 才表示该配置更快 |
| CPU/队列高水位/丢样 | TBD | TBD | TBD | 连续性范围与运行时长预先固定 |
| RSS/PSS/DMA/CMA 余量 | TBD | TBD | TBD | TBD-05，无 OOM/分配失败且余量经评估 |
| full Custom Op / DMA / 本地 PL | N/A | TBD | TBD | 原始阶段时间及重叠说明 |
| LUT/FF/BRAM/DSP/时序 | N/A | N/A | TBD | TBD-06，保存实现报告 |
| 功耗/能耗 | TBD | TBD | TBD | TBD-10，注明估计或测量 |

本表的 TBD 表示未测，N/A 表示该模式不适用，二者不能互换。若 B3 比 B1 慢，应如实报告，并依据搬运/提交/计算占比决定保持 CPU、修改静态分区或进一步融合，不以只展示 MAC 核心结果替代。

## 7. 报告产物

每个 run 未来至少保存环境 manifest、运行命令/配置、原始逐条/逐 chunk 数据、阶段 trace、CER 计数、资源与时序报告、异常日志、结果汇总及解释。统计表必须可由原始记录重算；所有测量门槛在 [TBD 登记表](../decisions/ARCHITECTURE_DECISIONS.md) 关闭后才用于正式验收。

## 8. 子模块指标账本与预算闭合

[实现规格](../spec/implementation/00_IMPLEMENTATION_INDEX.md) 将指标分为 F 功能硬约束、D 参数推导和 M 实测门槛。记录 `target/formula` 与 `observed` 两列；F 中“0 错误”也只是预期，当前实测结果均 TBD/NOT_RUN。

| 范围 | 必须新增的原始计数/区间 | 公式或验收依据 |
|---|---|---|
| M1 | source samples、FIFO drop、AXIS fire、period、快照 timeout | 正常 packet=4P bytes；音频 payload=4Fs bytes/s；丢样/间断按 epoch 统计 |
| M2 | lease hold、copy/normalize/resample/queue 各区间、sample/queue 高水位 | queue 音频时长=Q_samples/Fout；平均服务时间小于 P/Fs 仅为必要条件 |
| M3 | 真正 shape/MAC、packet padding、重复权重搬运、全 job staging bytes | 输出覆盖/work 数与容量从真实表重算，禁止用模型文件大小替代工作集 |
| M4 | init/Fbank/decode/CTC/full Custom Op、generation、结果/日志队列 | 模式和 ORT 线程配置固定，generation 丢弃不计为正常结果 |
| M5 | prepare/issue/armed、TX/RX/PL 事件、逐 work 组装、恢复/隔离 bytes | job 总时延至完整组装后成功；不能到第一个 DMA IRQ 就停止计时 |
| M6 | write/read/START/work_req/ERROR/DONE、busy cycles | 以 pre/post 事件核对周期；busy 包含停顿/STOPPING |
| M7 | load bytes、RAM reads、mac stall、result commits、TX stall、各 FSM 驻留 | 单缓冲互斥阶段相加；读等待与计算等待不能再重复加到总周期 |
| M8 | accepted/committed q、group issues/commits、finalize/result/rsp | `G=ceil(MT*NT/P_LANES)`；`D_GROUP=R_ACC+L_MUL+L_ADD+3`；基线连续 mac 最小间隔 `G*(D_GROUP+1)+1` |

内存分别列出 CPU 模型/arena/state、输入全部 packets、复用 RX Tile、完整私有输出、audio periods、软件池、descriptor/metadata；共享映射去重。片上预算计入 M7 A/B/PARAM、M7 result Tile、M8 accumulator banks、M8 result Tile、向量/beat buffers、ROM/FIFO；BRAM 物理分配碎片不能按纯 payload bits 忽略。

无真实 profile 时只报告符号公式和 synthetic 枚举结果；不得给出确定 MHz、DSP 数、毫秒延迟或加速倍数。P7 可分别选择供数、P_LANES、Tile、staging/复制等单因素优化，但必须重跑影响的正确性和配对完整路径测试。

## 9. 审查后的测量状态

F/D/M指标与Fixed/Proposed/TBD配置状态不同：F中的“0错误”是判据，D中的折叠/串行公式只适用于显式选定的reference profile，M的实际数值仍TBD。work时延包含最后row copy直到组装完成；aggregate与RX分别统计访问和容量。记录deadline触发、恢复监督OFFLINE时刻与真正可回收时刻，不能将OFFLINE响应时间记作DMA已停止时间。

所有性能 requirement 已加入[逐项追踪](REQUIREMENTS_TRACEABILITY.md)。

P1-002 给出 Windows x64 上原模型的探索性 CPU 基线。固定 FLEURS 子集的 8 条语音共 105.22 秒，单线程 sherpa-onnx 完成波形提交、特征、解码和尾处理的两次 RTF 分别为 0.0441、0.0517，CER 均为 19.27%（58/301）。建模、WAV 读取和下载均在计时之外，分母不含尾补。独立 ORT `EXTENDED` CPU EP profile 记录了实际 Fbank 到原模型的 34,074 次节点调用。[PC 指标和节点调用记录](../../reports/P1-002/20261118-pc-asr-final/summary.md)

P1-004 使用同一批 FLEURS 波形在领航者 ARM32 Linux 探索 B1。每档测两遍，单线程和双线程 RTF 分别为 2.0455 和 1.4101，峰值 RSS 分别为 83,708 KiB 和 84,508 KiB。每档 CER 均为 19.27%，且逐句文本与 PC 一致。另以固定 `0.wav` 采集实际 ARM32 会话的逐节点调用和耗时。完整 DMA 和 PL 配对性能由后续任务测量。[板上基线与节点 trace](../../reports/P1-004/20261122-navigator-b1/summary.md)

## 10. 中文 TTS 与切换测量（2026-11-27）

适用 [P9 计划](../TTS_DEVELOPMENT_PLAN.md)、M09V-NUM-003、M10-NUM-002 和 M11 指标。全部新增测量 NOT_RUN；功能完成和体验/实时目标分别判断。保持原 ASR B1/B2/B3 和全链 2× 的分母，暂停采集/播放等待不记为 ASR 加速收益。

| 指标 | 边界 / 计算 / 记录要求 |
|---|---|
| cold init | 引擎创建开始到 profile 校验/准备完成；单列文件读取、前端、session 与预热，不能混入 warm generate |
| 生成 RTF | 有效请求各段生成耗时之和 / 对应 native 生成音频时长之和；注明是否含前端/复制，另列纯 Run；初始化和播放/句间等待单列 |
| 首段 PCM | 首段合成进入到完整拥有的 PCM 可交付；VITS callback 不自动代表帧级实时输出 |
| 请求到数字首帧 | first_valid_frame_sent − request_received；单列 ASR 剩余窗口/积压、模型加载、前端、合成及预充；模拟首声未外测时明确是代理指标 |
| 全请求体验 | 接受、首帧、最后有效帧、OUTPUT_QUIESCENT、READY 分别记时；计划句间静音单列，不从 RTF 隐去等待 |
| 取消 | cancel 接受到 mute、MODEL_QUIESCENT、OUTPUT_QUIESCENT 分别计时；超期观察不等于真实资源回收 |
| 恢复 ASR | 播放完成/取消到新 epoch 真正可采集；单驻留包括 ASR 重载，不以控制器先返回 READY 结束计时 |
| 内存 | 源模型/ORT arena、暂存/深拷贝/播放转换、native PCM、TX ring、descriptor/元数据分账；RSS/PSS、MemAvailable、CmaFree 与项目实际分配分别记录，共享映射去重 |
| 播放稳定 | 有效输出 frames、padding、计划静音、故障零填、unexpected underrun、FIFO/queue 水位、最坏提交停顿 |
| CPU / PL | 每核与线程占用，num_threads 1/2 配对；TX FIFO/I²S 资源、CDC/实现后时序与 ASR 原系统资源对照；不是神经网络 PL 加速收益 |

两个候选用同文本/前端政策、固定音色/语速和标明的线程配置分别测；波形时长可能不同，RTF/首声与音质共同报告。固定文本原始文件、模型/frontend/runtime/profile hash、板 revision、频率/系统状态、N、warm-up/重复和分位算法必须记录，数字可由 raw 数据复算。PC 时间与板单调时间不可直接相减；硬件音频域时间与 Linux 时钟必须有对齐方法或误差声明。

现阶段以 P9-T02 给出目标建议，P9-T07 正式运行前冻结延迟、内存余量、guard、deadline 与稳定性门槛（TBD-TTS-02/05）。长期 RTF>1 的模型不能靠有限缓冲承诺连续实时；可保留完整有限短句先生成再播的功能 profile，明确等待时间。原 CMA Issue #1 门槛保持原义，新 TTS 内存统计不得以更宽阈值抹掉既有失败。
