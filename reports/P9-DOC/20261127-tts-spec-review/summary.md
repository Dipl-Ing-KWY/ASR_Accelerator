# P9-DOC — 中文 TTS 规格与开发计划检查

日期：2026-11-27（Europe/Berlin）。输入基线为 `f85812f81337460b5f8e29cd6d286bb9e441e294`；审查对象为在该基线上新增/增补的 TTS 文档。**P9-DOC 文档交付完成；P9-T01～T07 实施尚未开始，T08 可选且默认关闭。**

## 1. 交付范围

本次改变 17 份项目文档，另新增本目录的 4 份检查记录，总计 21 个文件。新增主要文档为：

| 文件 | 交付的设计内容 |
|---|---|
| [TTS 开发计划](../../../docs/TTS_DEVELOPMENT_PLAN.md) | P9-T01～T08 的依赖、可写范围、完成判据、交接材料、分层 Gate 和首个 agent 任务提示词 |
| [M9B 模式控制](../../../docs/spec/09B_SPEECH_MODE_CONTROL.md) | 请求身份/容量、模型执行与生命周期许可、有限 ASR 切出、单/双驻留、取消与恢复、wire v2 |
| [M10 TTS Runtime](../../../docs/spec/10_TTS_RUNTIME.md) | 固定候选/框架、完整前端预检、有限短句 Generate、PCM 所有权、生命周期与目标性能取证 |
| [M11 音频播放](../../../docs/spec/11_AUDIO_PLAYBACK.md) | PS 转换、M5 TX DMA、PL FIFO/I²S、共享 Codec、实际帧末、停止/消响与恢复 |

同步项目 README、总体设计、主开发计划、目录总表、公共合同、M4/M5/串口衔接、实施单元索引、测试/性能文档、需求追踪和 ADR。原 ASR 结果、根目录历史总体设计、源代码、RTL、驱动、模型和原报告保持原样。旧文档以新增章节/导航为主，主计划版本从 1.16 递增为 1.17。

## 2. 审查与修订

架构审查按仓库 `asr_architecture` 角色执行；独立技术复核按 `asr_technical_review` 角色执行。原始意见、各轮状态及受审 SHA-256 分别保存在 [architecture-review.md](architecture-review.md) 与 [technical-review.md](technical-review.md)。以下结论只针对设计文本，不代替程序或设备验证。

| 发现的设计问题 | 本轮修订 | 后续运行证据 |
|---|---|---|
| 初始化许可与请求许可混用可能让 BOOT 等待不存在的播放 ACK | 区分 BOOT、请求和 MODEL_TRANSITION 生命周期；单驻留 BOOT 仅准备 ASR，运行时卸载/重载串行完成，READY 需 ASR 已可用 | T-SWITCH-01/04，T-TTS-04/05 |
| TO_TTS 析构期间取消，可能继续加载已取消 TTS 或错误放行 ASR | 取消/目标 grant 同域裁决；已动的 ASR 析构须退出后转 TO_ASR，已有 TTS grant 必须真实静止 | T-SWITCH-01/03/04 |
| 某 owner 尚未启动时等待其静止事件会死等，宽泛空闲判断又可能提前释放 | 各 owner 真实 QUIESCENT 与严格 NOT_STARTED 证明互斥；后者仅控制器可在封闭动作且从未授权时签发 | T-TTS-05，T-PLAY-05，T-SWITCH-04 |
| 逐段 Generate 内 guard 不能保证整个请求输入预检 | 全计划 frontend-only 预检先于任何请求 ONNX/warmup/音频动作；实际 tokens 复用或可核验一致 | T-TTS-02/05/06 |
| 多句的滤波尾、末段 EOF 和极短尾预充有相互等待风险 | 绑定完整段计划，非末段真实发送 ACK 后再 Generate；最后段进入 FINAL_QUEUED，M9 唯一封口；有限尾预充不超过实际剩余帧，仍遵守双域/DAC 起播条件 | T-PLAY-01/02/05 |
| T02 选型验收引用后继完整控制器，形成循环依赖 | T02 完成真实 ARM32 引擎/ABI/资源与局部容量子项，完整 owner/ACK/模式行为由 T05/T07 补齐 | T-TTS-04/06 分层结果 |
| 已播放前缀、pending 取消、历史 ID 与帧计时含义不明确 | 明确活动/pending 隔离、有限终态历史、实际完整帧计数与 unknown、首 slot 起点与末 frame 边沿 | T-SWITCH-03/05/08 |
| 整体切换门被误用为所有缓冲共同释放门 | 单个 TX period/已消费 PCM 可在其自身安全证据具备时退役；开麦仍等待完整切换门 | T-PLAY-03/05，T-SWITCH-04 |

独立技术复核的原问题均已在文档层闭合。复核后的最后编辑仅补充 Issue 导航、需求追踪和本目录报告；最终项目文档哈希见 [checks.json](checks.json)。原始评审快照的哈希按当时版本保留，不伪称其与后续导航编辑完全相同。

## 3. 静态文档检查

通过 Python 对最终文档执行机械核对，并人工核对任务依赖图与上述事件顺序。结果为 **PASS（仅文档层）**：

- 66 个新增规范需求均有唯一权威定义、显式锚点和一条需求追踪记录。
- 20 项测试合同均被追踪表引用；实施单元、P9 任务和 NOT_RUN 状态有映射。
- P9-T01～T08 定义齐全，TBD-TTS-01～06 在 ADR 中唯一登记为 OPEN。
- 新增/改变的本地文档链接能解析；可本地核对的章节片段存在；代码围栏成对，JSONL 示例可解析。
- 变更范围限 README、docs 和本报告目录；没有源码/RTL/驱动/模型或原基线报告变化。

精确计数、范围、未运行层级与最终 17 份项目文档 SHA-256 位于 checks.json。链接检查使用基线递归仓库树及本轮新增路径，未把未下载到本地的已有仓库文件误报缺失；原有未改链接不在新增链接检查范围。Mermaid 只人工核对依赖关系，未执行渲染器；外部 URL 未做穷尽存活测试。

## 4. 实施状态与未决项

| 层级 | 本轮状态 |
|---|---|
| 文档编写、静态合同评审、需求/链接核对 | 完成 |
| 模型下载与 SHA 固化、PC TTS 运行、中文听测 | NOT_RUN |
| ARM32 交叉构建与 A9 实际推理/内存测量 | NOT_RUN |
| 播放软件、RTL 仿真/实现、真 DAC/模拟输出 | NOT_RUN |
| UART v2、实麦 ASR→TTS→ASR、故障/长期稳定 | NOT_RUN |
| TTS-G0～G4 | 均未签核 |

新功能的模型、内存、真实播放/停止、阈值和串口证据缺口登记到 [Issue #14](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/14)，在 [ADR §14.1](../../../docs/decisions/ARCHITECTURE_DECISIONS.md#141-tts-开放参数唯一登记) 按责任/任务/关闭证据维护。既有 #1/#2/#3/#4/#10/#12 保持原状态与判据。

后续 agent 先领取 P9-T01；P9-T03 的资料/硬件合同核对可并行。板卡不可用时完成可执行的 PC、mock、RTL 或构建子项，保留真实板测阻塞。不得用本报告关闭任何运行测试或宣称实时性。
