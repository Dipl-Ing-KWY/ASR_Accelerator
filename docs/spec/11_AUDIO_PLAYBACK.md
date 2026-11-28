# M11 — 中文 TTS 音频播放

> v0.1 · 2026-11-27 · Proposed · T-PLAY-01～06 均为 NOT_RUN。本规格供 P9 实现与独立验证使用。受审基线为 `f85812f81337460b5f8e29cd6d286bb9e441e294`。既有有限 MIC 录音证据覆盖 ADC 方向；DAC 播放的电气路径、DMA 通道和静音收尾另行取证。

导航：[增量计划](../TTS_DEVELOPMENT_PLAN.md) · [模式控制 M9B](09B_SPEECH_MODE_CONTROL.md) · [TTS 运行时 M10](10_TTS_RUNTIME.md) · [公共合同](00_INTERFACE_CONTRACT.md) · [M5](05_SHARED_MEMORY_DMA.md) · [ADR](../decisions/ARCHITECTURE_DECISIONS.md)

## 1. 边界与路径

<a id="m11-fr-001"></a>

**M11-FR-001**　M11 接受 M10 已生成的有限单声道波形，在 PS 上进行连续重采样、量化与声道排列，将周期数据经 M5 送到 PL，在音频时钟域按序送至 ES8388 DAC。每个请求可追溯到实际发出的数字帧和输出安全静默时间。硬件每帧含冻结 profile 规定的所有 slot，计数单位为完整 frame。

| 资源 | 唯一职责与交接 |
|---|---|
| M9B 模式控制 | 维护 ASR/TTS 模式与计算互斥。进入 TTS 前按 M9A 的 `finish_finite_window` 收尾并等待正常 ASR final、采集资源安全退出。M11 不向采集发强制截断。 |
| M10 TTS worker | 使用选定的 sherpa-onnx 1.12.40 / ORT 1.24.4 VITS CPU EP。首版完整生成短句后交付 native mono f32。两模型可按内存预算驻留，ASR/TTS 的 Run 互斥。后续句间流水由 P9-T08 另验。 |
| M11 播放 worker / PL TX | 播放输入所有权、转换状态、有界提交、AXIS 接收、异步 FIFO、串行发送、播放事件和异常事实。 |
| M5 | 持有音频 MM2S 设备/通道、DMA 编程、descriptor、地址映射、coherent period lease、发布屏障、终止与回调屏障。M11 仅经 M5 提交、等待和请求恢复。 |
| M1 板级 audio_profile_manager | 统一管理采集/播放共用的 ES8388 I²C、时钟、静音与板级路由。按已核对的配置序列切换并回复可验证状态；M11 不另设 I²C 写入者。 |

播放数据方向为 PS DDR 中的 TX period → 音频 MM2S → AXI4-Stream → PL 异步 FIFO → I²S TX → ES8388 DAC → 经核对的模拟输出。与数据分开，控制沿 M9B → M11 → M5 / 板级 profile owner / PL TX，完成与故障反向归约到 M9B。

<a id="m11-fr-002"></a>

**M11-FR-002**　P9-T03 先从当前可复建的 BD/XSA、IP 参数、DT 和固定 Linux provider 核验既有音频 DMA 是否提供可绑定的 MM2S、是否可独立停机，及 reset 是否波及采集 S2MM。缺可用方向时建立独立音频 TX 路径。加速器 MM2S 仍归加速通道；共享它需要新的路由、仲裁、恢复与回归合同。不得从 MIC SG S2MM 通过推断 TX 已通。

P9-T03 使用有限 MIC profile 的基线时钟；现有实验的 DAC 曾保持断电/静音。以示波/逻辑分析仪或信号侧等效可校准探头记录配置前后 MCLK/BCLK/LRCK，核对不会因 DAC 开启而使已验采集时基失效。后续复测同基线录音。[有限 MIC 板级合同](implementation/M1_M5_P2_004_MIC_BOARD.md) · [M1 采集](01_AUDIO_CAPTURE.md) · [M9A 有限窗口](09A_PS_SERIAL_PROTOTYPE.md)

## 2. 实施单元与顺序

下表目录均为规划落点，表示实现阶段的归属。优先扩展已有 profile、重采样、HAL 和驱动单元。逻辑字段不直接复制为第二套公共结构。

| 单元 | 规划落点 | 依赖与首份交付 |
|---|---|---|
| M11.S01 profile / 格式 | `ps/app/audio/`，配合 M1 | P9-T03 建时钟、物理路由、PCM / slot 映射、reset 与证据表，生成带版本与 hash 的 profile。 |
| M11.S02 重采样 / PCM | `ps/app/audio/` | 复用 M2 已有实现；给定合成 profile 即可验证上采样、尾部、数值与布局。 |
| M11.S03 播放队列与控制 | `ps/app/audio/` | 与 M9B/M10 约定同一身份、队列移交和终态；用独立虚拟设备验证阻塞、取消与期限。 |
| M11.S04 M5 TX 适配 | `ps/pl_hal/`、`ps/driver/`，M5 主责 | P9-T03 冻结通道、拓扑及停止证明，交付受控 period 队列、状态与回收证据。 |
| M11.S05 TX FIFO / I²S | `pl/rtl/audio/`、`pl/tb/audio/` | 独立 BFM 核对跨域、逐位时序、中断和末帧 ACK。P9-T03 前只用合成 profile。 |
| M11.S06 板级联调 / 遥测 | 复用上述目录的板级入口与报告约定 | P9-T04 固定 WAV 实播，P9-T07 真实模式往返；P9-T08 在稳定基线后评估优化。 |

