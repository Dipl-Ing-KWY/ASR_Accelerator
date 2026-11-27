# P9 中文 TTS 规范技术复审

复审角色为 `asr_technical_review`。只读审查 `f85812f81337460b5f8e29cd6d286bb9e441e294` 基线上的文档草案。以下为按文本推演可重现的合同问题。未运行软件、ARM32、UART、RTL 或板级测试，状态均为 NOT_RUN。本次没有修改仓库文件。

## 实质问题

| 优先级 | 位置与最小复现 | 裁定与可独立检查的修订判据 |
|---|---|---|
| 高 | M09V-FR-002/TM-001/TM-002，M10 §3、M00-TM-301。以 SINGLE 启动，正常结束一轮 ASR，再完成一条唯一的播报。第一处切换需要把已静止但可能仍驻留的 M4 recognizer 销毁后才能加载 TTS。第二处切换中，M10 的 MODEL_QUIESCENT 允许保留静止引擎，M09B 仅有双证明后立即进入 READY 的迁移，BOOT 的生命周期许可已归还，TTS 请求只定义了 TTS 初始化子许可。两处换驻留动作均没有明确的 owner／授权／完成门。 | 明确 SINGLE 的 BOOT 只驻留一个模型，随后在状态机列出旧 owner 静止、实际卸载与回收边界、控制者授予新 owner 生命周期许可、目标加载结果和开麦条件。双静止由模型和输出 owner 各自提供，单驻留恢复还需要加载决策及相应加载成功。末条播报后如约定 ASR 在 READY 前重载，则恢复期间禁止 start，下一条播报已排队时可继续持有 TTS。补一个可重复 trace，覆盖第一次切入、主动取消后的切回、重载失败、载入区间互斥，以及 pending 时模型驻留数始终不超一。 |
| 高 | M11-TM-001/TM-005、M11-IF-001。用 K=2 且第二段短于一 period 的请求。首段 ACK 后进入 BETWEEN_SEGMENTS。已允许第二段 enqueue，但末段见 EOF 才可开始，而主状态表的 EOF 只接收自 PREPARING/PLAYING，没有列出 BETWEEN_SEGMENTS 接收 EOF 的边。若通用预充水位高于末段加上滤波尾，充分填充也不可达。 | 把 BETWEEN_SEGMENTS 放入正式状态机，或明确它是能接收末段 EOF 的 PLAYING 子态。EOF 受理与实际起播分开，仍检查路由、完整帧、双域 readiness 和预充。末段提前封口时，以已知有限内容量限制满水位要求。独立 trace 核对 K=1 及 K=2 的末段短于一 period，末段进入 DRAINING、实际发出一次，随后自然完成。 |
| 高 | P9-T01 的 guard/观测方案与 M10-IF-008。令段 0 合格、段 1 的实际前端输出 257 IDs 且无可用拆分。如果补丁只在每次 Generate 内核算前端 token、在该次 ONNX 前 guard，则段 0 完成 ONNX 并播出后才有机会拒绝段 1。M10 完整计划的 oracle 要求前端拒绝的负例没有任何请求生成／设备副作用。 | T01 明确提供只运行固定上游前端的预检入口，逐段检查完整计划后才能首次 Generate 或允许播放配置。实际 Generate 必须消费经预检的输入，或可证明结果在两条路径一致。分别覆盖合法第一段加非法第二段、单驻留请求内预检和初始化的顺序、预检工作尚未获许可与已经获许可的取消。可在 profile 中定义安全的规范化扩展或段计划总界限，保证“整请求”前端工作也有已知边界。 |
| 高 | P9-T02 §4、P9-T05 §4、M10 §7 的 T-TTS-04/06。按计划先领取 T02，真实 T05 依赖 T02/T04。若完整执行 T02 指定的 04/06，04 要检查板端 ASR/TTS 模式切换及 M9 模式借用，06 要从完整计划跟踪有界 M9/M10/M11 交接、取消和真实 ACK，消费了后继 T05 的集成接口。 | 给早期 ARM32 选型明确可执行层级，用候选引擎和简单互斥 harness 顺序测实际加载、执行和销毁，记录 RSS/耗时。多个真实 owner、播放 ACK 和完整控制队列的正式用例留给 T05 host 和 T07 板级分项。明确只有哪部分证据进入 T02 完成判据，未完成的集成用例保留对应状态。 |
| 中 | M10-IF-002 与 T-TTS-02。Oracle 写“边界前一值接受”，而合法 UTF-8 每个 scalar 最多 4 字节，200 scalar 最多 800 字节。由此可判定，1023、1024 或 1025 字节的合法 UTF-8 都无法同时满足 200 scalar，因此 1024 字节不能出现接受分支。 | 分开验证字节预筛与完整请求联合谓词。保留 1024 字节早期防护也可，但完整请求的真实正边界用 200 scalar，以 201 scalar 测拒绝，并单列超字节输入或单层字节预筛。串口编码整帧上限继续独立验证。 |

