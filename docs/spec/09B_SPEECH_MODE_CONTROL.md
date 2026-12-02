# M9 扩展 — ASR / 中文 TTS 模式切换 Specification

> v0.1 · 2026-11-27（Europe/Berlin）· Proposed Contract  
> 基线：`f85812f81337460b5f8e29cd6d286bb9e441e294`。本轮交付设计；实现、ARM32、UART、RTL 与板级测试均为 **NOT_RUN**。本规范不改变既有 ASR 的模型、数值合同或已记录结果。

导航：[TTS 开发计划](../TTS_DEVELOPMENT_PLAN.md) · [公共合同](00_INTERFACE_CONTRACT.md) · [串口 v1](09A_PS_SERIAL_PROTOTYPE.md) · [M10 TTS](10_TTS_RUNTIME.md) · [M11 播放](11_AUDIO_PLAYBACK.md) · [测试计划](../verification/TEST_PLAN.md) · [ADR / TBD](../decisions/ARCHITECTURE_DECISIONS.md)

## 1. 范围与设计决定

<a id="m09v-fr-001"></a>

**M09V-FR-001 — 半双工固定模型。** 保留当前固定 Zipformer ASR，增加一个经选择的中文 VITS TTS；任意时刻只有一种模型执行推理，播放期间不开启新采集会话。首个闭环是“有限录音 → 健康 final → 可选 PC 处理 → 中文短句播报 → READY → 显式开始下一轮”。首版不包含声学回声消除、语音打断、同时 ASR/TTS 推理、TTS PL 算子、动态改图或逐轮重配 FPGA。

<a id="m09v-fr-002"></a>

**M09V-FR-002 — 执行与驻留分离。** `DUAL_RESIDENT_SERIAL` 是优先验证策略：ASR recognizer/session 与 TTS 引擎可同时加载，计算互斥；每轮 ASR 使用新 stream。只有 P9-T02 的整机峰值、P9-T05 的生命周期以及 P9-T07 的切换证据满足冻结预算才启用。`SINGLE_RESIDENT_SERIAL` 为低内存备选，必须按“退出调用与引用 → 安全销毁 → 测量回收 → 加载另一模型”切换并报告加载等待。策略只允许在 READY 且无待执行请求时变更，写入部署 profile；不得在压力下静默切换策略。

P1-004 的历史双线程 ASR 记录为 init 16.559600228 s、peak RSS 84,508 KiB，见[原始基线](../../reports/P1-004/20261122-navigator-b1/baseline-summary.json)。它解释了复用会话的动机，不是新构建的固定时延、双模型容量证明或 TTS 性能预测。现有 `--stdin` 工具以 EOF 结束一次输入，不能直接当作已支持多轮的常驻服务；P9-T05 需显式验证 recognizer 与 stream 生命周期分离。

## 2. 模块所有权与实施单元

<a id="m09v-if-001"></a>

**M09V-IF-001 — 单一所有者。** M9.V01 控制器拥有模式状态、请求身份与计算许可；M4 Inference Worker 唯一操作 ASR stream；M10 Worker 唯一操作 TTS 引擎；M11 拥有播放队列和输出状态；M5 独占 DMA 编程与内存 lease；共享 Codec 配置由既有 audio profile owner 协调。控制器通过请求/事件衔接，不从串口线程调用 Decode/Generate、销毁模型、写 DMA 寄存器或改 Codec 时钟。

| 单元 | 计划路径，未表示实现存在 | 职责 / 前置 |
|---|---|---|
| M9.V01 | `ps/app/voice/voice_mode_controller.h/.cc` | 状态机、计算许可、代次和发布锁；P9-T05 |
| M9.V02 | `ps/app/voice/asr_mode_bridge.h/.cc`；M4 原 owner 配套适配 | 复用会话、新 stream、有限 EOF、资源收尾事实；P9-T05 |
| M9.V03 | 既有 `ps/app/serial/` 与 `scripts/host/serial_app.py` | 版本化命令/事件、UI、短文本与取消；P9-T06 |
| M9.V04 | `tests/ps_only/voice/`、`tests/end_to_end/voice/` | 独立状态 oracle、运行区间账本、重复切换与失败注入；P9-T05/07 |

内部辅助头与模块同目录；需要跨模块公开的 C++ 类型由集成者放入 `ps/include/`，字段以本规范、M10 与 M11 的单一权威定义生成，不另抄一套 wire/UAPI 布局。

## 3. 请求、事件与逻辑接口

<a id="m09v-if-002"></a>