## 3. 播放服务逻辑接口

<a id="m11-if-001"></a>

**M11-IF-001**　下表是新增逻辑操作，不表示既有 C++ 签名、字符设备或 ioctl。请求关联键为 `request_id, generation`，M11 将其绑定到单调分配、在旧引用仍存活时不得重用的 `playback_epoch`；分段使用 M10 的 `segment_seq`。同一时刻至多一个请求持有输出。所有变更在 owner 的短临界区裁决，长等待在锁外进行。

| 操作 / 调用方 | 输入与接受条件 | 线性化点与结果 |
|---|---|---|
| `configure` / 模式控制 | 冻结 profile、请求身份、期望 native rate 和 M10 前端已预检的整请求段数（内部控制元数据）；旧输出已静止、旧 lease 和 worker guard 已退出，控制器已授予播放许可。 | 先验证参数/版本，再预留空闲 owner；准备成功发布新 epoch，错误回滚或进入可见恢复。运行中改配置返回 BUSY。 |
| `enqueue_owned(block)` / M10 经 M9B 集成适配器 | 匹配请求；连续 `segment_seq` 的完整短句，native rate 与模型 manifest 相同，单声道、连续 f32、正帧数且 payload 长度准确；遵从 M10 上界。 | 在容量、身份、取消 fence 及段级顺序均复核后的同一边沿转移拥有权，或把整段显式复制入独占缓冲后原子发布。拒绝、取消和等待超时均不夺权、不推进序号。不留借用的库回调指针。 |
| `finish_input` / M9B 集成适配器 | 同一请求的最后一次成功入队之后，携带最终段数和 native 总帧数。 | 末段已移交，段数等于预检计划 K 且源帧数与已接纳总数一致则登记 EOF，排在已接纳数据之后。相同 EOF 幂等；冲突 EOF 或封口后再入队都拒绝。有序 EOF 恰一次触发尾部处理。 |
| `request_cancel` / 控制器 | 匹配请求，单独控制槽，无需等待数据队列空间。 | 锁存 fence，立即关闭正常入队/提交许可，唤醒满队列等待者，返回 STOPPING 或已有终态；重复调用幂等。之后由可睡眠 worker 协调停止。 |
| `query_status` / 控制器、观测者 | 按请求身份读取。 | 返回一致的 phase、outcome、首错、epoch、计数、截止时间、mute/lease/回调/静默证明位；读无副作用。旧身份报 STALE，不能清除当前状态。 |
| `await_quiescent` / 控制器 | 匹配身份和调用方等待 deadline，可在 STOPPING 时调用。 | 等待确定的 OUTPUT_QUIESCENT 或返回 WAIT_TIMEOUT / OFFLINE 及未满足项。等待超时不授权 free、改时钟或恢复采集。 |

<a id="m11-if-002"></a>

**M11-IF-002**　首版每个源 block 是一个完整短句。使用 [M10 的唯一 OwnedAudioBlock 定义](10_TTS_RUNTIME.md)，沿用其 request_id、generation、segment_seq、native_sample_rate_hz、num_frames 和 samples。M11 可分块重采样、分 period 提交，内部连续索引另记 `first_native_frame, first_output_frame, period_seq`，不复用段号作 DMA slot 身份。受理时核对采样率、通道数、格式、帧数与字节乘积、实际容量、序号连续性及 f32 有限且位于 M10 规定的 [-1,1]；失败时报告具体段和首个坏索引。零长 DATA 为非法；产品请求 K≥1，未收到全部 K 段不能正常 finish_input。仅独立合成 fixture 可配置 K=0 的空 EOF，数字帧数为零，不发 AUDIO_STARTED。取消前任何 DATA 都未到时，仍走取消收尾并报告实际零已发帧。

源波形容量与每段上限引用 [M10](10_TTS_RUNTIME.md)。若 M10/M11 使用同一有界队列，移动只记一份分配；独立复制、处理中尚存活的输入和重采样临时输出分别计入峰值。队列满允许返回 WOULD_BLOCK 或带期限可取消等待；超出单块最大容量立即拒绝。等待不持 profile、M5 或 provider 锁。显式 copy 先预留有界容量，在短发布锁外复制；线性化前再次校验身份及取消 fence，失败退还预留。move/copy 路径都遵循 M10 定义的同时存活源 PCM 上限。

<a id="m11-if-003"></a>

**M11-IF-003**　PL 接口在 P9-T03 逐项冻结并生成配置，表中列出双方必须一致的语义。领航者 V3.9 [固定 WAV 资格接口](implementation/M11_P9_T03_NAVIGATOR_TX.md)给出首个 `deployable=false` 板级实例，包含信号、地址、DMA 与停机证据。