## 部署及所有权语义

- M09V-IF-003/004 应明确区分可参加受控实板资格测试的冻结 profile 与对外发布的部署资格。T02/T04 和 P8-S04 的前置证据到位后，T06/T07 需要一条可运行实际 v2 hello/speak 的资格测试路径，随后才能获得实际端到端证据。物理字段未知时仍限定合成配置，部署能力也保持关闭。
- M00-TM-302 的“缺任一所需证明则不释放旧内存”应限定到其访问安全性仍未知的对象。M5 已核验停止读取的独立 TX period 和 M11 已读完的源 PCM 可按各自合同退役，整体双证明决定能否切换。否则在模型取消仍等待 Run 返回时，可能误阻止本已安全的 M11 缓冲退役，或形成请求级静止证明与资源退役互相等待。公共合同已正确保留 M5、M1 和 M4 的单一所有者及联合镜像边界。

T01 来源准备、T03 板级接口核验、合成 profile 和独立参考输入可以据各自依赖继续。受控集成签核需要先消除上述规格冲突。P9 功能、部署及性能证据仍依各自 Gate 取得。

## 受审快照

| 文件 | SHA-256 |
|---|---|
| `AGENTS.md` | `a5249bfbce8262e22f1e382a0d34a54641c499f28a1b27dd9d2a532486a04a3f` |
| `docs/TTS_DEVELOPMENT_PLAN.md` | `aa2c00d03c3960ff6a60093228314b24b5e4bffe4b26ac5cf44f60432aeba992` |
| `docs/spec/09B_SPEECH_MODE_CONTROL.md` | `b1e2c2ebbc13e97fbea5f0981cb6f0edc69aef4adbb88ed2ad4d2bee390a40df` |
| `docs/spec/10_TTS_RUNTIME.md` | `8f1b32072727327c055baa445f260f3acc9bbfe633afafd59b10b24d37f2ef68` |
| `docs/spec/11_AUDIO_PLAYBACK.md` | `7dede14718d62649828d6baeabef1c9fc5a75ada7bfaa7583c7fa236f5d3cbed` |
| `docs/spec/00_INTERFACE_CONTRACT.md` | `76e8ed198475aa80423462b03c0f980bb4850d0827d7d5a49e7334a8c496cc99` |

## 修订稿复核

按初审的触发序列复查。以下状态仅指文档合同。运行和板级验证仍为 NOT_RUN。

| 初审项 | 复核结论与依据 |
|---|---|
| 单驻留卸载／重载 | 健康路径已补齐。M09V-TM-001/002 的 TO_TTS/TO_ASR 和 M00-TM-302 点明 transition_generation、销毁/回收/加载的顺序、失败封闭、pending 跳过 ASR 重载和 READY 的实际加载门。初次复核仍见取消迁移缺口：在 TO_TTS 中 M4 已获析构许可且 M10 尚未获许可时，表内没有取消分支。取消必须阻止新的 TTS grant，并在当前析构静止后按 ASR 实际驻留状态恢复，或按失败状态隔离；不把播报终态当作恢复完成。SINGLE 的 BOOT 也应直接写明仅准备 ASR。 |
| 两段和超短末段 | 初审的死锁路径已闭合。M11-TM-001/005 允许 PREPARING 或 BETWEEN_SEGMENTS 线性化接收末段后进入 FINAL_QUEUED，再接受合法 EOF 并进入 DRAINING。剩余有效帧而非 padding 决定有限预充。T-PLAY-05 增加 K=2、极短末段、提前/紧随/重复 EOF 的独立事件轨迹。K=1 的实际起播仍需适用双域与 DAC 路由条件，避免因走 DRAINING 分支而跳过共同起播门。 |
| 完整前端预检 | P9-T01 和 M10-IF-008 已关闭逐段 guard 导致后段非法发现过晚的问题。当前文字要求无 ONNX 的固定前端先验证全计划，Generate 复用已核验 token 或重算验一致。请求准备若含真正执行 ONNX 的预热，依 M10-IF-008 的零请求 ONNX 语义，仍须在预检后开始；BOOT 独立的预热不属于该请求。 |
| T02 与 T05/T07 依赖 | 已闭合。开发计划和 M10 §7/§8 将 T02 的 ARM32 引擎/ABI、资源及局部源 PCM 容量和 T05/T07 的模式/真实 ACK/整机集成拆为明确子项。局部完成只能提交对应证据。 |
| UTF-8 边界 oracle | 已闭合。M10-IF-002 采用联合谓词，明确 200 scalar 最多 800 bytes，1024-byte 仅为早拒绝上限，wire 编码长度独立验证。 |
| 资格测试／部署 | 已闭合。M09V-IF-003 明确局部证据合格后可用 `validation_mode=true, deployable=false` 在真实 UART 资格测试，部署能力须等待相应 Gate。 |
| 对象级独立退役 | 已闭合。M00-TM-302 确认独立读权与引用安全后可退役单个 period/源 PCM，双静止仍是新采集门。 |