**M09V-IF-002 — 身份。** 每个应用进程生成新 `instance`；每个被受理的播报获得不复用的 `request_id`，并绑定内部 `generation:uint64`。`segment_seq:uint32` 从 0 顺序递增。身份与 ASR 的 `session/capture_epoch/stream_generation` 分开保存、通过账本关联，不能相互代替。计数穷尽时拒绝新任务并要求受控重启，不回绕。向 JS/JSON 暴露的 64 位计数采用十进制字符串。

以下为待实现的逻辑 C++ 合同，接口不包含来自客户端的设备地址、模型路径或任意 shell 命令。

| 调用 / 事件 | 调用上下文与输入 | 接受 / 输出 / 失败语义 |
|---|---|---|
| `RequestSpeak(text, optional_asr_session)` | 串口/本地控制线程；先复制通过校验的文本 | 控制锁内原子保留请求槽与终态存储后返回 `ACCEPTED(request_id)`；拒绝无模型/硬件副作用 |
| `RequestCancel(request_id)` | 优先控制通道；活动或待执行请求 | 设置取消标志、封闭新段并唤醒 owner；返回受理状态，不能假称已静音/已释放 |
| `QueryState()` | 任意控制线程 | 短锁快照：模式、活动/待执行 ID、ASR session、取消状态、资源状态、最后终态；不等待模型/DMA |
| `RequestStartAsr(profile)` | READY、无排队播报、旧资源安全 | 经现有 M4/音频 owner 建新 epoch；保持原有限 profile 白名单 |
| `RequestShutdown()` | 优先控制通道 | 拒绝新业务、取消待执行播报、使活动任务走各自安全停止路径 |
| `ASR_FINAL / ASR_QUIESCENT` | M4 与 M5/音频 bridge 事实 | final 与资源回收分别记录；仅 final 不授予切换权 |
| `MODEL_QUIESCENT` | M10 owner | 该请求已封闭新模型工作、无在途 Generate/回调/临时借用；片间等待 ACK 不算请求级静止，不证明播放结束 |
| `OUTPUT_QUIESCENT` | M11 + M5 | 数字输出安全、相关引用结束及 guard 满足；详细证据由 M11 定义 |
| `MODEL_NOT_STARTED / OUTPUT_NOT_STARTED` | M9 控制器在发布域中原子证明 | 只用于该 owner 从未获准执行、没有该请求资源/借用的分支；不代替已启动 owner 的真实退出 |

<a id="m09v-num-001"></a>

**M09V-NUM-001 — 容量与背压。** 首版最多 1 个活动 TTS 请求和 1 个待执行请求；ASR 活动时只允许 1 个等待自然结束的 TTS 请求。文本/片段/token/源 PCM 限值以 M10 为准。受理前为每个请求保留本地终态槽；两个未发送终态占满时拒绝新播报，不覆盖未处理终态。取消/退出使用独立标志和唤醒路径，不能排在已满音频或普通请求队列之后。

`start` 遇活动或待执行播报返回 BUSY；`speak` 遇 FAULT/STOPPING/配置不就绪拒绝。等待期间不替换已受理文本，客户端必须先取消指定请求。串口通知失败可以使远端结果未知，但不能阻止 owner 收尾；本地记录传输错误与最后业务终态，保留空间有界，不承诺历史重放。终态历史最多保留最近 2 条：未发送终态不被覆盖，已发送摘要可由新受理请求按最旧优先回收；窗口外查询/取消返回 REQUEST_NOT_FOUND。取消 pending 只使该 pending 代次失效，不改变活动请求的 generation、owner 或输出。

## 4. 互斥与状态机

<a id="m09v-tm-001"></a>

**M09V-TM-001 — 计算许可。** 控制器维护 `compute_owner = NONE / ASR / TTS`。状态检查、许可变更和取消代次检查在同一短同步域线性化；模型初始化/预热、ASR Decode 与 TTS Generate 均遵守互斥。许可不是过期即自动释放的锁：只有旧 owner 确认调用、回调和引用退出才能转交。阻塞库调用、DMA 等待、队列等待、串口写、模型析构都在控制锁之外。

SINGLE_RESIDENT_SERIAL 在 BOOT 只初始化/预热 ASR；TTS 首次加载发生在受理播报后的受控转换，不能启动时双加载再宣称单驻留。BOOT 没有播报请求：控制器顺序发放仅供初始化/预热/必要析构的生命周期许可，分别绑定启动代次与 ASR 或 TTS owner。此许可不允许创建音频设备工作；初始化调用、回调和临时借用全部退出后归还，不等待不存在的请求级 OUTPUT_QUIESCENT。请求期 TTS 模式许可可派生同一 owner 的初始化子许可，但归还子许可不释放整个 TTS 模式。双驻留表示保留静止模型对象，不表示保留执行借用；切换驻留策略只在 READY 且无待执行任务时进行。