| 接口 / 时钟域 | 有效条件与应答 |
|---|---|
| MM2S → TX，AXIS 时钟 | TVALID/TREADY 同拍置位才接受 TDATA；stall 期间生产者保持 TDATA/TKEEP/TLAST 与 TVALID。TX 保留完整 frame 的每个 slot 后再承认帧入 FIFO；FIFO 满经本域背压。 |
| DMA period 边界 | TLAST 标识传输 packet 边界；按已冻结的 bus width、TKEEP、slot byte layout 解包。在允许 DMA issue 前原子绑定 period 的 epoch/序号、有效帧配额、可传字节、对齐与尾部标记；跨域向发送端传递完整帧及其归属。 |
| FIFO 写 AXIS / 读音频 | 多位帧通过经 CDC 审查的异步 FIFO；满/空在各自域使用。epoch/目标帧/停止请求、应答及多位计数使用握手快照；单 bit 同步后拼接变化的总线不可作为证据。 |
| TX → Codec，BCLK / LRCK | 按已验证的主从、发射/锁存边沿、slot 极性、MSB 延迟、有效位、串行位序输出 SD；从完整帧边界开始。未承载内容的 slot 发 profile 静音。 |
| 控制 / reset / IRQ | 双域同步释放 reset；未见双方 ready 时禁止接纳/播放。状态可读，事件可通过 IRQ 唤醒和显式快照复核。保留首错、代际、事件序与 ACK；迟 IRQ 不清新代状态。 |

物理地址、CSR offset/访问宽度、reset 值、控制域、reserved/WSTRB、清错/W1C 与 IRQ 路由/极性由 P9-T03 产出；M5 独占相关 UAPI 和设备映射。需随冻结 profile 写明长度单位、配置只在何种 idle 生效、状态读取的副作用和快照寿命。生产打包不可借用 ADC 捕获容器或加速器 packet 的默认值。

## 4. 连续重采样与数值

<a id="m11-num-001"></a>

**M11-NUM-001**　源采样率来自部署的单一 M10 模型及实际输出。候选 AISHELL3 low 为 8 kHz，Piper huayan x_low 为 16 kHz。若模型实际输出、manifest 或段内格式有冲突则拒绝。M11 将 native rate 真正重采样至经验证的 DAC frame rate；修改 WAV / block 的采样率标签不能改变样本时基。

<a id="m11-num-002"></a>

**M11-NUM-002**　复用 M2 的重采样算法实现，M11 为每个请求单独建立 context；capture context、滤波历史、分数相位、索引和热状态不共享。请求内按原序跨任意输入块、段和 DMA period 保持历史；仅新请求初始化。一次有序 EOF 处理最后的源帧并 flush 恰一次。取消丢弃尚未发出的尾部与旧状态，不调用正常 flush。相同采样率可按冻结 profile 旁路并精确保留帧数。[M2 连续重采样合同](02_AUDIO_PREPROCESSING.md)

滤波器实现/版本、系数或可复建参数、边界扩展、延迟与实际输出计数函数在 profile 中留痕。每次仅按真正产生的输出前进索引；零输出的中间小块合法。空流不能靠 flush 产生数据。PC/ARM 分别与独立参考做一次性整段、随机分割、首尾和相位对照；容差在观察结果前登记。

<a id="m11-num-003"></a>

**M11-NUM-003**　量化以冻结的有符号有效位数 W 为参数。对有限输入 x，计算 `q = clamp(roundTiesToEven(clamp(x,−1,1) × 2^(W−1)), −2^(W−1), 2^(W−1)−1)`。在足以表达结果的中间精度执行乘法、舍入和饱和再收窄；数字静音及正负零映射为 0；NaN/Inf 导致显式错误。记录滤波后有限值过冲的饱和数；M10 源样本越界在入队时拒绝；若重采样后首次产生非有限值则停止提交并记转换故障。测试覆盖两端、半 LSB 偶舍入与负数。

<a id="m11-num-004"></a>

**M11-NUM-004**　按 profile 决定复制 mono 到哪些 DAC slot、哪些 slot 静音；每个启用 slot 使用同一量化样本。分别固定 DDR 容器字节序、二补码有效位的位置、填充位、左右声道顺序、串行 MSB 延迟和 bit/slot 数。valid frames、逻辑 PCM 字节、descriptor 的 DMA span 和分配容量分别计数，不把最后一个 period 的内存对齐 padding 送成可听帧。P9-T03 应选择只传全部有效字节，或由 TX 根据事先绑定的有效帧数验证并剔除 padding；两端必须使用同一约定。

## 5. 播放、排空与模式切换

<a id="m11-tm-001"></a>

**M11-TM-001**　请求按下表推进。身份校验先于改变状态；当前请求同一裁决点上先锁存故障事实，取消 fence 优先于正常提交、EOF/末帧成功发布；deadline 到达时不得发布晚到的正常成功。已发布的历史事件不可改写。记录取消和故障事实即使同拍发生。控制与 deadline 在独立执行上下文运行，不依赖正常数据队列、IRQ、BCLK 或被 provider 阻塞的线程。