### 初次复核快照

| 文件 | SHA-256 |
|---|---|
| `AGENTS.md` | `a5249bfbce8262e22f1e382a0d34a54641c499f28a1b27dd9d2a532486a04a3f` |
| `docs/TTS_DEVELOPMENT_PLAN.md` | `1fda37737ddc4dfd90052389560ea27721421794e3c2687578d519f82e87116d` |
| `docs/spec/09B_SPEECH_MODE_CONTROL.md` | `d82b6229c71e6d3d6cbd72d7715afde85a60bf3ec33bcd7ba814ecbd2ae48ca0` |
| `docs/spec/10_TTS_RUNTIME.md` | `b73833620555a839045d1746d635733cbb3fef2bda428855348bd52067cdbffe` |
| `docs/spec/11_AUDIO_PLAYBACK.md` | `bbf3ff05191c81c094b53833e4c49d7175a2cb9752c84534f407252ae41e05fe` |
| `docs/spec/00_INTERFACE_CONTRACT.md` | `d04ae1f7e0d4373749a3ae86b69f4585609304adc2372acc1bea72de37c82c49` |

## 最终裁定

原评审项已在文档合同层闭合，可以按 P9 的分阶段门槛开展实施与独立验证。生产 profile 的模型、前端能力、物理接口、停止与性能参数仍由对应任务取证。

- **单驻留与启动。** M09V-TM-001/002 指定 SINGLE 启动只准备 ASR。TO_TTS 取消与目标 permit 同域裁决：析构未动则保留 ASR，析构已动则等待安全退出并按 TO_ASR 恢复，TTS 从未加载时跳过其析构；已有 TTS grant 必须取得真实静止。请求终态、转换借用退出和 ASR 可用三条边界有明确关系，只有后者满足才公布 READY。T-SWITCH-01 包含析构前／中取消复现点。
- **完整前端与预热。** M10-IF-008 指定请求触发的 ONNX warmup 同样排在完整 frontend-only 预检之后。BOOT 固定探针独立计量，非法后段用例按请求受理点的计数差验证零 Run，且没有 PCM 或播放硬件副作用。
- **末段起播。** M11-TM-001 的 FINAL_QUEUED→DRAINING 允许先封口。实际起播依然核对双域 ready、首帧、DAC 路由和有限尾预充，覆盖 K=1 的直接封口与 K≥2 的句间切换。T-PLAY-05 保留短末段和 EOF 竞态的验证合同。
- **分层验收与公共合同。** T02 的局部证据与 T05/T07 的控制集成有明确范围。UTF-8 用联合边界判定。真实 UART 资格测试显式标记且独立于部署门。单个 TX period 与已消费源 PCM 可以按独立证据退役，整体恢复服从双静止门。

本裁定来自条款与最小事件序列的静态复核。软件、ARM32、UART、RTL 和板级测试均为 NOT_RUN。

### 最终复核快照

| 文件 | SHA-256 |
|---|---|
| `AGENTS.md` | `a5249bfbce8262e22f1e382a0d34a54641c499f28a1b27dd9d2a532486a04a3f` |
| `docs/TTS_DEVELOPMENT_PLAN.md` | `1fda37737ddc4dfd90052389560ea27721421794e3c2687578d519f82e87116d` |
| `docs/spec/09B_SPEECH_MODE_CONTROL.md` | `ad63885cef568f575b9263c0860c1323dfb25b2ce91e48c36b3c74509e37f116` |
| `docs/spec/10_TTS_RUNTIME.md` | `e735e6ddbcc732e9636c28a089476d199befa3fc4527975c0ca2d0227b9a0257` |
| `docs/spec/11_AUDIO_PLAYBACK.md` | `5176bbcba58de6bc6f54539a2d5b8a5ac7307fae9330b61b654eed87fdfa4efa` |
| `docs/spec/00_INTERFACE_CONTRACT.md` | `d04ae1f7e0d4373749a3ae86b69f4585609304adc2372acc1bea72de37c82c49` |