运行期 `MODEL_TRANSITION` 使用同样受仲裁、但绑定 transition_generation 的生命周期许可，分别交原模型 owner 销毁和新模型 owner 加载/预热，两者顺序执行，不创建采集或播放。单驻留切往 TTS 前先取得 ASR 完整静止、由 M4 销毁旧 stream/recognizer、退出析构借用并验证回收预算，之后才授予 TTS 初始化。单驻留播报结束后，若还有已受理 TTS，直接保持 TTS 驻留并服务下一请求；队列排空才进入 TO_ASR 转换，依次让 M10 销毁 TTS、证明释放/引用结束及回收预算、M4 重建/预热 ASR recognizer。ASR 初始化成功且 owner 退出生命周期借用之前不得公布 READY 或允许 start。等待截止、销毁/回收/加载失败均保持新业务封闭，按真实资源状态报告 FAULT，不继续加载来掩盖失败。每个阶段有独立期限，shutdown 仍等待当前 owner 安全退出，不强杀。在 MODEL_TRANSITION 时新 speak/start 返回 BUSY，已有取消/status/shutdown 继续可用。 TO_TTS 的取消与目标许可发放也在同一发布域裁决：取消先赢时不再授予任何尚未发出的 TTS 初始化/执行权；ASR 析构尚未开始且无转换借用时可保留 ASR 回 READY，已经开始则等该 owner 退出、验证回收后转 TO_ASR 重新加载 ASR（此时允许 TTS 从未加载，跳过其析构）。已有 TTS grant 的竞态必须等 M10 真实静止，不能改报 MODEL_NOT_STARTED；未授予的 TTS/输出 owner 才适用各自 NOT_STARTED。取消请求的终态等当前转换借用退出后发布；无论终态何时发布，ASR 可用前始终禁止 READY/start。

请求级退出为两个独立证明：`model_safe = MODEL_QUIESCENT OR MODEL_NOT_STARTED`，`output_safe = OUTPUT_QUIESCENT OR OUTPUT_NOT_STARTED`。每个 owner 的两种证明互斥且绑定该请求身份与原 generation。NOT_STARTED 仅能由控制器在同一发布域封闭后续动作后证明：从未向该 owner 发出请求的 start/configure/初始化/执行许可，且没有该请求的资源、回调或借用；仅保留别的请求留下的静止模型对象不算本请求启动。一旦发出许可，即使 owner 尚未执行或初始化失败，也必须等真实 owner 静止确认。无设备工作的 M11 已启动分支可按其正常静止协议确认，不得假造 last-frame ACK。超时、线程不响应、队列空均不能推出 NOT_STARTED。下文“双静止”与恢复门槛均采用这两个 owner 各自的安全证明。

<a id="m09v-tm-002"></a>

**M09V-TM-002 — 发布与取消顺序。** 取消、退出、故障处理优先于尚未线性化的正常完成。音频入队及终态提交在检查 request/generation 后，以同一短发布域完成；取消先获得该域则丢弃随后返回的旧结果。音频先发布则属于已提交旧请求，随后由 M11 取消处理，不能声称它从未播放。终态只提交一次，重复取消不得多次释放对象。