| 当前状态 | 触发条件 | 后继 / 可观察动作 |
|---|---|---|
| IDLE | configure，M9B 授权、旧代安全、profile 已核对 | PREPARING，绑定身份；profile owner 静音、检查时钟与设备，M5 预留 TX 资源。 |
| PREPARING | 首段为非末段，双域 ready、首批有效 period 提交、首帧可用、DAC 路由已核验 | PLAYING。由实际音频域边沿产生 AUDIO_STARTED。只做预挂不发此事件。 |
| PLAYING | BCLK 域实发非末段的最后完整 frame | BETWEEN_SEGMENTS，发该段 ACK，持续计划静音。 |
| BETWEEN_SEGMENTS | 接受下一非末段，完成身份/序号检查并满足该段有效预充量 | 在完整帧边界恢复 PLAYING；初次接纳与实际启动可分开观察。 |
| PREPARING / BETWEEN_SEGMENTS | 成功接纳计划中的末段（K=1 对应首段，K≥2 对应句间到来的段 K−1） | 入队与状态变更同时提交为 FINAL_QUEUED，立即答复接受。此时可收 finish_input，末段保持待发；前段 ACK 不阻塞 EOF 控制。 |
| FINAL_QUEUED | 匹配的 finish_input，K 段及 native 总数均满足 | 先封口并进入 DRAINING，再完成一次 flush 和尾 period 提交；实际起播仍须双域 ready、首帧可用、DAC 路由核验及有限尾预充满足，与非末首段相同。EOF 可先于 worker 调度或任何末段 DMA 准备，不能绕过这些 guard。K=1 的首次 AUDIO_STARTED 可在 DRAINING 出现。 |
| PREPARING | 仅合成 fixture 的 K=0 有序 EOF，零已接纳帧 | 封口后进入 DRAINING 的空请求分支，核实无输出义务；不启动内容。 |
| DRAINING | 最后目标帧完整发完、无故障且计数吻合 | 产生 ALL_FRAMES_SENT，继续等 M5 与 TX 证明、DAC 静音和 guard。 |
| 任一活动状态 | 取消、故障、执行期限或 close | STOPPING，抢占数据，停新提交，启动独立静音/停机协调；记录实际已发帧前缀和剩余作废量。 |
| DRAINING / STOPPING | §5 的数字静默、设备停止和消响证据齐备 | 发布 OUTPUT_QUIESCENT，结果可为自然完成、已取消或已安全收尾的失败；上层收存终态后才可配置新代。 |
| STOPPING | 停机不能证明或清理期限到达 | OFFLINE，保留相关对象和诊断。显示具体欠缺证明；只可经明确恢复、重新核验后接纳新请求。 |

<a id="m11-if-004"></a>

**M11-IF-004**　对外事件含 `request_id, generation, playback_epoch, event_seq, monotonic_time`、原因与一致计数快照。区分 native 接纳、输出目标、AXIS 有效帧、FIFO 读出、完整发出、计划静音、异常欠载与弃置帧；单独记录 DMA 字节和完成的 period。时间记录标明时钟域和取样点。事件生成按同一身份恰一次，读者可按序重取并去重。

| 事件 | 发生证据 |
|---|---|
| AUDIO_STARTED | BCLK 域开始发送本请求首个内容帧，即其首 slot 的发送起点，供 M9B 的 first_valid_frame_sent 取时；完整发出帧数仍须等最后 slot 的规定边沿才增加。即使样值为零也成立。该数字时间用于计时；模拟首声另行测量。 |
| ALL_FRAMES_SENT | 已封口、有效目标已冻结；BCLK 域确认最后一帧所有 slot 已越过规定接收边沿，完整发出数等于目标，含 FIFO/读适配/移位寄存器在内无待发内容。空请求按零目标单独记录，无首帧；只有确证本次从未发任何数据、入口已封闭且发送侧无旧内容时才允许零目标的逻辑完成。 |
| OUTPUT_QUIESCENT | 旧输入已关、队列与转换无旧内容、M5 已停读且引用屏障完成、FIFO/移位输出静默、profile owner 完成约定的 mute/稳定步骤、消响 guard 到期。包含正常排空或取消封闭的确切原因和证据。 |
| FAULT | 首次硬件/时限/协议故障，带首错、当时计数与缺失证明。故障可先于后续 OUTPUT_QUIESCENT 或 OFFLINE；不得误报正常完成。 |

<a id="m11-tm-002"></a>

**M11-TM-002**　在最后一个 descriptor 完成时，M5 可能已经安全归还该 period 的 CPU 使用权，FIFO 与最后一个移位 slot 仍可能持有内容。正常排空使用双域握手传递 epoch 与 final output frame 目标，TX 从实际完整 frame 的最后 slot 边沿计数并锁存发送快照；AXIS 侧核对有效帧数、末 period 与无待写事务。仅有 FIFO empty、DMA callback、软件 sleep、预测音频时长或读一个 stale IRQ 均不能代替末帧证据。若现有 IP 无此观测，P9-T03 定义可验证的 TX 计数/ACK 后实现并交由独立 BFM、板级采样核对；此前排空门阻塞。

<a id="m11-tm-003"></a>

**M11-TM-003**　取消先关闭新入队、唤醒等待者并请求 profile owner 掩蔽模拟输出；以安全的帧边界停止取新内容，明确丢弃未发前缀之后的剩余数据。M5 停读并同步回调后允许清理残留 FIFO；读写域分别应答，核对序列化器已完成最后活动 frame 或经核验的隔离/reset 后输出已稳定静音。以 `sent,discarded` 分别记账，不将取消提升为自然 ALL_FRAMES_SENT。低延迟 mute 可先于这些步骤完成，模拟 mute 不给 DMA 解 pin 许可，也不代表 M10 的 ORT Run 已退出。

