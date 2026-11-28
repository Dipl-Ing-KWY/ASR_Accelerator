# 中文 TTS 增量架构审查

**范围**　仓库基线 `f85812f81337460b5f8e29cd6d286bb9e441e294` 上规划的 M9B、M10、M11 和 P9 任务计划。采用仓库 asr_architecture 角色。只审查文档，运行与板测均为 NOT_RUN。

| 审查场景 | 核对的跨模块合同 | 结论 |
|---|---|---|
| 互斥与内存 | M9 唯一 1 active + 1 pending；模式租期覆盖整次播报，单次 Run 借用与播放分离；M10 只有一个片段交接槽，源 PCM 的 2 块/2 MiB 为同时存活上限 | 与既有 M4 stream owner、M5 独占 DMA 的边界相容。单/双驻留的板端容量须实测。 |
| 多句、尾部与慢生产 | 完整分段计划先于 Generate，M11 绑定 K；非最后段发完确定范围内的滤波尾后回段级 ACK；句间发送计划静音，末段由 M9B adapter 唯一 finish_input，整请求仅 flush 一次 | 可用带末样本脉冲的多段、持续 BCLK 和独立帧解码作为 oracle。单段 ACK 不得结束请求或放行 ASR。 |
| 取消、空静止与恢复 | 区分 MODEL/OUTPUT_QUIESCENT 与各自 NOT_STARTED；仅在发过的硬件或模型动作确已退出时按真实证明收尾；从未获得许可可原子封口后走空证明 | 包含 BOOT 生命周期许可、首次 Generate 前取消以及停钟/迟回调。M5 保留不能证明停机的资源。 |
| 串口 | v2 的命令 id 与不复用的 request_id 分离，受理与结束异步；后段失败如实保留已发送前缀、未知状态独立标记，取消命中当前或有限历史 | 以真实末帧计数核验部分播放；READY 的旧 asr_session 不得隐式绑定下一轮。 |
| P9 顺序 | T01/T03 可并行，T02 选型且 T04 明确数字/模拟播放及停止，T05/T06 mock 与真实合同分层，T07 再联调，T08 单独门控 | 允许进入来源准备和合成 profile 的实施；生产格式、复位扇出、停读、声学 guard 和 ARM32 体验均须按 Gate 取证。 |

审查提出的修订包括启动/前置失败的空静止边界、完整分段计划与段级 ACK、唯一 EOF 发送者、有界迟取消、READY 过期 ASR 会话和失败请求已播前缀的 wire 语义。复阅后，M09V-TM-001/002、M09V-IF-003～005、M10-IF-008/TM-003 和 M11-TM-002～005 已闭合上述边界。首句失败、未下发许可、已下发但未触硬件三者有可区分的证明路径；末段接受不等待播放，M9B 唯一封口且先于启动末段内容，避免极短末段与 EOF 互等。未发现阻塞 P9-T01/T03 或非部署 host/RTL 原型的行为冲突。签核范围为文档设计；P9-Gate、ARM32、UART、RTL 与板级验收均未运行。

技术复核后，M11 §5 明确单段或句间接纳末段时原子进入 FINAL_QUEUED，此时可接受合法 EOF；DRAINING 的预充上限为实际剩余有效帧数。T-PLAY-05 新列 K=2、次段不足一 period、EOF 在接纳前/后抢先及重复 EOF 的独立判据。仅复核状态表与测试合同，执行状态 NOT_RUN。

## 审阅快照

| 路径 | SHA-256 |
|---|---|
| `docs/spec/09B_SPEECH_MODE_CONTROL.md` | `b1e2c2ebbc13e97fbea5f0981cb6f0edc69aef4adbb88ed2ad4d2bee390a40df` |
| `docs/spec/10_TTS_RUNTIME.md` | `8f1b32072727327c055baa445f260f3acc9bbfe633afafd59b10b24d37f2ef68` |
| `docs/spec/11_AUDIO_PLAYBACK.md` | `bbf3ff05191c81c094b53833e4c49d7175a2cb9752c84534f407252ae41e05fe` |
| `docs/TTS_DEVELOPMENT_PLAN.md` | `aa2c00d03c3960ff6a60093228314b24b5e4bffe4b26ac5cf44f60432aeba992` |