| 前态 | 事件 / guard | 后态与效果 |
|---|---|---|
| BOOT | 身份/profile 检查、按选定策略顺序初始化成功 | READY；失败公布能力不可用或 FAULT，不伪造模型已准备 |
| READY | 合法 start，且无待播请求 | ASR_STARTING → ASR_ACTIVE；按原 M4/M5 启动顺序 |
| READY | speak 被受理 | 双驻留进入 TTS_PREPARING；单驻留先 MODEL_TRANSITION(TO_TTS) 销毁 ASR，再取得 TTS 许可并加载 |
| ASR_STARTING / ASR_ACTIVE / ASR_DRAINING | speak，绑定当前 ASR session 且待执行槽空 | 保持当前 ASR 阶段；登记等待，禁止自动开始下一轮 |
| ASR_ACTIVE | 有限源真实 EOF | ASR_DRAINING；既有尾处理仅一次 |
| ASR_DRAINING | 健康 final、M4 退出及 M5/音频资源安全 | 有待播请求按驻留策略直接 PREPARING 或先 TO_TTS 转换，否则 READY |
| MODEL_TRANSITION(TO_TTS) | 源模型静止、销毁借用退出、回收预算合格且请求未取消 | TTS_PREPARING；在同一发布域校验有效代次后授予 TTS 初始化 |
| MODEL_TRANSITION(TO_TTS) | cancel 在目标 grant 前胜出 | 封闭目标动作；ASR 未动且无借用可回 READY，已动则等安全退出后 TO_ASR；不初始化被取消的 TTS |
| TTS_PREPARING | 完整分段计划已预检、M11 绑定计划、第一片段生成并被接受 | TTS_ACTIVE；按 V1 等非末片实际发送 ACK 后才生成下一片 |
| TTS_ACTIVE | 最后一段已交付 | OUTPUT_DRAINING；M9 集成适配器立即且仅一次调用 M11 finish_input，不等末片发送；另等 MODEL_QUIESCENT |
| TTS_PREPARING / TTS_ACTIVE / OUTPUT_DRAINING | 取消或可收尾错误 | OUTPUT_DRAINING；禁止后续段，等待模型/输出分别静止 |
| OUTPUT_DRAINING | model_safe 与 output_safe，相关请求引用归零 | 发布终态；有 pending 则重新 PREPARING；无 pending 时双驻留回 READY，单驻留进入 MODEL_TRANSITION(TO_ASR) |
| MODEL_TRANSITION(TO_ASR) | TTS 销毁及回收安全、ASR 重载/预热成功、生命周期借用退出 | READY；之前禁止新采集，失败进入 FAULT |
| 任意活动态 | 安全停止证据缺失或 owner 超期未退出 | FAULT；封闭新业务、保留未安全资源、持续监督 |
| 任意态 | shutdown | STOPPING；有限 ASR 自然结束、TTS 取消、所有 owner 安全后 STOPPED |

正常调用失败且安全收尾已经证实时，可以报告该请求 ERROR 后回 READY；无法证明安全时必须 FAULT。ASR 本轮失败时，不自动执行绑定该轮的待播请求，记录 `ASR_FAILED` 并释放尚未进入模型的请求槽。

M10 先交付完整不可变的 TtsSegmentPlan，M9/adapter 检查 request/generation 与取消状态后将 total_segments 及段身份交给 M11 configure。M9/adapter 是唯一的播放输入结束发送者：最后一段成功入队后立即 finish_input；非末段的入队成功不等于实际发送 ACK。M10 或 M11 不自行猜测完整请求结束。cancel/error 封闭工作并走取消收尾，不伪装正常 EOF。完整文本预检失败且两个 owner 均未启动时，可用 NOT_STARTED 证明直接安全报错；若已向 M10 发准备许可，则仍需 M10 真实退出。

## 5. ASR 切出和恢复合同

<a id="m09v-tm-003"></a>