<a id="m11-tm-004"></a>

**M11-TM-004**　消响计时自数字静默边界和 profile owner 静音/稳定确认两者较晚者开始，以单调时钟计满经板测设定的 guard。M9B 允许新 capture 前，还须确认 M10 已对该代发出 MODEL_QUIESCENT 或 M9B 认可的 MODEL_NOT_STARTED、无在途 Run/发布者、旧输出不可再入队，M5 不再读取旧数据，M11 已提供 OUTPUT_QUIESCENT 或严格的 OUTPUT_NOT_STARTED，且 M1 已按共享 profile 安全恢复 ADC。guard 的终点只用于声学残响；缺任一适用的硬件事实保持 STOPPING / OFFLINE。M11 从未获得任何输出/配置/设备动作许可时，M9 控制器可在封闭该请求的发布及配置许可后，在同一身份账本核对零在途、上个输出已静默，给出与 OUTPUT_QUIESCENT 排他的 OUTPUT_NOT_STARTED 证明；已经授予过任一动作则按其实际影响收尾，不能因数据计数为零走此分支。若 owner 已获许可却在触及硬件前失败，待真实 worker 与回调退出，由 M11 提供本请求未改路由/未写控制/未提交 DMA 的账本及先前静默仍有效的事实，发 OUTPUT_QUIESCENT；此路径不造末帧 ACK，也不能由控制器代签。恢复首帧使用新 epoch 与清空的 FIFO/相位，并复测有限窗口 ASR 的正常 final。

### 5.1 首版句间等待

<a id="m11-tm-005"></a>

**M11-TM-005**　首版一个请求可含数个短句，执行“完整生成本句 → 播放本句 → 获得本句发送应答 → 开始生成下一句”。M10 前端先验证整请求，给 M9B 只读的请求身份、预定段数 K 及有序分段计划，适配器在 configure 时把 K 与请求身份一并绑定。第 K−1 段是末段，首版 K≥1 且受有界文本/前端约束。不得从“队列暂空”猜测段末，也不更改 OwnedAudioBlock 的字段。M11 的段级确认通过 query_status/控制事件传递给调度者，不提前报告整请求结束。

| 边界 | 发送侧处理 | 给生成侧的事实 |
|---|---|---|
| 非末段最后一个源样本 | 把该段转换到明确的输出终点。若滤波器有前瞻/延迟，使用 profile 预定的有界句间静音输入，使前一段的剩余有效响应在此终点内输出。保存相位与历史，不能在段边界 reset 或调用 EOF flush。 | 记录段末目标、插入的静音源帧数、对应输出范围；这些静音不计入 M10 接纳的 native 帧数。 |
| BCLK 域实际发送至该段终点 | 段末标记/目标必须先于对应帧发射在 TX 域生效，可与 FIFO 中最后一个 frame 一同传递。确认最后一个规定 slot 已被时钟锁存，进入 BETWEEN_SEGMENTS；持续已有 BCLK/LRCK，后续完整帧送零，不追加虚假的源帧。 | 报告包含 epoch、segment_seq 和完整输出计数的段级 ACK；M9B 此时才允许生成下一句。 |
| BETWEEN_SEGMENTS 收到下一非末段 | 检查身份、序号、预充量，在完整帧边界从计划静音切回内容。任意取消/期限仍可经独立控制通道生效。 | query_status 分列计划等待的帧数和时长；该段尚未准备好时不消耗下一段帧数或记录 underrun。 |
| 最末段入队 | M10 通知末段已移交，M9B 集成适配器随即调用 finish_input 封闭整个请求；末段 enqueue 的接受只需源队列可存放，不得等待播放。M11 在封口受理前不启动末段内容，避免短于一 period 的句子抢在 EOF 前发完；收到 EOF 后按预充策略起播，正常 flush 恰一次并锁定包含滤波尾的总目标。 | 末段应答可与自然 ALL_FRAMES_SENT 使用同一末帧快照；最后一次 finish_input 不能等待整请求 ALL_FRAMES_SENT 才调用。 |

预充单位为有效 frame。对已知有限段，启动所需帧数取 profile 水位与本段实际可发帧数的较小值。对封口后的末段，该上限是处理 EOF 尾部后实际剩余的有效帧数；小于一 period 时以短有效尾提交，DMA 对齐 padding 不计入水位。若剩余有效帧为零，核对已经发出的前缀及无在途内容后直接走排空；正数剩余不等待新段或新 EOF。重复的同一 EOF 不重置水位、期限或 flush 次数；末段尚未入队时抢先的非法 EOF 按 §3 拒绝，保持可接纳末段，不能把缺段确认为已封口。

句间静音长度、分类及滤波尾处理必须能从冻结的系数支持范围、边界与段计划独立计算。扩展源帧数须足以覆盖该 profile 有限滤波器的最大支持范围并跨过延迟前瞻，保证终点以后的独立数字参考输出不再含上段非零残留；用末样本非零脉冲验证。若所选实现无法给出有界尾部或可核对段终点，只允许单段测试；多段功能待该 profile 取证。数字时钟连续并不授权在有效段内插静音掩盖真实欠载。计划静音、模型内自然零值和故障零填在日志中分列。可变句间等待按实际壁钟产生的静音帧计数，单独登记，不计入自然目标内容帧数。

