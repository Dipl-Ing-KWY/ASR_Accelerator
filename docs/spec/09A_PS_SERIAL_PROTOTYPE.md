# M9 — 串口上位机原型 Specification

> **版本：** v0.2 · 2026-11-27（Europe/Berlin）
> **状态：** 按验证项分阶段验收。P8-S04 的 CPU_ONLY 预热与两轮实麦见 [Issue #15 验收记录](../../reports/P8-S04/20261127-issue15-warm/summary.md)。
> **当前优先级：** 先执行本规格的 P8-S01～S04；[原网口方案](09_PS_APPLICATION_SERVICE.md)及 P8-001～008 保留为后续扩展，不是串口原型的前置条件。  
> **取证基线：** `053e43091b0da58365571ff958af835135424715`；后续任务先比较实际代码和板级证据。

## 1. 目标与明确省略的功能

先完成一块 ASR 板与一台 PC 的近距离原型：有限录音 → 实时转录显示 → 最终文本 → PC 总结。随后加入上位机开始、查询和“本轮结束后停止”控制。PS 继续运行 Linux C/C++ 应用；使用已有 UART 驱动，无需为文本通信新写 PL UART、TCP/IP 或 DMA。

<a id="m09s-fr-001"></a>
**M09S-FR-001 — 范围与所有权。** 一台主机、一个串口连接、一个有限 ASR 会话；固定已验证模型和运行 profile。原型不要求 HTTP/WebSocket、板端 SQLite、持久事件日志、应用 ACK/重传、断电恢复、多客户端、鉴权体系、远程 shell、模型下载或串口传音频。M4 独占推理 stream，M5 独占 ASR DMA；包装应用只使用现有音频入口和结果接口。

[现有 M4 流式入口](implementation/M4_STDIN_STREAMING.md)已经输出 `partial/final/interrupted` UTF-8 JSONL，其 `--stdin` **接收二进制音频**。新增串口控制进入包装应用，不得写入这个音频 stdin。音频、控制、结果三个通道必须分开。若直接接 `TryPopResult`，仅保留一个消费者，再分发给串口；不得让旧 JSONL 输出和新应用竞争取走结果。阶段 A 兼容现有实麦包装入口附加的 `observed_ns` 等诊断元数据，不把该字段误判为协议错误。

## 2. 连接和两步落地

已验证 [COM3 ↔ ttyPS0、115200 baud、root 自动登录](../../reports/P1-003/20261124-navigator-serial-autologin/summary.md)。COM 编号属于该次主机记录，PC 程序必须允许选择当前端口；不能假定有可用的 ttyPS1、第二路引脚或 USB Device 虚拟串口。

| 阶段 | 板端和串口使用 | 上位机功能 | 可声称的结果 |
|---|---|---|---|
| A：`console_demo` | 人工通过控制台启动现有有限录音/转录程序；复用现有 stdout JSONL；诊断重定向到独立文件 | 被动接收、展示、保存；人工选择完整 final 后总结 | 受控的一次文本链路演示；控制台混流与断线结果不提供可靠交付保证 |
| B：`serial_control_v1` | 小型常驻包装应用独占干净 UART；按 §3～5 收命令/发事件 | 连接、开始、状态、结束本轮、自动接收完整 final 并提交总结 | 单板有限会话交互；无持久补传承诺 |

**阶段 A 可以先交付，不等待阶段 B 的串口移交。** 一个 PC 进程独占端口，可在同一程序中提供人工终端和接收视图；若使用外部终端，先关闭再打开接收程序，并在录音前完成交接。启动消息/最终文本已经错过时重做该轮，不假定串口会回放。此模式只被动读取业务 JSON，禁止自动给 root shell 发送控制 JSON、模型文本、重连启动命令或 Ctrl-C。partial 为展示快照；可解析的 final 只证明取得 ASR 文本，不证明 DMA 已回收。混入内核日志的文本由操作者核对，不能作为可靠自动总结输入。

<a id="m09s-if-001"></a>
**M09S-IF-001 — 阶段 B 的端口独占。** 优先复用已连通 UART，但应用模式必须将该口的 login/getty、shell 读者和内核/其他日志输出隔离。启动脚本负责检查实际 init/console 配置、保存恢复步骤，并确认重启后不会把业务输入送给自动登录 shell；不要只停止 getty 而遗漏 kernel console。另一独立 UART 仅在原理图、引脚、驱动和接线已经确认时使用。UART 已由 Linux 暴露且可独占时只开发应用；新增/改映射 UART 才由平台 owner 判断是否需要设备树或硬件修改。

阶段 B 未完成独占检查时只能运行阶段 A，不能用“过滤非 JSON 行”冒充可靠隔离：日志可插到合法 JSON 的字符串内部。此次规格任务不改启动镜像、控制台或开发板状态。PC 应在确认包装程序实例后启用控制；意外启动信息、实例改变或失去同步后停止发送，等待人工检查和重新连接。USB 串口打开可能切换 RTS/DTR，目标桥接芯片是否连到复位线必须实测；禁止默认以打开端口或切换 DTR 复位板卡。

## 3. 阶段 B 的最小消息格式

<a id="m09s-if-002"></a>
**M09S-IF-002 — 字节流与分帧。** 起始配置为 115200、8 数据位、无校验、1 停止位；未接流控线时禁用 RTS/CTS 和 XON/XOFF。PS 用 `termios` 配 raw、关闭 echo/行编辑/换行翻译，并保存/恢复属性。协议为 UTF-8 JSON 对象 + LF，每帧单行，不 pretty-print；字符串内换行必须 JSON 转义。发送 LF，接收可兼容行尾 CRLF。仅接受完整且 schema 合法的帧。

接收按字节累积，找到 LF 后才解码 UTF-8；一次 read 可含半帧或多帧，超时保留半帧，不能把 `readline()` 超时返回的半行直接当消息。每帧上限 **16 KiB（含分隔符，按编码后字节计算）**；超长时丢弃至下一个 LF，记录错误再恢复。UTF-8/JSON/版本错误不得执行命令，按完整帧边界恢复。原型不提供端到端误码检测保证；持续干扰/噪声环境需要另行冻结 CRC 等完整性协议，不能直接宣称可部署。

所有帧带 `v:1`；板端帧带本进程随机 `instance`。重启必须换 instance，PC 清除活动控制上下文。`session` 只要求在一个 instance 内唯一；跨运行使用 `(instance, session)`。ID 使用短字符串，所有数值受固定上限约束；不引入持久全局事件序号。

```jsonl
{"v":1,"type":"hello","instance":"run-a1","state":"READY","session":null,"profiles":["example_finite"],"stop_policy":"finish_finite_window"}
{"v":1,"instance":"run-a1","id":"cmd-1","op":"start","profile":"example_finite"}
{"v":1,"type":"reply","instance":"run-a1","id":"cmd-1","ok":true,"session":"s1","state":"STARTING","selected_window_samples":160000,"sample_rate_hz":16000,"stop_policy":"finish_finite_window"}
{"v":1,"type":"partial","instance":"run-a1","session":"s1","text":"我们今天讨论"}
{"v":1,"type":"final","instance":"run-a1","session":"s1","text":"我们今天讨论串口原型。"}
{"v":1,"type":"state","instance":"run-a1","session":"s1","state":"READY","outcome":"COMPLETED"}
```

以上为逐行独立 JSON 消息示例；profile 名称和 10 秒/16 kHz 数值是说明用合成配置，部署时必须替换为已验证入口及有限采集参数，不声称存在同名可执行配置或实麦时长。`selected_window_samples` 与 `sample_rate_hz` 必须对应同一音频域并用于计算窗口时长；不同采集/推理采样率不得混算。阶段 A 仍使用原 M4 JSONL，不伪称兼容本消息格式；PC 明确选择模式。

## 4. 命令、状态与正常停止

<a id="m09s-if-003"></a>
**M09S-IF-003 — 三个命令。** `start(profile)`、`status`、`stop(session)`。每个请求带当前 instance、客户端新生成的 `id` 和 `op`，响应带同 id、`ok` 及状态；错误带 `error` 枚举。未知字段/操作、过长 ID、非法 profile、旧 instance、错误 session 均拒绝；不接受命令行、任意路径、模型文本或执行 shell。`id` 用于响应关联，不代表已实现持久幂等。客户端一次至多一个在途控制命令，超时/断开后**不自动重发 start/stop**，重新确认 instance 并查询 status；仍不能判定则显示 UNKNOWN，交由操作者处理。

| 消息 | 必需行为 |
|---|---|
| `hello` | 每 2 秒发布一次，所有运行状态均可发送；带当前 instance/state/session、允许的有限 profile、stop_policy。避免切换终端或重连后错过单次就绪消息 |
| `start` | 仅 READY 且上轮资源安全回收时接受；拒绝并发会话 `BUSY`；响应记录 session、实际有限采集参数、STOP 策略；启动失败发 error/state |
| `status` | 返回真实 state/session/stop_pending、已处理样本数、输入窗口和最后一次会话 outcome（仅内存保留一项）；不能用状态查询补回丢失文本 |
| `stop` | 仅针对当前 session；在 RUNNING 置 stop_pending，重复停止无额外硬件动作；DRAINING 时返回当前进度；已终结/错误 session 返回明确错误 |
| `reply/error` | `INVALID_REQUEST`、`UNSUPPORTED_VERSION`、`INSTANCE_MISMATCH`、`BUSY`、`SESSION_MISMATCH`、`UNSUPPORTED_PROFILE`、`SOURCE_ERROR`、`OUTPUT_TOO_LARGE`、`IO_ERROR`；收到拒绝不算操作完成 |

`id`、`instance`、`session`、profile 名限 64 个 ASCII 字母/数字/`_`/`-`，请求整帧不超过 1 KiB；文本不属于控制请求。同一端口只服务一个可信本地操作者，不增加网络角色/令牌机制。`hello` 表示应用实例存在，只有 `state=READY` 才能开始新录音。

<a id="m09s-tm-001"></a>
**M09S-TM-001 — 生命周期。** `READY → STARTING → RUNNING → DRAINING → READY`；任何不能证明安全回收的失败进入 `FAULT`，禁止下一轮 start。健康自然 EOF 才发布现有 M4 的 final；pending stop 不丢掉后续音频、不 kill worker、不自行 terminate DMA。仅在 final 已产生且相关 owner 确认资源安全后发布 `outcome=COMPLETED`。有 final 但随后清理失败时可以展示文本，同时报告 FAULT，不能回报完整会话成功。

现有 [Issue #2](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/2) 仍未验证在途即时停采。真实 MIC 首版只选择有有限窗口证据的 profile，stop_policy=`finish_finite_window`：stop 被接受后继续当前已选定窗口并自然结束，界面显示“本轮结束后停止/正在收尾”。不接受任意录音时长，不提供无限连续模式或“立即停止”承诺。必须区别上层 close 返回与底层 DMA 停写。[现有自然完成证据](../../reports/P6-003/20261125-navigator-dma-close/summary.md)

不要求为串口原型重构整个 M4：可以包装已有受控子进程，stdout 经独立 pipe 读取，stderr 写诊断文件，记录退出与资源证据；若现有入口不能提供某项控制，明确禁用相应按钮。串口控制不连接推理音频 stdin。外部停止请求不得阻塞结果读取线程。

**M09S-TM-002 — 领航者 CPU_ONLY 启动预热。** SD 应用启动时加载固定模型、tokens 和 ORT，识别器由单一 Linux 进程持有。识别器初始化、私有 socket 就绪和 DMA 预热前后检查通过后，才移交 COM3。预热期间不得创建转录 stream、打开录音设备或接受音频。首次及后续 `start` 每次建立独立 stream、输入队列和结果通道。采集适配器收到本轮 stream 就绪信号后，才打开麦克风设备。串口 v1 状态及固定窗口行为沿用上述契约。

采集与推理进程之间使用仅本机可访问的 Unix socket 协商本轮三条管道。适配器完整采集并成功关闭音频输入后显式确认完成。PCM EOF 和完成确认都满足时才发布 final。流销毁、适配器成功退出及既有 DMA 安全清理证据齐备后才可回到 `READY`。预热失败时保留原控制台。会话失败时须遵循现有故障门槛，应用禁止静默切换到每轮加载。验收单独记录板端接受请求至 DMA `START` 及首个有效 period，并记录 PC 点击到 ACK、首条非空预览、final，跨时钟只使用请求/响应确定的区间。

## 5. 带宽、队列与断开

<a id="m09s-num-001"></a>
**M09S-NUM-001 — 有界输出。** 115200/10=11,520 B/s 是 8N1 的理想单向有效字节率，并非实测吞吐。首版 partial 最多 2 次/秒，仅保存尚未发出的最新快照；一条 partial 编码后超过 1 KiB 时跳过该预览并在状态中报告 `partial_suppressed=true`，最终文本仍完整发送。不能反复高速发送不断增长的全文。优先发送已排队的控制回复、错误和终态，再发送 partial；已经开始的帧不能被另一帧插入。同一会话终态到来后删除尚未开始发送的 partial，完成已开始的帧后，先发完整 final 再发 `state/outcome=COMPLETED`；串口失败时不能越过丢失的 final 仍发送成功终态。PC 定稿后忽略该会话迟到的 partial，防止界面退回临时文本。

TX 队列最多 8 帧/128 KiB，输入和输出单独限界；优先帧预留容量，partial 可替换/丢弃。发送单独执行，处理短写/EAGAIN，写超时建议 5 秒（原型默认，需绑定测试 profile），不能在采集、推理 owner 或结果读取回调内阻塞等待串口。发送失败/队列满通过本地错误状态记录，禁止阻塞音频来保住字幕。必须继续消费已有 ASR pipe/队列以便有限会话完成。

final 不得截短或降格为 partial；最终消息超 16 KiB 时该轮传输失败，发送小型 `OUTPUT_TOO_LARGE` 错误并禁止自动总结残片。传输结果与 ASR/资源状态分别记录。部署 profile 的有限窗口和实际文本长度需用测试确认；若要长会话或分块文本，另行扩协议。

<a id="m09s-err-001"></a>
**M09S-ERR-001 — 断开语义。** USB 拔线、PC 关闭或读超时不等于录音停止/EOF；UART 无流控时板端甚至无法立即知道接收者消失。当前有限会话按安全路径完成；不自动开始新会话，不尝试硬停。PC 连接丢失后将未确认结果标 UNKNOWN/丢失，不能补造 final。重连先收 hello、确认实例、查询状态；不自动重发命令，不重放历史文本。本版不承诺断线不丢、接收端确认、自动补传或断电恢复；本地 write 成功不代表 PC 已收到。

## 6. PC 上位机与总结

<a id="m09s-fr-002"></a>
**M09S-FR-002 — 最小上位机。** 推荐 Python + pySerial 先完成命令行/接收脚本，再接简单桌面窗口（Tkinter 等，UI 框架不是协议依赖）。必需元素：端口/波特率、连接状态、源 profile、开始/结束本轮、partial 区、final 区、总结区、错误提示和保存文本。阶段 A 隐藏自动控制，保留人工终端与“使用本轮 final 总结”；阶段 B 仅在完成连接/状态检查后启用按钮。

串口收发、界面刷新和模型调用分别执行；串口读取线程只解析并入队，不等待 LLM。partial 替换当前快照，只有本轮完整且非空 final 才能产生总结任务；同一 `(instance, session)` 在当前 PC 运行中只自动总结一次，错误/空文本不提交。阶段 A 用 PC 分配的单次演示 run_id 关联，需人工确认 final。本地保存以 PC 文件为主，无板端数据库要求；存储或模型错误要展示并允许人工重试。PC 重启后的去重/自动任务恢复不属于首版。

先用固定 summary stub 证明收发/UI 不被慢任务阻塞，再接实际模型。总结始终在 PC 或外部节点执行；第二块 Zynq 的模型部署能力单独验证。PC 可把串口收到的文本交给本机模型或已配置服务；板卡本身无需为此联网。

## 7. 实现归属与 agent 任务

以下路径均为规划，创建时再接入实际构建。禁止为了本文建立一批空文件或并行改同一源文件。

| 任务 | 最小交付和可写范围 | 完成条件 |
|---|---|---|
| P8-S01 | `scripts/host/serial_app.py` 接收/人工终端/文本保存/summary stub；阶段 A 操作说明和固定 JSONL 输入 | T-SER-01/02；板上未执行时明确 NOT_RUN；无需先做网络、数据库或板端新服务 |
| P8-S02 | `ps/app/serial/serial_app.*`、`serial_transport.*`、局部构建入口；冻结阶段 B 字段/schema fixture，与现有 owner 衔接 | T-SER-02/03/04 的 host/mock；mock 不能冒充真实 MIC 停采能力；端口隔离方案在集成前落实 |
| P8-S03 | 扩展同一 PC 工具为阶段 B 控制和简单 UI；模型 adapter 与保存功能 | T-SER-03/05；模型慢/失败时串口持续工作；不与 P8-S01 同时写同一文件 |
| P8-S04 | ARM32 打包、实际 console/UART 移交及可恢复部署步骤；有限实麦与 PC 联调 | T-SER-04/06，实际启动配置、串口独占、字节率和停止证据；未满足独占时只交付阶段 A |

独立测试规划于 `tests/ps_only/serial_app/`、`tests/end_to_end/serial_app/`；证据为 `reports/P8-S0x/<run_id>/`。M4、音频、驱动接口变化由原 owner 处理。新 wire schema 由一名整合者维护；只固定本原型需要的字段，不依赖原网络 JSON schema/journal。保留未来可复用的有限会话与 RuntimeBridge 边界，无需先搭建通用传输插件框架。

任务包写明：基准 commit、本 spec 版本/hash、阶段 A/B、有限 source profile、可写路径、适用 T-SER 测试、现有 Issue、实际运行环境。仅在引入跨模块行为或改变停止能力时按 [AGENTS](../../AGENTS.md)/开发计划进行相应评审。

## 8. 最小验收与独立判据

下列运行测试全部 **NOT_RUN**。文档审查通过不改变这些状态；模拟串口/PTY 只能证明软件行为，不能证明 USB 芯片、复位线、UART 时钟或板级停采。

| Test | 独立输入/步骤 | 通过条件 |
|---|---|---|
| T-SER-01 | 采用已有锁定样本的 M4 JSONL，与源文件文本比对；阶段 A 人工终端/接收切换，插入普通诊断行 | partial 正确替换；完整 final 与参考一致；错过/混流/不完整输入明确提示，须人工确认总结；无自动 shell 命令 |
| T-SER-02 | 固定字节 fixture：中文 UTF-8 任意切片、读超时、连续多帧、CRLF、坏 JSON、旧版本、16 KiB 边界与超长后合法行 | 不因半行超时丢字；非法请求不执行；有界缓冲、恢复至下一 LF；错误可观察；有效帧字段与预定义对象一致 |
| T-SER-03 | 独立 mock runtime 记录调用；先 hello/status 后 start；重复点击、BUSY、错误 instance/session、超时、重连和重启 | 一次一个会话；无自动重发/自动录音；响应与 id 关联；旧实例不执行；UI 不把接受命令当作已经停止 |
| T-SER-04 | 已知有限音频与 stop 注入；mock 模拟 final 前故障、final 后清理失败、慢串口/输出超长；实板步骤单列 | 正常 final 与原 ASR 一致；自然边界停止、无资源证据不回 READY；无伪造/截断 final；串口阻塞不阻塞结果消费/安全收尾 |
| T-SER-05 | summary stub 延迟/失败，重复 final、空 final、本地保存失败、UI 关闭/重开 | 接收和 UI 不等待模型；同一轮仅一次自动任务；错误可见、人工重试；结果身份不串场 |
| T-SER-06 | 真板+PC：核对 console/getty/日志隔离及回退，正常有限实麦、两轮安全重复、采集中拔 USB、重连、重新打开端口 | 记录真实 profile/镜像/驱动/baud；打开口不意外复位；断线不硬停或自动重录；文本逐项比对；实际失败/资源状态如实记录 |

阶段 A 完成条件为真实单次文本接收/人工总结演示及 T-SER-01/02 的适用部分。阶段 B 完成条件为 T-SER-02～06 对同一版本的适用 host 与实板证据。既有 G0～G5、APP-G0～3 与性能门槛不重命名、不互相代替。

## 9. 后续扩展与参考

需要远程接入、多设备、多用户、音频流或离线可靠补传时，再领取 [网口应用任务](09_PS_APPLICATION_SERVICE.md#14-agent-执行计划与交接包)。会话管理、ASR 结果和总结逻辑可复用；HTTP/WS、持久幂等和 ACK 合同仍需独立实现，不能把更换 UART 为 socket 视为已经满足网络规格。

- [Linux termios](https://man7.org/linux/man-pages/man3/termios.3.html)：串口 raw 配置与属性。
- [Linux Serial Console](https://docs.kernel.org/admin-guide/serial-console.html)：console 输出和登录进程是独立配置项。
- [pySerial API](https://pyserial.readthedocs.io/en/latest/pyserial_api.html)及[读取说明](https://pyserial.readthedocs.io/en/latest/shortintro.html)：超时、读写和 RTS/DTR。
- 已有 Issue [#1](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/1)、[#2](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/2)、[#3](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/3)、[#4](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/4)继续按原任务处理；串口方案不关闭底层问题。

## 10. 中文 TTS 的显式协议扩展（2026-11-27）

需要板端播报时，使用 [M9B 模式与 voice_serial_v2](09B_SPEECH_MODE_CONTROL.md#7-串口-voice_serial_v2-扩展) 和 [P9 增量计划](../TTS_DEVELOPMENT_PLAN.md)。本文件的 console_demo/serial_control_v1、三命令、请求中不接收模型文本及停止语义保持原义；v1 不自动接受 speak。v2 的有限 TTS 文本字段只在已完成 UART 独占、选定对应 profile 后启用，不发送给控制台 shell，也不接入 ASR 的二进制音频 stdin。

后续实现复用既有串口应用/上位机，显式绑定 wire 版本与 capability；受理回复与播报终态分开，使取消和查询可以继续提交。TTS 相关实现、协议和真串口结果由 P9-T06/07 单列，不把原 v1/PTY 结果当作 TTS 闭环已通过。