**M09V-TM-003 — 继承有限窗口。** 当前真实 MIC 采用 `finish_finite_window`。等待播报时继续消费当前已选窗口音频，直至自然 EOF；不通过关闭读取端、kill 进程、伪造 EOF 或在途 terminate 来制造完整 final。切换耗时包含窗口剩余时间及 ASR 积压处理。即时停采仍由 [Issue #2](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/2) 跟踪，持续实麦能力由 [Issue #4](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/4) 跟踪；本扩展不关闭它们。

<a id="m09v-tm-004"></a>

**M09V-TM-004 — 切出门槛。** ASR→TTS 要同时满足：源已结束；本轮结果已按原合同处理；M4 无在途 Decode/Custom Op 与旧 stream 借用；M5 证明相关设备不再访问旧缓冲；M2 队列/租约已处理。M4 bridge 必须提供这些具体事实或链接已有接口，不能只返回一个未经证明的 `idle=true`。部分板级能力缺失只阻塞对应真实切换，host/mock 可以继续。

<a id="m09v-tm-005"></a>

**M09V-TM-005 — 播放后的新流。** 恢复 ASR 前必须同时获得第 4 节的 model_safe 和 output_safe；已启动 owner 需要真实 MODEL_QUIESCENT / OUTPUT_QUIESCENT。清空旧代次 PCM/前处理缓存，由原 owner 结束旧 stream、建立新 epoch/stream，等 READY 再允许采集。播放时不得把 MIC 数据积压后补送给 ASR。共享 I²S 时钟是否持续由冻结 profile 决定，不把停止采集解释为任意切断 DAC 所用时钟。

首版默认回 READY 等显式 start，无自动开麦或重连自动录音。TTS pending 队列排空前不启动 ASR；连续对话的自动恢复是后续版本能力。

READY 表示选定策略下 ASR recognizer 已可用且没有转换借用；单驻留的最后 tts_end 可以早于 READY，因为 TTS 请求已经安全结束，而 ASR 重载仍在 MODEL_TRANSITION。PC 必须按模式事件使能 start，不以 tts_end 推断已可录音。

## 6. 错误、取消与期限

<a id="m09v-err-001"></a>

**M09V-ERR-001 — 取消不等于销毁。** 待执行请求取消可立即生成 CANCELLED 终态；活动请求需区分 `cancel_accepted`、输出静默、MODEL_QUIESCENT、OUTPUT_QUIESCENT。控制线程不杀死持有设备资源的线程，不销毁在途 ORT session。M10 当前句无法中断时等待其返回，并丢弃迟到波形。M11 静音可早于模型返回，静音成功不授予 ASR 计算许可。

<a id="m09v-err-002"></a>

**M09V-ERR-002 — 独立超期监督。** 等待 ASR 自然结束、模型初始化/Generate、输出排空、资源回收各有以 CLOCK_MONOTONIC 为基准的独立期限，数值由 P9-T02/03/07 冻结（TBD-TTS-05）。超期监视不能依赖同一可能阻塞的 worker、DMA IRQ 或停止的 BCLK。`WAIT_EXPIRED` 只表示观察者等待截止；未证实安全时保留对象与 lease、进入 FAULT，不宣称已停止。无人持有资源后才能销毁模型/卸载驱动；进程退出不代替设备停止证明。

<a id="m09v-err-003"></a>

**M09V-ERR-003 — 故障恢复。** FAULT 时 status 可用，start/speak 拒绝；仅显式运维恢复并重新校验硬件/profile、模型与所有权后返回 READY。发生共享 reset 时必须失效受影响的 ASR/TTS generation，不能局部复位后继续发布旧结果。首版应用接口不暴露 FPGA 重配置；开发过程中同一联合 bitstream 与 DT 支持采集和播放，不能每轮切 overlay 代替模式切换。

<a id="m09v-err-004"></a>

**M09V-ERR-004 — 连接丢失。** 沿用串口无可靠断线检测的约束：断开不等于取消、自然 EOF 或资源释放。已受理的有限任务按原语义完成，重连查询当前 instance/state，不自动重发 speak/start/stop/cancel；不能恢复的远端结果标 UNKNOWN。未受理的部分 JSON 不执行。收到新 instance 后清空 PC 的旧活动关联，禁止旧请求重新播报。

## 7. 串口 `voice_serial_v2` 扩展

<a id="m09v-if-003"></a>

**M09V-IF-003 — 显式版本。** 原 `console_demo` 与 `serial_control_v1` 保留原合同；v1 不接受 TTS 文本。本功能使用显式选定的 `voice_serial_v2` profile，wire `v:2`，只有 P8-S04 证明 UART/getty/shell/kernel console 独占与回退后才启用；相关板级门槛见 [Issue #12](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/12)。部署时选定一个 protocol profile，不以同口自动试探/混发 v1 与 v2。PC 先读 v2 hello，核对能力，再使能播报。

v2 继承 v1 的 UTF-8 JSONL 按字节分帧、raw termios、诊断分离及单客户端规则。hello 每 2 秒可发，包含 instance、实际模式、ASR session、active/pending TTS ID、`capabilities:["asr_finite","tts_speak","tts_cancel"]`、已验证 profile ID、当前驻留策略；能力未验证则不公布。所有命令包含 v/instance/id/op；ID 沿用最多 64 个 ASCII 字母、数字、下划线或连字符。

资格测试与部署发布分开：T02/T04 的模型、格式/停止子项及 P8-S04 UART 独占已有证据后，可显式启动 `validation_mode=true, deployable=false` 的受控测试 profile，公布带该标记的测试能力以执行首次 T07；不能假称 T07 已完成。未冻结硬件字段或缺局部安全证据的 profile 仍禁止真板启动。只有对应 TTS-Gate 完成后才发布部署能力；host/mock/PTY profile 不能自动迁移为真 UART profile。

| op | 额外必需字段 | 允许状态 / 语义 |
|---|---|---|
| start | profile | READY 且无待播；保持既有有限 ASR 行为 |
| stop | session | 仅作用于 ASR，仍是本轮结束后停止 |
| status | 无 | 所有可响应状态；返回真实资源状态与最后 ASR/TTS 终态摘要 |
| speak | text；ASR_STARTING/ACTIVE/DRAINING 还必须有当前 asr_session | READY 立即准备；ASR 时绑定当前会话等待正常收尾；TTS 时最多排 1 个；其他状态禁止携带过期 asr_session，不接受客户端模型/音色/设备路径 |
| cancel_tts | request_id | 取消活动/待执行播报；保留的最近 2 条终态可返回已终结状态，窗口外或未知 ID 返回 REQUEST_NOT_FOUND |

<a id="m09v-if-004"></a>

**M09V-IF-004 — 帧与受理。** speak 整帧最多 2 KiB（含 LF，按编码后字节），解码后的 text 再按 M10 限值检查；其他控制请求仍最多 1 KiB；板端帧总上限仍 16 KiB。未知字段/op、旧 instance、非法 UTF-8、错误 asr_session、未验证 profile 和超限请求均拒绝，不截短文本。客户端命令 id 在当前 instance 内不得复用；板端至少检查活动、待执行和已保留终态的重复 id 并拒绝，窗口外不承诺去重。断线/超时后禁止自动重发。

受理 speak 后回复 `ok:true, accepted:true, request_id`，随后异步发事件；收到 reply 即结束该控制命令的在途状态，不能等整段播报结束才释放客户端命令槽。业务请求仍可执行，下一条 cancel/status 因此可以发送。拒绝回复明确错误：INVALID_REQUEST、UNSUPPORTED_VERSION、INSTANCE_MISMATCH、SESSION_MISMATCH、BUSY、NOT_READY、REQUEST_NOT_FOUND、TEXT_LIMIT、IO_ERROR。

示例仅说明字段，`demo-tts` 不表示存在已验证部署 profile：

```jsonl
{"v":2,"instance":"run-a1","id":"cmd-9","op":"speak","text":"本轮录音已经结束。"}
{"v":2,"type":"reply","instance":"run-a1","id":"cmd-9","ok":true,"accepted":true,"request_id":"tts-1"}
{"v":2,"type":"tts_state","instance":"run-a1","request_id":"tts-1","state":"SYNTHESIZING"}
{"v":2,"type":"tts_state","instance":"run-a1","request_id":"tts-1","state":"PLAYING"}
{"v":2,"type":"tts_end","instance":"run-a1","request_id":"tts-1","outcome":"COMPLETED","resources_safe":true,"partial_played":false,"confirmed_output_frames":"32000"}
```

<a id="m09v-if-005"></a>

**M09V-IF-005 — 事件与完成。** 可合并的进度仅为状态快照：QUEUED/SYNTHESIZING/PLAYING/DRAINING；请求唯一终态为 COMPLETED/CANCELLED/ERROR，带 resources_safe 和错误码（适用时）。未安全的失败可先发 error + FAULT 状态，安全性未知不发 CANCELLED/COMPLETED 成功收尾。`tts_end` 必须在本请求 owner 均退出后生成；ASR final、TTS 合成结束、DMA callback 都不能直接触发它。正常终态发布后仅保留有界摘要，不声称可查询完整历史音频/文本。

tts_end 必须带 `confirmed_output_frames`（完整内容 frame 在数字输出端实发的精确十进制计数；无法精确确定时为 JSON null）与 `partial_played`（布尔 true/false 或字符串 "unknown"）。COMPLETED 的 partial_played=false，表示整请求完成；CANCELLED/ERROR 已确认任何内容 frame 实发时为 true，已证明一个也未发时为 false，无法判断是否已经发出时为 "unknown"。这些字段来自 M11 已确认的物理帧事实，不从已生成/入队/提交 DMA 的 PCM 数推断，不代表模拟声音被听到；故障后仅有下界时计数为 null，同时可保留非零已发事实来标 true。后段失败必须如实反映先前片段的输出。

<a id="m09v-num-002"></a>

**M09V-NUM-002 — 控制优先。** 延用有界串口发送队列并为 reply/error/终态预留槽；进度可合并，已发出的一帧不能插入别的帧。队列阻塞不得占用模型、播放或控制锁。115200 8N1 的 11,520 B/s 是理想有效带宽：2 KiB speak 帧理论线时约 178 ms，16 KiB 约 1.42 s；不得承诺任意大帧中途的毫秒级取消。PCM 留在板内，不经串口传输。

<a id="m09v-fr-003"></a>

**M09V-FR-003 — 上位机。** PC 显示“等待当前录音结束 / 合成中 / 播放中 / 正在收尾 / 可录音 / 故障”，状态由板端事件驱动。完整 final 后可让 PC 总结，再显式提交短文本播报；partial 不触发自动播报。首版使用固定回复 stub 验证控制，再接外部模型。发送 speak 时校验实例、文本限值和队列；界面取消立即提交 cancel_tts，不等待模型线程。无端口独占证据时只保留阶段 A 被动显示，禁止向自动登录 shell 注入 JSON/文本。

### 7.1 领航者复读演示 profile

此资格 profile 保持 `validation_mode=true`、`deployable=false`。原 v1 与仅播报 v2 的客户端仍可使用各自能力。复读机的板端模式由同一独占、115200 8N1 的 v2 UART 控制，启动默认为手工 `tts`。

| 能力 | 命令或事件 | 约定 |
| --- | --- | --- |
| `voice_modes` | `set_mode`，`mode: "asr"\|"tts"` | ASR 进入待录状态，手动录制后发布 `asr_final`。TTS 通过 `speak` 播报用户提供的文本。活动 TTS 拒绝切换。录制中的切换等待当前有限采集安全结束，并丢弃旧模式的未完成文本。 |
| `capture_controls` | `capture_start`、`capture_stop`、`capture_restart`，无附加字段 | 开始与重录直接进入手动采集，由停止或句长上限结束。停止让当前有限窗安全结束，转录已有音频，随后回到待录状态。重录丢弃旧轮结果并开启新采集。收尾及播报期间拒绝录制命令。 |
| `manual_replay` | ASR 模式使用 `speak` | 只有待录状态下的显式命令可播报本轮非空定稿。`text` 必须和板端最后一次 ASR 定稿一致。开始、重录和切换模式清除板端定稿，过期或不匹配的复读返回 `REPLAY_TEXT_MISMATCH`。排空后保持待录。 |
| `audio_controls` | `set_audio`，`mic_sensitivity`、`speaker_level` | 两字段为 0–100 整数，默认 50 和 100。手动采集 profile 仅使用扬声器数字电平，保留灵敏度字段供协议兼容。扬声器电平是下一条播报的数字衰减，100 保持原固定 0.25 满量程增益。 |
| `waveform` | `waveform`，`channel: "input"\|"output"`、`seq`、`bins` | 每帧最多 24 对有符号 16 位 PCM 最小值和最大值。输入来自 ADC，输出来自衰减后提交的数字 PCM。每路序号按本实例递增。可覆盖旧预览，最高约 7 帧/秒。控制回复及终态优先，预览不负责声音实发证明。 |

hello 公布 `voice_modes` 列表、布尔 `audio_controls` 和能力集合。hello、状态广播和成功控制回复带 `mode`、`voice_state`、`capture_armed`、`mic_sensitivity`、`speaker_level`。状态包括 IDLE、LISTENING、RECORDING、TRANSCRIBING、SYNTHESIZING、PLAYING、DRAINING 和 FAULT。定稿 `asr_final` 带 `text` 和十进制字符串 `epoch`。停止时没有可公布的转录，板端报告 `NO_SPEECH`。

手动采集复用 E 镜像同一套 RX 和 TX。RX 按 2×4096 样本安全排空及重臂，ASR 流与重采样相位跨窗保留。待录时 RX 资源关闭。ASR 流关闭和 RX 退出后才受理手动复读，TX 确认实际末帧、安全排空和静音消响后回到待录。短窗之间仍有未采样间隙，原始 PCM 留在板内。

## 8. 参数与测量

| 参数 | 状态 / 权威 | 取证任务与阻塞 |
|---|---|---|
| 单模型执行、有限 ASR、显式恢复、M4/M5 owner | Fixed 用户需求 / 既有合同 | 所有实现与独立事件测试必须遵守 |
| DUAL_RESIDENT_SERIAL 优先；SINGLE_RESIDENT_SERIAL 备选 | Proposed 选择策略 | P9-T02/05，TBD-TTS-02；未闭合不宣称常驻可部署 |
| 1 活动 + 1 待执行请求；wire v2 与长度 | Proposed Contract 的参考上限 | host 原型按此测试；更改须升 profile/fixture，不由 agent 任意放宽 |
| 句长/token/音频上限 | M10 唯一定义 | P9-T01/02；超限先拒绝/分句，不传入无界模型 |
| 各阶段超时、内存余量、消响 guard、长稳轮次、体验门槛 | TBD-TTS-02/05 | P9-T02/03 提案，P9-T07 测试前冻结 |
| wire 最终 fixture / ARM32 集成构建 | TBD-TTS-06 | P9-T06；不能把 v1 控制台链路当 v2 可用 |

<a id="m09v-num-003"></a>

**M09V-NUM-003 — 时间口径。** 板端单调时钟分别记录 request_received、accepted、asr_window_end、asr_quiescent、tts_init_begin/end、segment_generate_begin/end、first_valid_frame_sent、last_valid_frame_sent、model_quiescent、output_quiescent、ready。请求到首声使用 first_valid_frame_sent−request_received，并单列等待 ASR 和加载时间；真正扬声器首声若未外测必须标“数字输出代理指标”。恢复时延包含单驻留模式的 ASR 重载。跨 PC/板卡时间不直接相减；RTF 与 ASR 原 2× 目标分别报告，不能将播放期间暂停计成 ASR 加速收益。

first_valid_frame_sent 取 M11 AUDIO_STARTED 的首内容 frame 首 slot 开始发送边沿；last_valid_frame_sent 与 confirmed_output_frames 取完整 frame 的末边沿。跨音频/系统时钟域时间记录须有同步及校准方法；无法对应时不填造精确物理时间。

## 9. 验收执行合同

以下测试均 NOT_RUN；对应板级前置不足只阻塞该层，不能以 mock 通过关闭实板项。需求→任务→测试的逐项映射在[追踪表](../verification/REQUIREMENTS_TRACEABILITY.md)。

| Test | 输入与操作 | 独立 oracle / 失败条件 / 证据 |
|---|---|---|
| T-SWITCH-01 | mock M4/M10，在 BOOT/请求初始化、单驻留卸载/重载、Decode、Generate 前后设 barrier；两模式、pending有/无、TO_TTS 析构前/中取消、重复 start/speak、晚到回调 | 预写 owner 状态机与单调区间，ASR/TTS Run 和初始化区间不得重叠；BOOT 不等待不存在的输出 ACK；单驻留重载成功前不 READY，有 pending 不重载 ASR；失败保持封闭，无双 grant、无借用中销毁；保存事件账本 |
| T-SWITCH-02 | 已知有限 PCM，采集中和 EOF/清理之间请求 speak；注入 ASR 错误、final 后清理失败 | 与原 M4 该输入 final、样本数、EOF 次数一致；等待窗口而非截断；资源未安全无 TTS Run；保存输入 hash/文本/采集与收尾事实 |
| T-SWITCH-03 | 在受理前、PREPARING、Generate 内、音频入队前后、末帧/终态竞争时取消；pending取消、重复取消、旧 generation；后段失败 | 用受控调度列出两种发布线性化顺序；终态恰一次、旧波形不进新请求、静音不冒充模型退出；pending取消不伤活动请求；partial_played/frames 含未知分支；记录引用计数与事件 |
| T-SWITCH-04 | 分别缺少 MODEL_QUIESCENT、DMA 停止、FIFO 空、最后帧、guard；BCLK 停止与迟到状态；configure/grant 前后失败 | 独立证据向量各置缺失；已 grant 不得用 NOT_STARTED，真正未启动才可原子证明；任一必需证明缺失禁止 READY/start；时间到只 FAULT/WAIT_EXPIRED；恢复后首轮音频无旧样本 |
| T-SWITCH-05 | v1/v2 profile、中文 UTF-8 任意切片、1/2/16 KiB 边界、非法字段、重复 id、旧实例、活动+pending满；取消/status | 固定 wire fixture 与独立 mock 受理账本；错误帧零模型副作用；受理回复释放命令槽；控制不被满PCM队列锁住；PTY 与真 UART 分开 |
| T-SWITCH-06 | 冻结同一 ASR/板级 profile，有限实麦→固定中文短句→重新有限实麦；再用锁定 WAV 重放 | 实麦观察首句可识别且不混入播报；确定性回放前后 ASR 文本/样本边界与 baseline 一致；记录音频监听、资源回收与实际部署 hash |
| T-SWITCH-07 | 双驻留与单驻留分别按冻结负载重复切换、长句、单/双线程，测预热前后RSS/PSS/CMA/项目分配账本 | 无持续增长、无越界/丢样/欠载，阈值与轮次测试前固定；现有 CMA Issue #1 判据不因新测试被放宽；性能结论按实测单列 |
| T-SWITCH-08 | 慢串口/拔线、请求被接受后丢回复、worker异常、无IRQ/回收阻塞、shutdown、重新连接 | 串口失败不阻止安全收尾；无自动重播/录音；控制可观察FAULT，未证安全资源保留；按匹配实例恢复，记录未执行板级场景 |

首个功能 Gate 需要真实 ASR→播放→ASR 以及安全收尾证据；独立 TTS WAV、RTL 或 UI 演示只能签核其层级。详情见[TTS 开发计划](../TTS_DEVELOPMENT_PLAN.md)。

## 10. 开放项与来源

TBD-TTS-01～06 在 ADR 唯一登记；本页引用而不另立未知数表。已知关联问题为 #1（CMA）、#2（实麦即时停采）、#3（加速 DMA 故障恢复）、#4（持续采集）、#10（overlay 生命周期）、#12（UART 独占）。本版通过有限窗口、单镜像和独占门槛限定功能范围，不宣称解决这些问题。

版本化接口变更、身份字段、线程许可、恢复握手或缓冲生命周期变化必须进入既有架构/技术评审。只选择 CPU_ONLY 完成首个 TTS 闭环不代表 HYBRID 切换已验证；实际启用的每种 ASR profile 分别取证。