## 6. 内存、背压与故障

<a id="m11-fr-003"></a>

**M11-FR-003**　V1 采用 M5 管理的有界 coherent TX period ring，按已受理 period 显式排 descriptor，设备完成并经 M5 核验后才归还对应 slot。禁止自动覆盖或重播上一次 PCM。考虑 cyclic 前，必须用目标 provider 证明停机/读界限、迟回调、覆盖检测和取数期限；没有此证据的配置不能发布。

| 存储 / 参与者 | 状态与所有权 |
|---|---|
| M10 模型、ORT 中间张量、native 输出 | 普通用户态 heap；只有完整生成且已移交的波形进入 M11。权重和 ORT arena 不进音频 coherent 池。 |
| M11 输入 / 转换 scratch | 已接纳源段只读；播放 worker 持有至末次转换读取，取消后作废；保留 worker 引用至真实退出。scratch 固定上界、与 capture 分离。 |
| M5 TX period | FREE → CPU 可写 lease → 已发布/设备可读 → 读完成已核对 → FREE。CPU 提交前写齐、经 M5 建立发布顺序；设备持有期间 CPU 不改写。描述符及回调引用按实际退役屏障另计。 |
| PL FIFO / 串行器 | 已接纳完整帧、跨域读取、移位活动、最后完整帧发送分开记账。已离 FIFO 的帧仍可能活动。CDC 状态与当前 epoch 绑定。 |

<a id="m11-if-005"></a>

