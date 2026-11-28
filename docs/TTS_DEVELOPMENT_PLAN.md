# 中文 TTS 增量开发计划

> v0.1 · 2026-11-27（Europe/Berlin）  
> 设计状态：Proposed Contract。当前实现与验收进度见[PS 复跑指南](verification/TTS_PS_RUNTIME.md)。P9-T08 可选、默认关闭。  
> 设计输入快照：`f85812f81337460b5f8e29cd6d286bb9e441e294`；后续领取任务必须重新核对 HEAD、未提交工作及相关 Issue。本文不表示模型、音频输出或切换已经通过板测。

导航：[项目入口](../README.md) · [总开发计划](AGENT_DEVELOPMENT_PLAN.md) · [模式切换](spec/09B_SPEECH_MODE_CONTROL.md) · [M10 TTS Runtime](spec/10_TTS_RUNTIME.md) · [M11 音频播放](spec/11_AUDIO_PLAYBACK.md) · [测试计划](verification/TEST_PLAN.md) · [需求追踪](verification/REQUIREMENTS_TRACEABILITY.md) · [ADR / TBD](decisions/ARCHITECTURE_DECISIONS.md)

## 1. 目标、交付边界与当前证据

在领航者 Zynq-7020 / 双核 Cortex-A9 / 1 GB DDR / ARM32 Linux / ES8388 上加入中文语音输出。继续使用当前固定 Zipformer ASR；TTS 首版使用 sherpa-onnx + ONNX Runtime CPU EP，同一时刻只运行一种模型。PL 提供音频 TX 数据路径，不在本工作包中实现 TTS 神经网络加速。

首版闭环：**有限实麦录音 → ASR 正常 final 与资源回收 → 可选 PC 总结/固定回复 → 板端中文合成与播放 → 安全回到 READY → 显式启动下一轮录音**。也支持 READY 时由本地工具直接播报有限短句。