**M11-IF-005**　M5 将 playback TX、capture RX、accelerator staging 的用途和 lease 分开，核验设备、epoch、slot generation、序号、容量、访问方向与 refs。MM2S 仅可读本次提交的合法 TX span；不得复用 ASR 在途池或传递 ORT / malloc 地址。V1 映射、cache 属性、地址掩码、对齐、发布屏障与设备停机均由 M5 执行。callback 在短锁下只登记和唤醒，旧代迟到只能退役旧引用，不能归还同号新 slot。[M5 DMA 所有权](05_SHARED_MEMORY_DMA.md) · [Linux DMA API](https://docs.kernel.org/core-api/dma-api-howto.html)

<a id="m11-err-001"></a>

**M11-ERR-001**　输入错、DMA 提交失败、无 IRQ、停 BCLK/LRCK、CDC 无 ACK、计数错、Codec 配置失败、FIFO 欠载均有独立故障原因。记录最早事实与附加故障。独立 supervisor 在单调 deadline 到达时即封闭提交，清理期限不因新回调或重复 cancel 延长。线程/回调可能阻塞时仍可查询 STOPPING/OFFLINE；等待者退出、进程 close 或软件超时不构成 DMA 停止证明。

<a id="m11-err-002"></a>

**M11-ERR-002**　停止顺序为禁止新 issue、M5 终止受影响通道、在可睡眠上下文确认 provider 停读并同步退出可能访问旧对象的回调/执行器、按冻结的 reset 影响范围隔离/复位并核对、最后退役 lease。若 reset 影响采集或加速器，需其 owner 协调停机与新 epoch 再恢复。不能证明安全时保留 channel、buffer 和 context，隔离为 OFFLINE；迟回调不撤销离线历史。目标内核/provider 必须实证这些条件。[Linux DMAEngine 客户端 API](https://docs.kernel.org/driver-api/dmaengine/client.html)

<a id="m11-err-003"></a>

**M11-ERR-003**　空闲、已知段间静音、尾后静音与未计划的断供分别计数。计划静音须在允许的边界由明确内容或控制标记确定，不能事后将欠载重分类。完整短句在约定负载与预充条件下播放要求 unexpected underrun 为零；内容帧到期而 FIFO 为空时，输出安全全帧零、首错和缺口位置可见，当前请求失败并收尾，不重放最后值。连续 BCLK 运行时，空闲静音不增加有效内容计数。后续慢生产若需句间等待，只可在已声明段间策略内发计划静音。

### 6.1 三个验收截面

| 截面 | 独立观测 | 可授权动作 |
|---|---|---|
| 单个 TX period 的读权结束 | M5 核对描述符身份和设备已完成该段读取。回调/执行器仍可持有对描述符或对象的引用。 | 仅按 M5 的 lease 合同归还这个 payload；释放映射和设备对象另等相关引用屏障。 |
| 健康末帧 | 测试端以 I²S 接收边沿独立解码，比较输出目标和全部有效帧。DMA 完成可早于这一截面。 | 发 ALL_FRAMES_SENT，允许进入末尾静音阶段。 |
| 请求静默与恢复 | 数字发送无活动内容、硬件停止/隔离 ACK、M5 停读、输出链路 mute 和消响计时均有匹配身份。 | 发 OUTPUT_QUIESCENT；M9B 再核对独立 MODEL_QUIESCENT 和采集 profile，才允许打开新采集窗口。 |

计数对同一 epoch 保存单调快照。正常自然结束时，输出目标等于送入 FIFO 的有效帧、也等于完整发送的带目标帧，三者均含已登记的滤波尾和固定段边界扩展。DMA 尾部 padding、无内容的时钟填零、欠载替代零另计。健康结束要求异常补零和作废帧均为零。取消时可精确归账已转换但未发的帧，未生成或未转换的样本以其原生单位单列；不得用推测的最终输出长度补齐计数。

## 7. 参数、预算与测量

| 状态 | 项目 / 单位 | 来源、冻结与影响 |
|---|---|---|
| Fixed 合同 | 音频 MM2S 归 M5、模式互斥、来源为选定模型 native mono f32、完整短句后播 | P9 全线适用；Fixed 描述设计约束，测试结果仍 NOT_RUN。 |
| Proposed | DAC 48 kframe/s；可用 2 声道 × 32 bit DDR 容器估算 | TBD-TTS-03；优先保持已验时钟，实际 LRCK / slot / 设备格式待 P9-T03 冻结。 |
| 待取证 | 引脚、主从、MCLK/BCLK/LRCK 比率/边沿、slot 与有效位、增益/mute/输出端口、IRQ 及 reset 域 | TBD-TTS-03 / 04；P9-T03 联合原理图、XDC、BD、DT、Codec 表和实测。 |
| 待取证 | provider 版本与能力、TX 对齐、descriptor 上限、ring / FIFO 深度、IRQ / stop / UAPI | TBD-TTS-04；P9-T03 固定版本与 ABI，P9-T04 核验回收和 reset。 |
| 待测 | 预充水位、最坏提交停顿、首声/停止期限、消响 guard、长稳时长和负载 | TBD-TTS-05；须在验收运行前冻结 workload、预算、门槛及仪器条件。 |

F 硬约束为有界队列、无旧帧重播、健康播放计数守恒、证据齐备后才可恢复采集。在无界背压或 BCLK 停止时，正常排空无有限完成保证；独立看门与可观察离线状态仍生效。

D 推导示例为 `bytes/s = Fs × slots × container_bytes`。候选 48 kHz、双声道、每容器 4 B 时为 384,000 B/s；8 × 20 ms 得 960 帧/period，8 个 period 的 payload 共 61,440 B（60 KiB）。另计对齐、描述符、CPU 源块/转换缓存及 FIFO 中 frame 宽度。该容量示例未冻结，不能替代实测。

M 实测分别从入队接受到首帧、首帧到末帧、取消锁存到可测静音、最后输出到允许 MIC 启动计时。记录 IRQ/调度停顿、FIFO 高低水位、queue 峰值、CPU、RSS 与 coherent/CMA 分账（同一映射去重），实现后核对时序/CDC/资源报告。P9-T04 / 07 / 08 保存样本数、原始时标、仪器方法、分位定义及最坏值。领航者固定 WAV 的调用耗时、声学回录和实发帧数已留存。[P9-T04 实板报告](../../reports/P9-T04/20261128-navigator-playback/summary.md)

## 8. 验证合同

六项测试均为待实施的执行合同。验证者从规格、外部 fixture 与独立时间基线预先生成 golden，记录生成器/输入/profile/工具版本和 hash；禁止读取 DUT 输出、内部计数或同一打包函数反推 expected。所有板测记录 bitstream、DT、driver/provider、程序、板 rev、I/O 端点及原始观测；证据沿用 `reports/<task_id>/<run_id>/`。Host、RTL、provider mock 和目标板分层报告。

| 测试 / 状态 | 单元与覆盖 | 输入与独立判据 | 通过条件与证据 |
|---|---|---|---|
| T-PLAY-01 · NOT_RUN | S01/02/03；IF-001/002、NUM-001～004 | 两种候选 native rate 的合成 fixture 分开测试；静音、脉冲、短于滤波器、正负极限、半 LSB、NaN/Inf、错速率、空 EOF、随机切分和最后不满一 period。独立高精度重采样/量化参考与事先确定的相位、边界和容差。 | 跟踪每块输出索引；总帧数、尾部、flush 次数、PCM byte order、声道与拒绝后所有权符合 golden。量化用确定向量逐字节比对；滤波按预登记容差。保存输入、独立脚本、输出/差异。 |
| T-PLAY-02 · NOT_RUN | S05；IF-003/004、NUM-004、TM-002 | 外部 BFM 在随机时钟相位和 AXIS stall 下送唯一编号双 slot、非整 period 尾、非零 sentinel padding；独立串行解码器按线边沿重建帧。包括 reset 后首帧、FIFO 最后一帧进移位寄存器期间。 | 逐 bit / slot / frame 顺序一致，stall payload 稳定、无漏帧/重复/padding；末帧 ACK 恰一次且不早于最后规定边沿。保存波形、CDC 检查和逐帧对比。 |
| T-PLAY-03 · NOT_RUN | S04/06；FR-002/003、IF-005、ERR-001/002 | 独立 mock 安排慢读、重排/迟到 callback、无 IRQ、stop 卡住、共享 reset 与关闭；再用目标 M5/provider 和不可变序号 pattern、边界守护与板级状态验证。 | 停读/屏障前无复用释放、无跨用途 lease、不可证时离线且引用保留，受影响域可追溯。保存真实通道绑定、每 slot 历史、注入点、停止证据、引用账本和首个恢复事务。 |
| T-PLAY-04 · 固定 WAV 资格通过，外部仪器项待测 | S01/02/04/05/06；FR-001/002、IF-003/004、NUM-001/004 | P9-T04 使用预先生成并哈希的固定 WAV，包括静音段、已知频率/时长/幅度、声道可判别的板级诊断 pattern。I²S 外测与模拟输出端录制使用独立仪器/时基。 | 数字逐帧符合参考，模拟波形的路由、频率、增益、削顶、静音及持续时间满足预登记窗口；保存原始波形、Codec/时钟读回、仪器位置/增益、点播证据；仅可听主观判断不签核。 |
| T-PLAY-05 · NOT_RUN | S03～06；IF-001～005、TM-001～005、ERR-001/002 | 枚举 EOF/cancel/close 与首帧、末帧、迟 IRQ、停止回调各顺序；堵满输入、停 BCLK、末帧已出 FIFO 尚在 shift、reset 与旧代 ACK 重叠。双短句在前句尾放置非零脉冲，使用独立已知段边界，冻结上采样滤波尾，核对段级 ACK 不提前且后句生成晚于 ACK。另设 K=2，第二段连同滤波尾不足一 period 且短于 profile 水位：分别在末段入队前投递非法 EOF、入队后但 worker 未运行时立即投递合法 EOF，再重复 EOF。P9-T07 实板 TTS→ASR→TTS，记录真实有限窗口和残响。 | 独立外部事件序核对单一结果、取消唤醒、缺任何 proof 均禁止 capture。极短末段须在合法 EOF 后按已知剩余帧起播，拒绝抢先 EOF 不丢段，恰一次 flush/末帧完成，无等待凑满 period、额外 DATA 或 padding 入声；保存该状态序和实发计数。旧回调不触发新代；实测首个恢复采集及反复切换无旧音串入。保存边界轨迹、对齐数字/模拟记录、ASR final、零在途或隔离账本。 |
| T-PLAY-06 · NOT_RUN | S03～06；FR-003、TM-001、ERR-001～003 | 已知完整短句连续点播，在冻结的 CPU/DDR 压力与时长下运行，再独立注入停顿造成真实 underrun；测试有标记的计划静音及超预算停顿。 | 健康阶段零 unexpected underrun、无重播、峰值不越界；注入时外测对应位置整帧静音且可见 FAULT、无伪正常完成，计划静音单独计数。保存原始负载、循环数、波形抽检、计数、高水位与末次安全回收。 |

表内条款简记均以 M11 为前缀。P9-T04 固定 WAV 验证可独立于 TTS 模型，P9-T07 才证明真实生成与双向模式切换；P9-T08 的优化需重跑受影响测试。板级格式、provider 或 guard 尚未冻结时，仿真/主机通过仅适用于该合成配置。

### 8.1 复现和分层签核

| 即将审查的结论 | 验证者需能复查的原始材料 |
|---|---|
| 数值实现吻合 | 两种 native rate 的输入文件与段划分、预登记参考滤波器、舍入测试向量、各阶段帧数与 PCM 输出。生产只选择其中一种 profile。 |
| FIFO 与末帧时刻吻合 | 时钟周期/相位、输入事务、双域复位、可追溯的 I²S 逐帧独立解码和末帧快照，包含最后 slot 尚未发送完的反例。 |
| 真实停机与回收 | 固定 provider 代码/版本、BD/XSA/DT 哈希、绑定与 reset 范围、descriptor/lease/回调时间线，以及失去 IRQ/停 BCLK 后控制线程仍前进的证据。 |
| 恢复采集时 DAC 已静默 | 末帧或取消静默边界、I²C 静音相关读回与实测模拟输出、按同一参考时基对齐的 M1 采集启动、首个恢复窗口和 ASR 正常 final。 |
| 首版句间行为 | 两句分界点、可见段级 ACK、后一次 Generate 的进入点、计划静音帧区间；段内应有内容而未供给时的独立故障轨迹。 |

## 9. 待决边界

| 登记项 | owner / 前置 | 签核所需证据与阻塞范围 |
|---|---|---|
| TBD-TTS-03 | M1/M11，P9-T03 | 核对板 rev 原理图、XDC 引脚、ES8388 原厂资料、DAC 输出路由、上电/静音/恢复序列与 LRCK/I²S 实测。缺证据只签合成 profile 的数值与 RTL 行为。 |
| TBD-TTS-04 | M5/M11，P9-T03/T04 | 审计既有 DMA 双向能力或独立 TX 方案、HP 路由、DMA provider/DT、复位扇出、UAPI 和总线边界。无终止与末帧两类独立证据不可签安全恢复。 |
| TBD-TTS-05 | M9B/M11，P9-T04/T07/T08 | 在目标模拟输出、MIC 与规定负载记录残响及停止/首声分布，预定可接受门槛后复验。缺 guard 或长稳基线不可签自动恢复/性能目标。 |

模型内存与输出上限由 M10 及增量计划裁定。以上三项的权威登记在 [ADR](../decisions/ARCHITECTURE_DECISIONS.md)；P9-T03 前可开展独立 fixture 和非部署用 host/RTL 开发，生产播放与真实模式切换须分别通过对应板级门槛。