| 已有证据 / 限制 | 对本计划的影响 |
|---|---|
| 固定 Zipformer 与 sherpa/ORT ARM32 基线已存在；[P1-004 原始统计](../reports/P1-004/20261122-navigator-b1/baseline-summary.json) | 可复用版本与构建经验；不能据此断言 TTS 新依赖/算子已可用 |
| [有限 MIC CPU_ONLY 实验](verification/NAVIGATOR_MIC_LIVE.md) | 可选已验证有限 profile；该实验仍注明 deployable=false，不能推导持续采集或生产闭环完成 |
| [M9 串口原型](spec/09A_PS_SERIAL_PROTOTYPE.md) | PC 文本交互入口；阶段 A 被动接收，TTS 双向控制依赖阶段 B 的真实独占移交 |
| [Issue #2](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/2) 在途即时停采；[#4](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/4) 持续实麦 | 继续 finish_finite_window；待播请求等待自然 EOF，不自行改变 stop 语义 |
| [Issue #1](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/1) CMA 账本；[#3](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/3) 加速 DMA 故障恢复 | 原判据/未决状态保留，TTS 增量单列分配，不以新测试替旧问题关闭 |
| [Issue #10](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/10) overlay 生命周期；[#12](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/12) UART 独占与板测 | 使用同时包含所需采集/播放能力的固定联合镜像；实际串口门槛独立验收 |

需求正文分别由三份新 Spec 定义，跨模块边界由公共合同增补定义。下列任务和路径是开发规划，不创建空源码、不伪造可执行命令或 PASS。总体 Gate G0～G5、原 ASR 加速目标、T-APP/T-SER 结果不因本计划自动变更。

## 2. 已确定与待冻结的选择

| 选择 | 当前约定 | 获得实证的任务 |
|---|---|---|
| 模型候选 | AISHELL3 VITS low 作为工程起步候选；Piper huayan x_low 作同条件对照，最后固定 1 个 | P9-T01/02；TBD-TTS-01 |
| 框架 | 现有 sherpa-onnx v1.12.40 / ORT 1.24.4 C/C++ CPU EP 起步，TTS 配套资源随模型冻结 | P9-T01/02；源版本变化单独评审 |
| 驻留 | 优先验证 DUAL_RESIDENT_SERIAL，内存不够再评估 SINGLE_RESIDENT_SERIAL；两者均互斥推理 | P9-T02/05/07；TBD-TTS-02 |
| 首版生成 | 有长度限制的完整短句生成后播放；应用逐段 Generate 和释放 | P9-T01/05；不把 callback 当帧级流式生成 |
| 播放 | PS 重采样/格式转换，M5 TX DMA，PL FIFO/I²S TX，ES8388 DAC | P9-T03/04；TBD-TTS-03/04 |
| 共享音频配置 | 原 audio profile owner 唯一配置 Codec/时钟；优先固定硬件采样率 | P9-T03；48 kHz 仅候选，实际槽宽/有效位/时钟必须有证据 |
| 控制 | 半双工状态机；串口显式 voice_serial_v2；原 v1 保留 | P9-T05/06；TBD-TTS-06 |
| 后续优化 | 当前句播放与下一句合成、固定提示缓存；必须在功能闭环之后 | P9-T08，可选 |

模型文件大小不作为 RSS；原板载 ASR 16.56 s 左右的初始化记录不作为新构建固定时延；公开 Raspberry Pi 性能不替代 A9 数据。生产阈值、模型/前端 hash、设备地址和 UAPI 数值未取得前保持 TBD。允许先做不依赖这些参数的 host/mock，但不能将 synthetic profile 标为 deployable=true。

## 3. 依赖顺序与可并行工作

```mermaid
flowchart TD
    A["P9-T01 来源与 PC 基线"] --> B["P9-T02 ARM32 选型与预算"]
    C["P9-T03 播放合同冻结"] --> D["P9-T04 固定 WAV 播放"]
    A --> E["P9-T05 模式与生命周期"]
    E --> F["P9-T06 串口 v2"]
    B --> G["P9-T07 实板闭环"]
    D --> G
    E --> G
    F --> G
    G --> H["P9-T08 可选优化"]
```

T01 与 T03 可并行；T05 的独立状态 oracle/mock 可在 T02/T04 尚无板测时准备，但不能提前签核真实对象/设备切换；T06 的协议 fixture/UI 可与 T04 并行，真串口集成须等 P8-S04 独占证据。T07 的本地控制板测子项不依赖 PC UI，但“串口闭环”必须具有 T06 和真实 UART 证据。T08 不阻塞首版功能交付。

## 4. 可领取任务包

### P9-T01 — 固定来源、中文前端与 PC 基线

**目标：** 用同一小型 C/C++ 入口对两个候选完成可复现的文本到 WAV；给出可在 ARM32 复用的资产清单和封装，不在此阶段更换 ASR 框架。

- 首读：M10 §2～7、SPEC_TEMPLATE；现有模型来源/第三方补丁规则；上游固定版本 API。
- 允许写：`ps/app/tts/`、`scripts/model_preparation/freeze_tts_sources.py`、局部构建入口、`tests/ps_only/tts/`、`configs/runtime/tts/`、`model/metadata/tts/`、`third_party/` 中明确列名的新增依赖记录/补丁、自身报告。共享构建文件由整合者合入。
- 工作：下载两候选的完整必需资产；记录每个模型、lexicon/tokens/FST、可选资源的用途和 hash；同源导出部署文件清单，避免把不需要的大资源默认加入。核对 C API、TTS 构建依赖和错误清理；建立按 M10 限制分句/前端预检的实际路径。若公开接口不暴露独立前端预检，增加最小可追溯的 frontend-only 入口/补丁：仅运行固定上游前端、不调用任何 ONNX Run，对整请求全部候选片预检完毕后才允许第一片 Generate。计划绑定每片实际 token/phoneme IDs 或其可核验摘要；实际 Generate 必须复用已验证结果，或在同版本、同配置的前端中重算并在 Run 前核对一致性。不得仅在逐段 Generate 中各自检查，从而先播放首段再发现后段输入非法；不得另写一套不一致 tokenizer。
- 测试：T-TTS-01/02/03 及 T-TTS-05/06 的引擎 host 子项（全模式控制/真实播放 ACK 由 T05/T07 完成，不在 T01 签核整项）；人工预标数字/日期/单位/多音字/中英混排的期望读法。波形随机性或跨平台浮点差异需单列，不设无依据的 bitwise 一致。
- 交付：source manifest、构建参数、实际可运行命令、文本 fixture、每句 WAV 与元数据、失败样例、前端策略、待 ARM 项。模型权重进约定的模型/构建缓存或发布包，不混入源码 Git 提交。
- 完成判据：身份和必需资产可验证、非法输入不进入 ONNX、实际 PC 合成有效、生成/取消/音频所有权可验证；缺生产读音选择可保留明确 TBD，不能假称模型已选定。状态 NOT_STARTED。

### P9-T02 — ARM32 可行性、选型与驻留预算

**依赖：** T01 的固定版本/包与目标工具链、匹配板卡。功能与性能结论分开。

- 允许写：TTS 局部交叉构建脚本、`scripts/benchmark/benchmark_tts.py`、TTS profile 和目标测试、自身报告；修改既有 ASR 构建须由 M4 owner 评审。
- 按相同文本、speaker/speed、输出处理和计时边界测两个模型；各比较 num_threads=1/2，分别测 cold init、warm generate、CPU、RSS/PSS、最低 MemAvailable 和实际 ABI。先纯 TTS，再用最小同步测量入口按固定顺序初始化/预热/调用/销毁 ASR 与 TTS，测静止驻留及回收；此入口只需引擎接口，不依赖 T05 控制器或 T04 播放。不能并发两模型做“切换验证”。
- 检查 Linux 虚拟/常驻内存、ORT arena 保留、模型内中间激活、源 PCM、播放转换缓冲、CMA/连续 DMA 预算；共享库/映射去重，记录实际释放后的内存。可选的 idle spinning 设置只有补丁与配置被证实生效才纳入比较。
- 冻结一个 TTS 模型/前端/speaker、可接受输入域、线程数和首版驻留策略；若双驻留不满足预算，报告单驻留的加载/回收/恢复耗时，不能静默改模式。若两候选均不可用，交架构评审给出复现与失效边界，不自动换大模型或平台。
- 交付：raw JSONL/CSV、profile/hash、CPU/内存账本、试听记录、选择理由及阈值提案。T-TTS-04 的 ARM32 引擎/ABI/资源子项与 T-TTS-06 的局部源 PCM 容量子项；M9 模式、真实 ACK 与整机生命周期子项留给 T05/T07，禁止把局部成功记为整项 PASS。选型结论先由这些局部数据形成，真实组合由后续任务确认；数据可重算，所有未达指标明确标未达。缺板只完成交叉构建/host，ARM32 实际运行保持 BLOCKED。状态 NOT_STARTED。

### P9-T03 — 播放数据路径与板级合同冻结

**依赖：** M1/M5 音频和设备事实；可与 T01 并行。此任务先交协议和配置，T04 消费该版本实现。

- 所有者：M11 + M5 + 板级整合；只由一人整合 BD/DT/XDC、共享头与 codec 配置。
- 审计真实 ES8388 DAC、输出口/功放、I²S 引脚/格式/边沿、MCLK/BCLK/LRCK 主从与现有采集配置；确定启停、静音和 reset 不破坏其它 owner。
- 审计 Audio DMA 是否具有可使用的 MM2S，若无则设计独立发送通路；不未经合同复用加速器通道，不假设已有 ALSA 声卡。首版采用 M5 管理的 coherent TX 缓冲与受控 period 提交，cyclic 只在 provider/ownership 有充分证据时另评。
- 冻结 `audio_tx_profile`：采样率、有效位/slot/通道、PCM packing、AXIS 宽度/TKEEP/TLAST、尾 padding 与 valid_frames、FIFO/CDC、period/ring、DMA 设备/mask/DRE/长度、IRQ/reset、控制与状态寄存器及 32-bit UAPI 布局、版本/hash；其中 hardwired board 参数须实际资料/测量，未关闭不得宣称可部署。
- 明确 DMA 无后续读访问、回调同步、FIFO 空、最后完整 frame 送出、静默/guard 的各项观测证据；若硬件尚不能报告帧末，先设计可验证的计数/握手。给 fault/无IRQ/停 BCLK/provider 阻塞的独立监督和资源保留路径。
- 允许写：M11 规格的待冻结细项、`configs/board/` 与验证 profile、`ps/include/` 类型草案、DTS/BD/XDC 模板、自身报告；冻结前模板为 non-deployable，不声称已验证硬件。
- 完成判据：M11/T-PLAY-01/02/03/05 的独立测试输入、预期与精确接口具备，架构审查通过；板级未知项有明确阻塞范围。领航者 V3.9 的[固定 WAV 接口](spec/implementation/M11_P9_T03_NAVIGATOR_TX.md)已冻结并通过[架构审查](../reports/P9-T03/20261128-v39-fixed-wave-contract/summary.md)，适用范围为 `deployable=false` 的资格镜像。物理配置由 P9-T04 实测。

### P9-T04 — 固定 WAV 到板端音频输出

**依赖：** T03 冻结接口；不依赖真实 TTS 合成，先用独立已知波形。

- 按 M11 实现格式/重采样、独立播放队列、M5 TX HAL/驱动、PL AXIS FIFO/I²S TX、相关 codec 配置扩展；沿既有目录，M5 拥有 UAPI 和 DMA 编程。
- 功能与验证分开负责：软件参考生成极值、静音、脉冲/正弦与已知语音；RTL 独立 I²S monitor 解码实际串行边沿；验证停止/末帧不只看 DUT 自报完成。
- 分层执行 T-PLAY-01～06：host 格式/所有权、RTL/CDC/backpressure、综合实现/时序、目标驱动构建、板上已知 WAV、停止/异常。对旧采集时钟/符号/样本和相关 DMA 回归。
- 首版逐句完整音频先准备；合法句间静音与 unexpected underrun 分开。正常结束确认最后有效 frame 与输出静止；取消不伪造自然 ALL_FRAMES_SENT。
- 交付：代码、可复现构建/板测入口、联合 bitstream/XSA/DT/模块身份、WAV/实际输出观察、状态/帧数与恢复证据。领航者 V3.9 固定 WAV 资格验证 PASS，已核验出声、自然排空、取消与重播。[实板报告](../reports/P9-T04/20261128-navigator-playback/summary.md)。真实 TTS 模式切换和部署验收按后续任务执行。

### P9-T05 — 生命周期、互斥许可和半双工状态机

**依赖：** T01 引擎/前端合同；M9B、M4/M5 现有生命周期。Host/mock 可先行，真实对象组合需 T02/T04 证据。

- 允许写：`ps/app/voice/`、M10 worker；M4 recognizer/stream 生命周期桥接由原 owner 改，M11/M5 接口由各 owner 改；`tests/ps_only/voice/` 与自身报告。
- 实现 M9.V01/V02：请求与 generation、全局模型执行许可、活动/待执行容量、优先取消/退出通道、独立超时、有限 ASR 收尾、按 M9B 第 4 节取得 model_safe 与 output_safe 后恢复新 epoch（已启动 owner 必须真实静止，未启动证明有严格前提）。串口事件只使用边界接口，不接推理音频 stdin。
- 独立 oracle 先列转移表和完成/取消两种线性化顺序；用 barrier/mock 构造超期、迟到回调、final 已有但 DMA 未安全等条件，再接真实 sherpa 和播放适配器。
- 会话常驻需证明同一个 recognizer 可连续建立/销毁不同 stream，并与独立启动的 ASR baseline 对照；旧 CLI 退出不算实现驻留。加载/预热也执行互斥，不在 ASR 活动时后台启动 TTS 热身。
- 交付：T-SWITCH-01～04/08 host、T-TTS-04 的互斥/生命周期集成子项及 T-TTS-05/06、T-PLAY-05 相关结果，控制/Run/播放时序账本；没有硬件事实时真实模式保持不可用。状态 NOT_STARTED。

### P9-T06 — 串口 v2 与上位机播报控制

**依赖：** P8-S01～S03 的实际代码/接口；若尚未实现，先领取对应最小串口基础任务，不重新造另一套传输框架。真板需 P8-S04 / Issue #12。T05 的 mock 接口足够先做协议与 UI。

- 允许写：既有 `ps/app/serial/`、`scripts/host/serial_app.py`、协议 fixtures、对应测试；同一文件只由一名当前 owner 修改。
- 按 M9B §7 做显式 voice_serial_v2；保留 v1 行为，新增 speak/cancel_tts、受理回复与异步终态、状态能力、长度和队列上限。PC 一次一个在途命令指“等受理回复”，不是等音频播完；取消/status 不能被生成线程或满数据队列锁住。
- 先固定文本/summary stub，后接已有外部总结；partial 不触发播报；断线/超时不自动重发。实际 UART 独占/console 回退未通过则只运行原被动模式或本地控制工具。
- 交付：T-SWITCH-05/08、T-SER-02/03/04/05 受影响回归与原 v1 正负例；wire fixture 和发布 manifest 绑定版本；真串口状态单列。
- 进度：实体 UART 已验证三种语音工作模式、波形遥测和扬声器数字电平。半双工复读连续两轮在 TX 排空后恢复监听。有限短窗仍有未采样间隙，取消和完整部署验收待执行。[语音工作台实板记录](../reports/P9-T06/20261128-voice-workbench/summary.md)

### P9-T07 — 实板闭环、重复切换与签核

**依赖：** T02 选定模型、T04 播放、T05 模式、T06 真串口分项条件；使用同一个匹配镜像/DT/驱动/模型 profile。首次可选择 CPU_ONLY ASR，HYBRID 使用时另做相应证据。

- 测试前冻结负载、阈值、轮次、声学 guard、deadline、内存余量与恢复规则，补齐 TBD-TTS-01～06 所需证据；不能看到失败后临时放宽限值。
- 真实有限 MIC → 原 ASR → 一条中文短句 → 输出停止 → 单驻留时安全卸载 TTS/重载 ASR → READY → 新一轮 MIC；固定 WAV 重放前后核对 ASR 文本/样本边界。真实声学输入另记录录音环境，不能期待两次说话 bitwise 一致。
- 覆盖按键/串口取消、旧实例/迟到结果、满队列、长文本合法边界、采集中等待播报、播放中 start 拒绝、无IRQ/停钟/设备故障（仅有安全注入条件的项目）、连接丢失和退出。无法执行的场景明确 NOT_RUN/BLOCKED。
- 依 T-SWITCH-06/07/08 与 T-PLAY-04/05/06 记录 init、请求到首声、生成 RTF、恢复开麦、CPU/RSS/PSS/项目 DMA 账本/CMA、实际帧数和欠载。先做探索轮以建立合理稳定门槛，再按预冻结长稳 profile 测试，不将探索轮自动当正式性能验收。
- 交付：受控验证包、身份/hash、执行命令与退出码、原始日志/WAV/统计、未决 Issue 和恢复后的设备状态。领航者维护环境下，CPU_ONLY ASR 与 Huayan 双线程 TTS 的初始实板闭环通过，完成两次播报、两次排空后恢复和三轮录音。实体串口 v2、故障注入和长稳验收仍待执行。[实板与独立判定](../reports/P9-T07/20261128-initial/summary.md)

### P9-T08 — 可选体验优化

**依赖：** T07 功能 Gate；首版关闭。只选择一个由测量证明的瓶颈，不捆绑升级 ASR 模型或新推理框架。

候选：当前句播放时预生成下一句（保持源 PCM 同时存活上限与 ASR 互斥）、缓存有限固定提示、优化经测量有效的线程/空闲自旋、减少有证据的复制。每项保留原路径并进行同文本/同音色/同线程负载配对，复测取消/内存/播放顺序/欠载。若考虑 TTS PL 加速，另建模型算子 profile、数值合同、DMA 全链预算及新任务；本 T08 不授权把 ASR 固定 GEMM 表直接用于 TTS。状态 NOT_STARTED / OPTIONAL。

## 5. Gate 与完成定义

| Gate | 必需证据 | 不足时可继续什么 |
|---|---|---|
| TTS-G0：来源与 PC | T01 身份、实际 PC 合成、前端输入边界和所有权 | 继续板级播放合同；不能称 ARM32 可用 |
| TTS-G1：目标合成 | T02 真实 A9 TTS、选型、准确的资源/速度报告 | 如慢可保留先生成后播放功能；体验目标未达须单列 |
| TTS-G2：真实播放 | T03/04 的板级格式、声学输出、TX DMA 与停止/排空证据 | 无硬件时继续 T05/06 mock；不能称真实播报完成 |
| TTS-G3：半双工功能 | T05/07 真 ASR→TTS→ASR、取消/资源合同；串口交付还需 T06/真实独占 | 只给已经验证的输入域/profile；不扩大到持续采集或 HYBRID 未测模式 |
| TTS-G4：体验与长期稳定 | 在冻结工作负载下达到明确 latency/RTF/内存/欠载/恢复指标 | 功能可报告完成，性能未达如实保留；不以文档或单句演示关闭 Gate |

固定短句可采用生成后播放，因此 RTF>1 不直接否定 TTS-G3；但不能声称连续实时播报或通过要求 RTF<1 的 TTS-G4 profile。有限缓存只能吸收波动，不能长期弥补生产速率不足。建议以温热状态短句首声和恢复开麦作为交互目标，与等待有限窗口的时间分列；具体数值属于 TBD-TTS-05，不能凭 PC/RPi 数据给 A9 保证。

## 6. 测量数据与独立验收

统一时间、RTF 和内存口径见[性能基准](verification/PERFORMANCE_BENCHMARK.md)。每条记录至少绑定 run_id、request/segment、model/frontend/profile hash、线程、文本长度/normalized token、native rate、frames、起止时间与状态。初始化、生成、重采样、排队、DMA、数字帧输出和人工听感分别记录；异步重叠区间不能直接相加当总时延。

固定文本集合应包含短提示、普通句、边界长句、数字/日期/电话/小数/单位、多音字、罕见字与中英缩写；非法 UTF-8、NUL、长度越界和数字展开超 token 单列为负例，不计入正常 RTF。测试前人工标注预期读法/允许策略，听感结果逐条保留，不虚构 MOS/排行榜分数。样本量、重复/warm-up、分位算法和随机设置随报告固定。

独立验证先建立数值/事件 oracle，再运行对应实现快照。格式转换用独立公式/脚本，I²S 用独立 monitor，模式用外部事件账本，ASR 回归用既有锁定输入；不从 DUT 输出反向生成期望。文档校验与真实软件/RTL/板级结果分开，报告明确 PASS/FAIL/NOT_RUN/BLOCKED/N/A。

## 7. 文件归属与集成规则

| 范围 | 计划位置 | owner / 规则 |
|---|---|---|
| TTS 引擎、前端、worker | `ps/app/tts/` | M10；原生 C/C++，不引入板端 Python 推理依赖 |
| 模式控制与 ASR bridge | `ps/app/voice/`，M4 现有适配处 | M9.V01/V02 + M4；不从控制线程操作 stream |
| 播放转换、队列 | `ps/app/audio/` 的具名新增播放文件 | M11；不共用采集重采样对象的可变状态 |
| Audio TX DMA/UAPI | `ps/pl_hal/`、`ps/driver/`、`ps/include/` | M5 单一 owner；禁止 M10/M11 直接写 DMA |
| I²S TX/FIFO | `pl/rtl/audio/`、`pl/tb/audio/` | M11；共同 profile 的格式/CDC/状态 |
| BD/DT/XDC/codec 配置 | 既有 `pl/bd/`、`ps/driver/dts/`、`pl/constraints/` 与音频 profile 入口 | 集成者唯一写入，记录对采集/加速 reset 的影响 |
| 模型来源与 profile | `model/metadata/tts/`、`configs/runtime/tts/`、准备脚本 | M10 + M3 方法复用；不替换 ASR manifest |
| 验证与证据 | `tests/ps_only/tts/`、`tests/ps_only/voice/`、已有音频/DMA目录、`tests/end_to_end/voice/` | 独立验证；reports/P9-Txx/run_id 留原始证据 |

新增目录和文件按实际领取任务创建，不预建空实现。源码路径变化同步 PROJECT_STRUCTURE、Spec、构建与测试引用。上游补丁、模型、设备树和库版本须匹配同一个 manifest；不把不同运行的成功结果拼成联合验收。

## 8. Agent 调度与交接

角色、模型档位和并发按仓库当时的 [AGENTS](../AGENTS.md) 与[主计划 §14–15](AGENT_DEVELOPMENT_PLAN.md#14-agent-分工与并行约束)，本计划不另设全局 agent 策略。常规最多两个子 Agent；功能和独立验证分别负责。架构评审覆盖新的 PCM 所有权、permit、生命周期、TX UAPI/复位和 wire v2；已冻结合同内的局部实现无需反复升级。

同一开发板一次一名 owner；登记当前 boot/bitstream/DT/驱动/模型、运行任务与恢复状态。板不可用时推进 PC、mock、RTL 或交叉构建，明确剩余板测，不把 QEMU、PTY 或合成声音当真板证据。

每个任务交接最少包含：基线 commit/补丁 hash、Spec/profile 版本、可写范围、实际命令/工作目录/工具链、模型/资产校验、逐项结果、原始证据、资源账本、未决 TBD/Issue、恢复后状态和下一依赖。未解决的实际缺陷或风险按 AGENTS 登记到 GitHub Issues，先搜索避免重复；旧 Issue 不因增加 TTS 文档关闭。

## 9. 开放项与阻塞范围

| ID | 必须取得的证据 | 负责任务 | 阻塞范围 |
|---|---|---|---|
| TBD-TTS-01 | 模型/前端必需文件与 hash、speaker、读音策略、实际 token 预检 | T01/T02 | 生产模型及输入域冻结；不阻塞独立播放 |
| TBD-TTS-02 | ARM32 ABI/依赖、真实峰值、线程、驻留/回收和整机内存余量 | T02/T05 | 目标部署与驻留策略签核；不阻塞 host 状态验证 |
| TBD-TTS-03 | DAC/模拟输出、I²S pin/slot/位宽/clock、有效帧末和共享配置 | T03/T04 | 真实音频与时序签核 |
| TBD-TTS-04 | MM2S/provider、DMA pool/ownership、UAPI、IRQ/reset、停止与回调同步 | T03/T04 | 真实播放资源安全与切换 |
| TBD-TTS-05 | 各阶段期限、guard、语音质量/延迟、内存/长稳/欠载指标 | T02/T03/T07 | 对应性能/稳定 Gate；测试前冻结，不事后放宽 |
| TBD-TTS-06 | wire v2 fixture、ARM32 应用依赖、UART 独占、版本迁移 | T06/T07 | 自动串口播报；本地控制可先做 |

本表是任务导航；参数事实及关闭状态以 ADR 唯一登记为准。 新功能的六类证据缺口统一在 [Issue #14](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/14) 跟踪。存在已有 Issue 的阻塞链接旧 Issue；本功能新增未知项统一跟踪，实际故障再按任务拆分。

## 10. 首次领取任务的 agent 提示词

以下文本可作为后续开发入口；用户届时授权的任务范围优先：

```text
在 Dipl-Ing-KWY/ASR_Accelerator 项目根目录工作，先读 AGENTS.md、
docs/TTS_DEVELOPMENT_PLAN.md，以及本任务直接引用的 Spec 和已有证据。
核对真实 git HEAD、工作区未提交修改、对应 Issues 和依赖状态。
本次先领取 P9-T01：固定 AISHELL3 VITS low 与 Piper huayan x_low 的来源，
在现有 sherpa-onnx/ORT 固定版本上实现最小 C/C++ 文本到 WAV 基线。
按任务包的可写范围工作，复用上游前端；独立验证先建立判据。
只用实际下载和运行所得 revision/hash/结果；所有未知 ARM32、DMA、
Codec、实时性能保持 NOT_RUN/BLOCKED，不创建伪实现、伪命令或伪 PASS。
ASR 模型保持当前版本；不同时运行 ASR/TTS，不更改既有 DMA 所有权。
交付实际构建/复跑入口、固定测试文本与 WAV、资产 manifest、错误用例、
报告及后续 P9-T02/P9-T03 的依赖清单。硬件不可用不阻塞可执行的 PC 工作。
共享接口/源码范围发生变化时按仓库角色规则提交评审；不擅自降低判据。
```

## 11. 本轮文档交付状态

本轮只新增规范、任务依赖、参数责任、测试合同和导航。文档审查的实际结果在[设计检查报告](../reports/P9-DOC/20261127-tts-spec-review/summary.md)记录；它不能用于将任一 P9-Txx 或 TTS-Gate 标记为已实现/已板测。后续 agent 应从 P9-T01 与可并行的 P9-T03 开始，按依赖交付具体可复现结果。
