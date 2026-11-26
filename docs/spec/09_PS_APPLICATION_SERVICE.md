# M9 — PS 应用服务与外部接口 Specification

> **文档版本：** v0.2 · 2026-11-27（Europe/Berlin）；本次调整阶段适用范围，正文网络协议 v0.1 保留。  
> **合同状态：** Proposed Contract，可作为 P8 任务的实现与独立验证输入；正式实现需绑定本文件版本/hash。  
> **实现状态：** 本次只交付规格与导航；M9 网络服务、持久化、上位机及下列 T-APP 用例均为 NOT_RUN。现有音频/ASR 成果按原报告独立认定。  
> **目标：** 领航者 XC7Z020 / ARM32 Linux / 现有 M1–M8 ASR 链路；本文件为后续 Ethernet profile，当前串口原型见 §0。  
> **代码取证基线：** `3193c98450300d4c79fd40508d4539dd7106a7bf`。后续 agent 先比较实际基线，不能把本文观察当作永远最新的实现。

导航：[总体设计](../OVERALL_DESIGN.md) · [公共接口](00_INTERFACE_CONTRACT.md) · [M4](04_ASR_RUNTIME.md) · [M4 子模块](implementation/04_ASR_RUNTIME_IMPL.md) · [开发计划](../AGENT_DEVELOPMENT_PLAN.md) · [目录](../PROJECT_STRUCTURE.md) · [测试计划](../verification/TEST_PLAN.md) · [需求追踪](../verification/REQUIREMENTS_TRACEABILITY.md)

## 0. 当前开发优先级（2026-11-27）

用户选择先用串口完成原型。当前执行 [M9 串口上位机原型](09A_PS_SERIAL_PROTOTYPE.md) 的 P8-S01～S04 / T-SER-01～06；本文件及 P8-001～008 转为后续网口服务合同。下文“首版/v0.1”的 HTTP/WS、SQLite、持久 ACK/补传等要求只适用于网络 profile，不是串口原型的依赖或验收门槛。串口采用独立的简化协议与明确的断线可能丢失语义，不能宣称已经满足本网络合同；M4/M5 所有权与安全停止约束继续适用。

## 1. 目标、范围与首读说明

本模块把现有 ASR 执行链路封装为可被上位机操作、可向外部总结节点提供可靠文本的 Linux 服务。用户需求为：开发板经网口输出转录；PC 或另一块 Zynq 接收后调用更大模型总结；上位机能够实时查看与控制开发板。下文标注为 Proposed 的容量与默认值是设计起点，不是实测性能。

<a id="m09-fr-001"></a>
**M09-FR-001 — 职责边界。** M9 在 PS Linux 用户态完成会话编排、结果分发、HTTP/WebSocket、文本记录和状态发布。M4 继续独占 sherpa stream，M5 继续独占 DMA 编程；M9 不直接访问 DMA/PL 寄存器、不增加 Fbank、不改变固定模型/子图/数值合同。MAC/PHY 由现有 PS GEM、驱动和板级配置提供。首版不开发 PL TCP/IP，也不在 ASR 板执行总结模型。

这里的 M5 独占范围是本项目 ASR 的 AXI DMA/Buffer；PS GEM 的网络 DMA/descriptor 仍由 Linux 网卡驱动管理，M9 通过普通 socket 使用网络，不将网卡划归 M5。

<a id="m09-fr-002"></a>
**M09-FR-002 — 首版使用范围。** `finite_session_v1` 一次最多一个非终态会话、一个已配置的可靠接收者 primary、有限数量 observer。一次健康输入结束产生一个文本段的 final；可显示 partial；外部接收并持久化后异步总结。有限文件/replay 可先开发，真实 MIC 必须有可证明的正常停止接口。单会话最长输入时间、队列和文本上限必须有限。任意无限连续收音、自动 endpoint、会中换模型、自动 CPU/HYBRID 切换、多设备集群、网络音频上传、远程 shell、OTA 和通用模型部署 API 不属于 v0.1。

质量阅读入口：§2–3 为依赖/实现归属，§4 为状态与时序，§5–7 为接口，§8–9 为存储/并发，§10 为配置部署，§11 为外部总结合同，§12 为性能口径，§13 为独立验收，§14 为 agent 任务包，§15 为平台取证与后续扩展。

### 1.1 三个完成状态必须分开

| 状态 | 能证明什么 | 不代表什么 |
|---|---|---|
| ASR 会话 `COMPLETED` | 健康 EOF、真实 final、资源安全收尾及本地事务成功 | PC 已收到、总结已完成 |
| 文本 `DELIVERED` | primary 已确认持久保存到该会话的 terminal seq | 大模型已处理 |
| 总结 `SUCCEEDED` | 外部应用完成指定文本范围的总结任务 | ASR 模型精度或硬件加速达标 |

## 2. 依赖、已有能力与集成边界

### 2.1 已有入口与缺口

| 取证入口 | 基线中已有行为 | M9 复用／必须新增 |
|---|---|---|
| [inference_worker.h](../../ps/app/runtime/inference_worker.h) | partial/final/interrupted/reset-ack；epoch/generation/chunk/samples；`TryPopResult` | 复用结果；只有一个 dispatcher 弹出，再分发给多个 sink |
| [stdin/JSONL 合同](implementation/M4_STDIN_STREAMING.md) | UTF-8 JSONL；每行 flush；正常 EOF 一次 final；输入 16 kHz mono f32le | 第一阶段可用专用读取线程适配；不可把 stderr 当结构化结果 |
| [MIC 入口](../../ps/app/audio/mic_live_cpu_only.cc) | 采集父进程、推理子进程、独立结果观察线程；有限 period 入口 | 不能宣称已有常驻 start/stop API；需新增可控停止与真实采集截止证据 |
| [M4 §9](04_ASR_RUNTIME.md) | 唯一 stream owner；旧 generation 失效；默认 endpoint 关闭；EOF/drain | 原合同继续有效；网络线程只发控制请求 |
| [公共合同 §11.2](00_INTERFACE_CONTRACT.md) | 采集 STOP、source quiescent、DMA 停写和软件退出不同 | M9 只消费 M1/M2/M4/M5 提供的完成证据，不自行推断 |

<a id="m09-if-001"></a>
**M09-IF-001 — RuntimeBridge 合同。** 首版通过一个版本化桥接对象接受 `Start(session_config)`、`GracefulStop(session_id, request_id)`、`Abort(session_id, request_id, reason)`，输出 `Ready`、不可变 `RuntimeResult`、`TerminalEvidence`。这些名称是待实现的逻辑 API，不是声称已有的函数。提交返回 `ACCEPTED/REJECTED`，完成异步通知；所有输入按值复制或持有显式不可变引用。输出绑定 session_id、capture_epoch、stream_generation；M9 不生成 M5 epoch，不复用 M4 generation。桥接者拥有运行对象或子进程句柄及其 join/退出责任，HTTP/WS 回调不拥有它们。

`TerminalEvidence` 至少包含：运行完成原因、M4 final 是否实际发布、实际样本计数/连续性检查结果、采集源停止证据、M5 DMA 停写/租约回收状态、M4 owner 退出状态、待处理错误、模式/bundle 身份。对 file/mock 中不适用的硬件项标 N/A，并保留 source_kind，不能冒充 MIC 实板证据。字段来自现有 owner 的确认，而非固定等待或网络断开。

**真实 MIC 的当前停止能力限制：** [开发计划 P6-003](../AGENT_DEVELOPMENT_PLAN.md)及 [Issue #2](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/2)记录 HP1 在途 terminate 阻塞；当前已验证方式是后台完成有限窗口后回收。因此首版实板 profile 默认 `stop_policy=finish_finite_window`：stop 被接受后继续安全采完已声明的本轮窗口并自然 EOF，状态明确 `stop_pending`，不能显示“麦克风已停止”。只有对应板/驱动版本通过有界停采证据后才暴露 `cutoff_at_verified_boundary`。`max_input_ms` 是上限，实际有限窗口必须在 start 前确定且不超过它；不支持的时长返回 422，不能为了自然收尾超出接受的上限。HTTP 响应/状态须返回 selected_window_samples、sample_rate、stop_policy 和实际 stop_observed 样本位置。已存在有限窗口中间主动停止能力的文件/mock 不证明真实 MIC 可即时停止。

依赖读取范围：M00-IF-003/004/015、M00-TM-201；M04-FR-001/002、M04-TM-001/004/007/201/202；M4.S06/S07；需要改真实采集停止时联合 M1/M2/M5 文件所有者。CPU_ONLY/参考运行不因 M9 打开 PL 设备；模式采用实际 bundle 支持的枚举，不把测试入口的 `OFFLINE_FIXED` 自动解释为正式 `HYBRID`。

### 2.2 服务拓扑

```mermaid
flowchart TB
    subgraph B["ASR 板"]
        A["M1/M2 音频"] --> R["M4 Runtime"]
        R <--> H["M5 / PL 加速路径"]
        R --> D["唯一结果分发器"]
        D --> J["持久事件记录"]
        C["M9 会话管理"] -->|"控制请求"| R
        J --> N["HTTP / WebSocket 服务"]
        N -->|"控制与确认"| C
    end
    N <-->|"Ethernet"| E["外部接收与总结服务"]
    E <--> U["上位机界面"]
    E <--> L["总结模型"]
```

板端是 HTTP/WS server，PC/第二块板的接收进程主动连接。服务端仍能持续推送事件。v0.1 浏览器通过外部 companion 服务操作；浏览器关闭不终止采集或总结。外部节点与模型服务可以同机，也可以分开。标准网络接口就绪时，应用功能不要求新增设备树节点或 bitstream。

## 3. 实现单元与文件归属

以下均为**计划路径**，本次不创建空实现文件。M9 模块内头文件与源码相邻；不把 HTTP 字段加入 M5 UAPI。

| 子单元 | 计划位置 | 唯一职责／所有者 |
|---|---|---|
| M9.S01 | `ps/app/service/service_main.cc`、`service_config.*` | 配置、实例锁、启动恢复、服务进程生命周期 |
| M9.S02 | `ps/app/service/session_manager.*` | 单会话 FSM、命令去重、接受与完成状态；不直接调用 sherpa |
| M9.S03 | `ps/app/service/runtime_bridge.*` | 与 M4.S06/S07 及音频入口对接；结果/控制身份与终止证据 |
| M9.S04 | `ps/app/service/result_dispatcher.*`、`event_codec.*` | 唯一结果消费、partial 替换、事件校验与不可变序列化 |
| M9.S05 | `ps/app/service/event_journal.*` | 持久事件、命令账本、session 元数据、ACK 与回收；单写者 |
| M9.S06 | `ps/app/service/http_api.*`、`ws_hub.*` | 版本化网络 API、角色检查、独立连接发送状态 |
| M9.S07 | `ps/app/service/service_metrics.*` | 状态快照、容量/延迟计数、错误映射；无第二套运行状态机 |
| M9.S08 | `tests/end_to_end/app_service/reference_collector.*` | 独立接收协议参考与总结 stub；验收用，不是板端产品进程 |

协议 schema/fixture 计划放 `docs/spec/schemas/application_v1/`；小型固定输入在 `tests/ps_only/application/fixtures/`；协议单元测试在 `tests/ps_only/application/`；板测在 `tests/end_to_end/app_service/`。构建/验证入口分别在 `scripts/build/`、`scripts/verification/`，部署配置在 `configs/application/`，证据在 `reports/P8-xxx/<run_id>/`。M4/音频共享源文件只由相应 owner 修改，P8 集成负责人合入，不能由多个 agent 同时编辑。

## 4. 会话状态、正常停止与异常

<a id="m09-tm-001"></a>
**M09-TM-001 — 状态机。** service availability 为 `RECOVERING/READY/DEGRADED/FAULT/SHUTTING_DOWN`；它与下面的 session state 分开。`STARTING/RUNNING/STOPPING/DRAINING/FINALIZING/ABORTING` 都占用唯一 active slot。`COMPLETED/ABORTED/INTERRUPTED/FAILED` 为不可逆终态。后端未证明静止时，即使已记录用户可见错误，服务保持 FAULT 且不放行新会话。

| Pre-state / 输入 | 处理与副作用 | 可见后继 |
|---|---|---|
| 无 active + start，配置、容量、owner 就绪 | 持久保存命令意图、session.accepted 和配置快照，提交成功才调用 RuntimeBridge | STARTING；HTTP 202 表示已接受 |
| STARTING + 真实 Ready | 确认模型/stream ready 后才允许采集；发布状态 | RUNNING |
| STARTING + stop | 锁存 stop；禁止开始采集；若 stream 成功建立，按空输入健康 EOF；初始化失败则 FAILED | STOPPING 或 FAILED |
| RUNNING + stop/达到约定输入时长/有限源正常结束 | 锁存唯一正常停止请求，确定健康音频截止边界 | STOPPING |
| STOPPING + 健康截止、全部可接受音频已移交 | 关闭新输入；M2 按现有尾处理一次 EOF | DRAINING |
| DRAINING + M4 实际 final | 保留完整文本和原身份；不再发该段 partial；完成资源收尾 | FINALIZING |
| FINALIZING + 健康终止证据 + 持久事务成功 | 同一事务提交 transcript.final、session.ended(completed)、session 状态和命令完成信息 | COMPLETED；释放 active slot |
| 运行中 + abort，且 M4 正常 final 尚未发布 | 投递 M4 取消，停止正常结果发布；若 MIC 只支持自然收尾，则继续消费/丢弃后续输入并保留 DMA 资源直到本轮安全结束 | ABORTING；收尾后 ABORTED |
| 音频缺口/输入错误/运行时异常 | 保留首错；既有流作废；安全回收后记 session.ended(interrupted/failed) | INTERRUPTED 或 FAILED |
| 控制失败、资源停写未证明 | 记录 FAULT；禁止新会话；等待已有 owner 的恢复结论 | FAULT，不通过进程退出推断已安全 |

`FAILED` 用于启动未成功或服务/配置/持久化故障；`INTERRUPTED` 用于已经接受输入后的采集/推理/进程中断；用户显式取消为 `ABORTED`。原因码补充具体首错，不能仅返回“识别失败”。

<a id="m09-tm-002"></a>
**M09-TM-002 — 健康 EOF。** 正常停止必须冻结一个可审计的音频前缀：M1/M5 报告停止边界，M2 接收该边界之前全部连续完整 period，并按既有重采样/EOF 合同输出；记录最终真实输入样本数及最后模型采样索引。FIFO/DMA 中被主动舍弃的尾段必须按现有采集合同明确属于截止边界之后；若不能证明此前无缺口、索引正确、DMA 安全停写，就以中断结束，不能把“关闭 pipe”伪装成健康 EOF。M4 真正 InputFinished/drain 后才可产生 final；空健康输入沿用 M04-TM-202，产生一次空 final，外部跳过无内容总结。网络断开不是 EOF。

<a id="m09-tm-003"></a>
**M09-TM-003 — 并发决定点。** M4 的 run_control/发布线性化点决定 final 与 abort/reset 的先后；M9 接收网络消息或弹出结果的先后不能重写它。取消先被 M4 接受则后续旧流 final 受抑制；final 已被 M4 发布则后来的 abort 返回 `runtime_final_already_published`，等待正常收尾，不撤回该结果；这不表示 M9 已完成持久化。RuntimeBridge 必须把此决定作为显式 outcome 返回，不能无锁查看“最新状态”猜测。后续资源/存储收尾失败仍可使 session 进入 FAILED，且不得对外发布 completed 事务。重复 EOF/stop 不产生第二个 final。

<a id="m09-tm-004"></a>
**M09-TM-004 — 期限与关闭。** HTTP 接受期限、ASR start/drain 期限、M5 job/recovery 期限、WS 保活期限分别配置，采用本机单调时钟。HTTP 超时仅表示调用者未收到答复，不能撤销已持久接受的命令。drain 超期触发已有 abort/recovery，报告 `DRAIN_TIMEOUT`，不把 partial 改名为 final。服务 SIGTERM 停止接受新 start，尝试按配置完成当前会话；超过服务退出预算时进入安全取消路径。任何强制终止仅可在 M5 已隔离旧 DMA、对象引用安全之后进行；无法证明则 FAULT 并交给既有恢复 owner。服务管理器的强杀期限必须覆盖恢复预算，不能用 kill 作为正常 stop。

## 5. 标识、事件和文本语义

<a id="m09-if-002"></a>
**M09-IF-002 — 标识与数值编码。** 所有消息为 UTF-8 JSON，HTTP API major=1；未知 major 拒绝。禁止 NaN/Infinity、重复 JSON key 和无效 UTF-8。所有可能达到 64 位的计数、样本索引、seq、revision、epoch/generation 和 monotonic 时间用规范十进制字符串（`0` 或无前导零的数字串），范围 0..2^64−1；禁止浏览器按 Number 转换。小型 schema_version、采样率等明确为 uint32 的字段可用 JSON 整数。非必需字段缺失与 null 的含义由 schema 明确；v1 新增可选字段允许忽略，未知事件类型不得被 primary 跳过并 ACK。

| 字段 | 唯一含义／生成与生命周期 |
|---|---|
| `device_id` | 部署配置中的稳定设备标识；不使用动态 IP 代替 |
| `journal_id` | 本地事件记录初始化时生成的 UUID；正常重启不变；存储重建必须新 ID |
| `boot_id` | 每次服务进程启动的新 UUID；标识单调时钟/临时状态域 |
| `session_id` | 服务端生成 UUID；命令意图和 session 一起持久化；不回收复用 |
| `segment_id` | v1 固定为字符串 `1`；未来分段版本另行扩展 |
| `seq` | 设备 journal 范围的全局可靠事件序号，从字符串 `1` 起跨会话/重启递增；未提交事件不得占公开序号 |
| `revision` | 同一 session/segment 临时文本版本，从 `1` 起递增；final 使用大于最后 partial 的版本；不作为补传游标 |
| `capture_epoch/stream_generation` | 由现有 M5/M4 提供；日志与桥接检查保留，不替代 session_id |

<a id="m09-if-003"></a>
**M09-IF-003 — 公共事件信封。** 每个事件包含 `schema_version:1,type,device_id,journal_id,boot_id,session_id,seq,emitted_mono_us,payload`。`session_id` 对设备级临时状态可为 null；可靠事件 seq 非 null，临时事件 seq=null。`emitted_mono_us` 是原始产生进程的单调时间，只能在同 boot_id 内比较；重放保持原始内容/时间/seq，不改写为发送时间。可靠事件的去重键为 `(device_id,journal_id,seq)`；客户端即使收到相同文本，也不能仅按 text 去重。

| type | 可靠性 | payload 必需字段及语义 |
|---|---|---|
| `session.accepted` | 持久/补传 | request_id、source_kind、runtime_mode、bundle_id、config_sha256、max_input_ms；表示命令接受，不表示麦克风已经运行 |
| `transcript.partial` | 最新快照 | segment_id、revision、text、sample_rate_hz、last_sample_index、capture_epoch、stream_generation；空输入索引为 null |
| `transcript.final` | 持久/补传 | 与 partial 相同字段，加 `end_reason`（eof/user_stop/duration_limit）；整段定稿，text 可为空 |
| `session.ended` | 持久/补传 | status、reason_code、final_seq（无 final 时 null）、last_sample_index、input_contiguous、resource_cleanup、config_sha256 |
| `session.state` | 最新快照 | state、pending_request_id、asr_progress、capture_stopped；状态单独更新 |
| `device.status` | 最新快照 | availability、active_session_id、journal 高/低水位、primary ACK、队列/存储与错误快照 |
| `device.error` | 尽力通知 | code、source、session_id、retryable；完整首错另存 session 或服务日志；不声称必达 |

`last_sample_index` 沿用 M4 JSONL 的模型输入采样域，表示送入 worker 的最后真实样本，不能标注成词结束时刻。若需要采集侧时钟或更精确的识别对应位置，新增不同字段并记录时基；不能混用 48 kHz 采集索引与 16 kHz 模型索引。

<a id="m09-fr-003"></a>
**M09-FR-003 — partial 替换。** partial 是完整文本快照；接收端按 session_id/segment_id/revision 替换，不追加。相同文本可合并发布但 revision 不倒退。partial 不写入可靠 journal、不要求补传；限频和队列满时保留最新值。final 后相同 segment 的迟到 partial 被丢弃并计数；旧 epoch/generation 结果按 M4 规则抑制，不能映射到新 session。

<a id="m09-fr-004"></a>
**M09-FR-004 — 最终提交。** 正常会话在真实 final 和健康资源收尾证据均具备后，以一个数据库事务提交 final 与紧邻的 ended(completed)，并更新 session 和命令完成记录。先完整提交再向任何网络客户端发布；final_seq 指向该事务中的 final。一个 v1 会话最多一个 final、恰一个 ended；异常会话可以只有 ended。若事务失败，不发布成功结果、不释放成 READY。M4 在 RAM 中已发布而 M9 尚未提交的 final 不属于已持久交付承诺；服务崩溃后按 §8 恢复中断，不伪造它。

示例（假设该会话的 accepted 已使用 seq=1；随后 ended 的 seq=3）：

```json
{
  "schema_version": 1,
  "type": "transcript.final",
  "device_id": "asr-board-01",
  "journal_id": "1b33f030-df85-4c67-b2fe-301721df0910",
  "boot_id": "e3b38236-3eb8-4e18-8b6a-3251b11b8c55",
  "session_id": "9ee585ea-fc4d-46f0-a405-6453c58f9042",
  "seq": "2",
  "emitted_mono_us": "12345678",
  "payload": {
    "segment_id": "1",
    "revision": "8",
    "text": "今天讨论了系统接口和开发计划。",
    "sample_rate_hz": 16000,
    "last_sample_index": "159999",
    "capture_epoch": "3",
    "stream_generation": "1",
    "end_reason": "user_stop"
  }
}
```

## 6. HTTP 控制合同

<a id="m09-if-004"></a>
**M09-IF-004 — REST API。** v1 使用 `/api/v1`、JSON 请求/响应、明确 Content-Type 和长度上限。成功响应形如 `{schema_version:1,request_id,data}`，失败形如 `{schema_version:1,request_id,error:{code,message,retryable,details}}`；details 只含有界诊断字段。HTTP 状态与业务 code 必须同时满足下面合同。GET 不产生采集/复位副作用；无硬件尚可读设备状态。

| Method / path | 请求／权限 | 成功响应及条件 |
|---|---|---|
| `GET /status` | 任意已授权角色 | 200；version/build/config、capabilities、availability、command_epoch、active session、journal_id/low_seq/high_seq/acked_seq、错误及有界指标 |
| `POST /sessions` | controller；见下列 body | 202；session_id、request_id、state=STARTING、status_url；持久接受意图成功后才响应 |
| `GET /sessions/{session_id}` | observer/controller/primary | 200；state、source/mode/bundle、最新 partial（如仍存在）、final/ended seq、交付状态与错误；已回收历史返回 410 |
| `GET /sessions?after=<ordinal>&limit=<n>` | 已授权角色 | 200；按内部持久 session ordinal 升序、有界分页；返回 next_after；主补传依靠全局 journal 而非此列表 |
| `POST /sessions/{id}/stop` | controller；request_id/command_epoch | 202；正常停止已接受；已在停止则返回同一效果；终态 200/no-op |
| `POST /sessions/{id}/abort` | controller；同上，可有受限 reason | 202；显式取消已接受；若已知 M4 final 已发布则 200/runtime_final_already_published；终态 200/no-op |
| `GET /requests/{request_id}?command_epoch=<uuid>` | 原 controller 身份 | 200；ACCEPTED/RUNNING/SUCCEEDED/FAILED、session_id 与稳定错误；过期信息 410 |

POST start 的必需字段为 `request_id`（UUID）、`command_epoch`（取自 status）、`source_id`（本地 allowlist）、`runtime_mode`、`bundle_id`、`max_input_ms`（uint32，>0 且不超过本地 profile）。source_id 只映射已配置 MIC 或测试 fixture，不接受网络上传音频、任意文件路径、URL、shell 参数。测试 source 必须在 capabilities 明确标示；真实部署默认不暴露 mock source。模式/bundle 在会话期间不可变。

<a id="m09-if-005"></a>
**M09-IF-005 — 幂等控制。** 键为 `(authenticated_controller_id,command_epoch,request_id)`；记录 method、规范化 path、经校验/补默认后的 body hash、session_id 和 outcome。相同键同参数返回原命令的当前结果，不重启设备；相同键异参数返回 409 `IDEMPOTENCY_CONFLICT`。先保存意图再做 runtime 副作用。新 start 与 active slot 的占用在同一串行控制域判定，两个并发请求最多一个成功接受。

command_epoch 为服务管理的 UUID，启动恢复完成或命令账本达到上限且无 active/inflight 命令时可持久轮换。先查已知命令，再检查 epoch；未知且非当前 epoch 的请求返回 409 `STALE_COMMAND_EPOCH`，绝不作为新命令执行。旧记录回收后仍拒绝其旧 epoch，解决迟到重试重复启动。当前 epoch 记录不回收；为 active 会话的 stop/abort 预留至少两个记录槽；到上限时拒绝新 start，终态后轮换。客户端收到超时先用原键查询/重试，不能自动换新 UUID。

| HTTP / code | 条件 | 副作用 |
|---|---|---|
| 400 `INVALID_REQUEST` | JSON/UTF-8、重复 key、类型、范围或未知写字段非法 | 无 |
| 401 / 403 | 未认证／角色不符 | 无 |
| 404 `NOT_FOUND` | 未知 route/session/request | 无 |
| 409 `SESSION_BUSY`、`IDEMPOTENCY_CONFLICT`、`STALE_COMMAND_EPOCH` | 当前状态或身份冲突 | 不建立第二个会话 |
| 410 `HISTORY_EXPIRED` | 已明确回收的历史 | 不自动从最新位置重试 |
| 413 `REQUEST_TOO_LARGE` | 请求上限超出 | 无；限制读取量 |
| 415 `UNSUPPORTED_CONTENT_TYPE` | 非 JSON 控制 body | 无 |
| 422 `UNSUPPORTED_CONFIGURATION` | source/mode/bundle 不在已验证 allowlist | 无 |
| 429 `RATE_LIMITED` | 超过控制请求/连接预算 | 无；包含 retry_after_ms |
| 503 `NOT_READY`、`STORAGE_UNAVAILABLE`、`RESOURCE_EXHAUSTED` | 后端不安全、存储/内存预算不足 | 新 start 无 runtime 副作用；已接受请求可查询 |

每个网络请求不等待整个录音或模型推理完成；202 是接受确认。启动/停止真正完成由状态和可靠事件反映。精确接受时间上界以 §12 profile 为准，不把 202 当作实时启动保证。

若竞争结果在 HTTP 202 后才由 RuntimeBridge 确定，request outcome 异步记录 `runtime_final_already_published`，原 HTTP 响应不能追改。命令查询的 SUCCEEDED/FAILED 指该命令的实际效果；start 成功指 Ready，不指整场识别完成；stop 成功指正常会话收尾；abort 的 outcome 可以为 applied/already_terminal/runtime_final_already_published。旧 metadata 仅在有界 tombstone 命中时返回 410；已无记录可证的随机 UUID 返回 404，不承诺无限 tombstone。

## 7. WebSocket、补传与应用确认

<a id="m09-if-006"></a>
**M09-IF-006 — 建连与角色。** `GET /api/v1/events` Upgrade，子协议 `asr.events.v1`，按 RFC 6455 使用 UTF-8 text messages；v1 不启用压缩、不收二进制业务帧。每条完整 WS message 恰好一个 JSON；分片由库重组后校验总长度，不能按单帧规避上限。客户端首条必须为下面 subscribe；超时或非法状态关闭。原生 primary 通过 Upgrade 的 Authorization 提供凭证。浏览器经 companion 服务访问，不把长期 token 放 URL，也不要求原生浏览器设置自定义 Authorization 头。

```json
{
  "type": "subscribe",
  "schema_version": 1,
  "role": "primary",
  "consumer_id": "summary-node-01",
  "journal_id": "1b33f030-df85-4c67-b2fe-301721df0910",
  "after_seq": "0"
}
```

primary 只能使用配置绑定的 consumer_id；首连先 GET status 获得 journal_id，`after_seq=0` 请求全部仍可用历史。observer 的 subscribe 使用 role=observer，after_seq=null，默认只接收此后 live 和当前状态/最新 partial；它不持有可靠交付承诺。

<a id="m09-if-007"></a>
**M09-IF-007 — 顺序与恢复。** subscribe 成功返回 `subscribed`，含 subscription_id、journal_id、requested_after_seq、effective_after_seq、replay_high_seq、low_seq、acked_seq。先校验请求游标，再取 `effective_after_seq=min(requested_after_seq,已持久acked_seq)`，允许向前重放以补齐“接收端已保存、板端尚未收到 ACK”的窗口。设接收请求时已持久最高序号为 H：primary 依次获取 effective_after_seq+1..H，再发送 `replay_complete(through_seq=H)`，随后继续 H+1。实现使用同一个持久 journal cursor 跟随尾部，不用“先快照，再临时注册回调”的有洞方案。重放期间暂不交错 partial；追上 H 后可插入临时事件，可靠 seq 仍严格递增。会话在断线期间完整开始/结束也在全局流中可发现。

每次拉取为有界批次，不长期持有数据库读事务或把整个 journal 放 RAM。primary 不允许过滤可靠事件类型或 session，否则 ACK 无法代表连续前缀。cursor>high_seq 返回 `CURSOR_AHEAD`，journal_id 不符返回 `JOURNAL_MISMATCH`，cursor+1<low_seq 返回 `HISTORY_EXPIRED`；发送明确 `resync_required` 后以应用关闭码 4009 关闭，不静默跳到最新。重复补传的 seq/内容保持不变。observer 若自己的发送队列溢出，断开并以 4008 `SLOW_OBSERVER` 提示重新取状态。

<a id="m09-if-008"></a>
**M09-IF-008 — ACK 与 fencing。** 同一时刻只允许一个有效 primary subscription。新认证连接成功替换旧连接时生成新 subscription_id，旧连接立即失效；任何旧 subscription 的 ACK 不生效。ACK 为 `{type:"ack",schema_version:1,consumer_id,journal_id,subscription_id,through_seq}`。接收端只能确认已完整、持久保存的连续事件前缀。服务端验证角色、绑定身份、journal、当前 subscription 及 `through_seq <= 本连接从effective_after_seq开始连续实际发送的最高可靠seq`；primary 已保存但板端未确认的记录必须重放后重新 ACK。相同/更低 ACK 幂等，不倒退；越界 ACK 拒绝，不能借 ACK 删除未发数据。特别覆盖板端 ACK=4、PC 已保存至7、H=7且再无新数据的情形：本次实际重发5..7，PC 去重后 ACK7，不能等待不存在的第8条。

ACK 接受后先持久保存设备级 acked_seq，再回 `ack.accepted`；若响应丢失可重复。observer 或 controller-only 不能推进 ACK。TCP/WS Pong、socket send 成功、UI 已显示均不算业务 ACK。接收端重连使用本地已持久连续游标；发送方不得仅凭已有 acked_seq 把较旧的合法游标强制跳过。已回收历史按上段显式报错。

WebSocket 不接受 start/stop/任意 RPC，控制统一走 HTTP。只允许 subscribe、primary ack 和协议 ping/pong；未知消息返回有界错误后关闭 1008，格式错误 1007，超限 1009，正常退出 1000。保活和重连采用 §10 有界策略；网络断开只影响传输，active 会话在已预留容量范围内继续。

## 8. 持久记录、重启恢复与交付语义

<a id="m09-fr-005"></a>
**M09-FR-005 — 持久记录。** V1 参考实现选择本地 SQLite，单写者、WAL、`synchronous=FULL`；启动核对实际生效设置和本地文件系统，不把 `/tmp`、tmpfs 或网络挂载当持久卷。版本/许可证/ARM32 构建在 P8-001 固定。可靠事件、session、命令意图/完成状态及 ACK 的事务一致性是合同；替换存储引擎需评审并满足相同 crash oracle。不得逐条 partial 刷盘。承诺的 durable 边界是已成功完成同步事务；断电存储能力另外用目标介质取证，进程 kill 测试不能证明物理断电耐久性。

| 逻辑表／记录 | 主键与内容 | 原子性与回收 |
|---|---|---|
| journal_meta | device/journal 身份、next_seq、low/high_seq、acked_seq、schema_version | 和相关事件/ACK 同事务；journal_id 不因普通重启改变 |
| reliable_events | `(journal_id,seq)`、完整不可变序列化事件 | final/ended 成对提交；保留序号与原始 boot_id |
| sessions | session_id、ordinal、config snapshot/hash、active/terminal、final/ended seq、首错 | active 状态和接受命令一起提交；终态由最终事务更新 |
| commands | controller/epoch/request_id、body hash、session_id、outcome | 副作用前先持久意图；相同键不重做 |
| receiver_progress | 固定 consumer_id、acked_seq | ACK 回复前同步提交；subscription lease 只在本次连接有效 |
| control_epochs/tombstones | 当前 epoch、有界旧元数据／删除标记 | 不回收当前 epoch、active 或未完成命令 |

SQLite 采用有符号 64 位 INTEGER 时，不能把外部 uint64 溢出强转为负数。V1 可在应用将 seq/session ordinal 实现上限限定为 2^63−1，并在达到上限前拒绝新记录、报告 `SEQUENCE_EXHAUSTED`；schema 明确此实际范围，其他来自 M4 的 uint64 用十进制字符串保存。不得按不等长十进制字符串的字典序排列 seq。数值上界、journal 格式版本和 migration 检查由同一 codec 定义。

start 准入同时预留本轮至少三个可靠 seq（accepted、final、ended）及 metadata/command 的所需编号，保证已接受会话仍能写终态；异常路径只消耗实际使用的序号，不能在公开可靠流中留下未提交的预留空洞。接近实现最大值时拒绝start，不等待已接受会话结束时才发现终态序号耗尽。

<a id="m09-err-004"></a>
**M09-ERR-004 — 提交结果未知。** 提交等待超时、调用线程断开或磁盘操作卡住不等于事务回滚。将该请求记为内存中的 UNKNOWN 并封闭相关新副作用，使用稳定事务/session/request键；watchdog可请求Runtime安全停止，但不能竞相另写“失败终态”覆盖仍可能成功的final事务。必须先隔离/排空旧writer，保证其不会再提交，再回读持久状态：若最终事务存在则保留并补传原结果；若已确认不存在才提交interrupted/failed。start意图同理，确认未执行前不重复调用RuntimeStart。状态API显式报告storage_outcome_unknown；不把它答成成功或已回滚。重启恢复遵循同一事务判定。

<a id="m09-err-001"></a>
**M09-ERR-001 — 重启恢复。** 启动先获取实例锁、核对数据库完整性/身份与版本，恢复 journal 和 session，再验证 M4/M5 旧资源安全状态。若已有最终事务则原样补传，不能重新启动该会话。若有已接受而无 terminal 的会话，无论崩溃在 runtime 启动前、录音中、drain 中、final 已生成但未提交，均不自动恢复采集；在资源隔离确认后提交一个 `session.ended`，status=interrupted、reason=SERVICE_RESTART、final_seq=null，并将未完成命令写入明确恢复结果。空白数据目录首次初始化需显式配置；已有记录损坏/丢失不能默默建新 journal 继续，进入 FAULT。boot_id 与 command_epoch 更新，旧临时状态/连接全部失效。

如果设备旧 DMA 无法确认安全，允许网络提供 FAULT/历史查询，不允许新 start；不得为了写一个完整 ended 就编造 `resource_cleanup=confirmed`。故障期间不能写盘时记录内存/系统日志诊断并返回 STORAGE_UNAVAILABLE；下次恢复仍依完整事务判断，不补造成功 final。

<a id="m09-if-009"></a>
**M09-IF-009 — 回收与交付。** 可靠事件只允许删除一个已被 primary 持久 ACK 的连续前缀；未 ACK 事件无论多旧都不自动覆盖。推进 low_seq 与删除同事务；保留 high_seq/next_seq，不复用 seq。会话 `DELIVERED` 的条件是 acked_seq≥该会话 ended_seq；外部总结失败不撤销 DELIVERED。已完成 metadata 可以按有界条数/时间回收，但 active、未交付、当前 epoch 命令及其必要引用不得回收。回收后历史 API/补传按 410/明确 resync 处理，不能假装仍完整。替换 primary、清空数据、重建 journal 是单独维护操作，v1 不开放网络管理接口；不得自动让一个新 primary 冒用旧确认历史。

SQLite 删除记录并不保证文件立即变小。文件大小预算计入 DB/WAL/SHM、索引、空闲页与临时空间；checkpoint/压缩由存储 owner 调度，不在采集或网络回调中执行，不能持有长读事务阻止 WAL 回收。实际 DB/WAL 增长受配置上限和文件系统余量检查约束。

primary 从早于acked_seq的仍保留范围重新读取时，为有效subscription的读取cursor保留必要历史，或在无法继续保留时显式HISTORY_EXPIRED并断开；不能在两批读取间GC后跳过缺失seq。历史pin不允许无界占用：达到连接/存储策略期限可先关闭慢连接再释放pin。镜像克隆、更换设备或journal重建必须由collector核对device/journal lineage；不自动合并旧游标或冒用旧ACK，重新初始化数据属于显式维护。

<a id="m09-err-002"></a>
**M09-ERR-002 — 容量与写失败。** start 前预留本轮 accepted、最大 final、ended、命令/session metadata、事务/WAL 放大和安全余量；预算不足返回 503，不启动采集。此逻辑预留不等于能控制系统其他进程的磁盘使用，运行中仍必须处理 ENOSPC/EIO、只读卷和提交超期。失败立即封闭新 start、使当前会话沿安全中断路径收尾；不能静默删未 ACK 文本、把未提交事件发给 primary，或阻塞持有 audio/runtime 锁的线程等待磁盘。持久化保证仅覆盖成功提交事件，未提交的尾部通过 interrupted 明确表示。

## 9. 并发、队列和数据所有权

<a id="m09-tm-005"></a>
**M09-TM-005 — 唯一 owner 与无阻塞传播。** 一个 RuntimeBridge/dispatcher 消费现有 destructive 结果接口。会话管理、journal writer、网络 I/O 分别持有各自状态；M4 stream 仍归原 owner。M4 回调只移动/复制有界不可变结果并唤醒，不能等待 socket、SQLite 或 LLM。socket/文件 I/O 不持有 runtime/session 锁；控制/结果锁只保护短状态更新，不跨 join/wait。存储 writer 可阻塞在自己的同步提交，但 watchdog 和安全停止控制不依赖该 writer 返回。锁顺序和跨线程取消在实现任务中形成一页表，经独立 race 测试确认。

| 资源 | 所有者与内容 | 满／慢消费者策略 |
|---|---|---|
| M1/M2/M4 既有音频队列 | 沿用原模块 | 不增加第二个音频队列掩盖处理不过来；保持 discontinuity 语义 |
| dispatcher terminal mailbox | M9.S04，保留当前会话 final/中断/终止证据 | 每个允许终态组合预留槽位；不与 partial 抢容量；违反上限是显式内部错误 |
| latest_partial | 一个活动 segment 的最新不可变文本 | 覆盖旧版并计数；限频；不积累历史 |
| control queue | M9.S02，start/stop/abort | 有界；为 stop/abort 预留槽；过载 start 返回429/503 |
| journal writer queue | M9.S05，可靠事务请求 | 有界且本轮终态预留；写超期触发服务FAULT，不在 M4 回调等待 |
| primary sender | M9.S06，cursor+有界读批次 | 网络慢时暂停读 journal；磁盘保留，RAM 不继续堆积 |
| observer sender | 每连接独立 | partial/status 可合并；可靠事件若无法入队则断开该 observer，不能丢一半后伪装完整 |
| 日志／metrics | M9.S07 | 限频、计数；默认不打印全文转录/凭证；日志关闭不改变协议 |

读取 stdout 的原型必须持续 drain 独立 pipe，异常退出和 stderr 单独处理，不能在读一行后同步调用 HTTP/LLM。生产模式需要可识别的 EOF 与子进程退出状态；解析错误、截断 JSONL 或 pipe 错误不生成正常 final。

<a id="m09-num-001"></a>
**M09-NUM-001 — 有界内存和长度。** 分别限制原始 UTF-8 文本 bytes、序列化 event bytes、HTTP body bytes、连接数、每连接队列 bytes/entries、日志和 journal 批次。文本转义后可能增长，序列化必须按最终字节数复核，不能只检查字数。超长 partial 可停止更新并报告 TEXT_LIMIT；若真实 final 超上限，受控结束并记录 `TEXT_LIMIT_EXCEEDED`，不得截断后仍标正常 final。session 输入时长和实际模型输出共同用于容量验证，不假设整段 partial 一直是固定长度。

应用内存估算至少为：`M_app = M_service_base + M_codec + M_terminal_reserved + M_latest_partial + M_journal_cache + sum(M_client_queue) + M_commands + M_metrics + M_thread_stacks`。它不包含且不能替代模型/ORT、M2 音频队列、M5 DMA/CMA 的既有账本。用实际 RSS/PSS/allocator 高水位校验，禁止从板上 1 GB 标称容量直接推可用预算。

## 10. 配置、依赖与部署

<a id="m09-if-010"></a>
**M09-IF-010 — 配置快照。** `configs/application/` 的服务配置独立于 M3 模型/硬件 implementation_profile，只引用既有 bundle/profile/hash，不复制硬件常量。schema_version、网络库/SQLite 版本、服务 build、RuntimeBridge 版本及配置 SHA-256 写入报告和 status。配置只允许本地部署时修改；一次会话使用不可变快照，v1 不做运行中 reload。非法配置启动失败，不能静默换默认值绕过。

下表中 P 为可直接用于 host 原型的 Proposed 默认值，F 为本版固定行为，TBD 为真实平台必须取证；P 值允许在预先冻结的测试 profile 中调整，不代表量产/实板验收阈值。

| 参数 | 状态／初始值 | 范围、取证与生效 |
|---|---|---|
| active_sessions / primary_count | F：1 / 1 | 编译/配置校验；不接受更大值 |
| protocol / api_prefix | F：HTTP/1.1 + RFC6455 / `/api/v1` | 首版不同时增加 MQTT/gRPC/裸 UDP |
| bind_address / port | P：127.0.0.1 / 8080 | LAN 部署显式填板端地址，核对端口冲突；不假设 eth0 名称 |
| max_ws_clients / max_http_inflight | P：4 / 8 | 含 primary；超限有界拒绝 |
| max_request_bytes | P：16 KiB | 全部 JSON body、header 和 URI 也分别有库级上限 |
| max_text_utf8_bytes / max_event_bytes | P：16 KiB / 128 KiB | 按最坏 JSON 转义验证；不得超过声明的 schema/实现上限 |
| observer_queue_bytes / primary_batch_bytes | P：256 KiB / 256 KiB | 同时限定entries；每批最多16条，单事件也必须可容纳 |
| partial_rate_hz / status_rate_hz | P：5 / 1 | 合并快照；不影响 final；实际发送节流按单调时钟 |
| command_records_per_epoch | P：4096 | active stop/abort 至少保留两个槽；元数据/旧epoch另有总容量 |
| journal_logical_budget | P：64 MiB | 只作 host 原型；target根据断网窗口、DB/WAL/文件系统实际量取证 |
| max_input_ms / allowed_window_samples | TBD：来自实际 source profile | host fixture 固定具体值；真实 MIC 必须匹配已验有限窗口；持续采集不属于本版 |
| start_timeout / drain_timeout / recovery_budget | TBD：M4/M5 实测上界和设备能力 | 实板运行前冻结；host fault profile可定义虚拟期限；超期不强行释放 DMA |
| request_accept_timeout | P：2000 ms | 客户端仍通过 request_id 查询已接受意图；不是采集启动期限 |
| subscribe_timeout / ping_interval / pong_timeout | P：5 s / 10 s / 30 s | 断连不终止会话；重连 0.5 s→1 s→2 s，上限10 s，带有界抖动 |
| primary_consumer_id / roles | F：显式绑定 | 认证配置持久化；替换走维护流程 |
| data_dir / disk_reserve / DB cache | TBD：板上可写持久卷与容量 | preflight检查、写失败和目标存储恢复测试后冻结 |
| service_init / service_uid / device_access | TBD：实际 rootfs、驱动权限 | systemd或现有init按实际选择；不假设某个服务管理器已存在 |
| application memory / CPU / latency gate | TBD：§12配对测量 | 开始正式验收前冻结，不能看结果后放宽 |

<a id="m09-fr-006"></a>
**M09-FR-006 — 部署和权限。** 板端沿用 C/C++ 与目标 ARMv7 ABI。采用已有维护的 HTTP/WS/JSON 库，P8-001 选择、固定版本/许可证并验证 ARM32 构建；不能为本任务自行实现 TCP 或 HTTP parser。SQLite 固定同样记录。开发时可部署单独应用包，稳定后纳入现有 PetaLinux 构建。应用数据目录与二进制分离，升级不清空 journal；未知新 schema 拒绝降级启动，migration 必须有备份/事务与验证。开机启动只恢复服务，不自动打开麦克风或续跑旧会话。一个实例锁覆盖同一硬件和 data_dir，第二实例失败退出。

<a id="m09-err-003"></a>
**M09-ERR-003 — 对外暴露边界。** controller/primary/observer 使用各自可配置身份与 Bearer token，角色由服务端配置绑定，不能信任请求中的 role。凭证使用权限受限的本地文件，不进 Git、命令行 URL 或日志。v1 不开放任意路径、模型下载、寄存器读写或 shell 命令。默认仅 loopback；隔离实验局域网可在明确 `allow_insecure_lab=true` 的 profile 中用 HTTP/WS，记录此边界；其它部署使用 TLS 终结/受保护网络并核对身份传递，不能把 plaintext token 方案当公网部署。浏览器端按文本渲染转录，不把模型/识别输出作为 HTML、shell 或控制指令。未知来源的网络数据不改变本地 allowlist。这里是功能接口的部署条件，不是另立全仓安全审计任务。

Linux 网口尚未就绪时，由平台任务核对板上 GEM/PHY、MIO/EMIO、驱动和设备树；修改应用协议本身不要求修改硬件描述。Ethernet 转 USB 虚拟网卡仍可复用 IP 协议，但必须验证目标端口的 Device/OTG 与驱动；UART/SPI 使用新的传输适配，不把它们假装成现成 HTTP。

## 11. 外部接收者与总结任务合同

<a id="m09-if-011"></a>
**M09-IF-011 — 接收端持久化。** 外部接收者按可靠事件去重键建立唯一约束，在一个本地事务中保存所有已接收连续事件、更新 highest_contiguous_seq，再发送 ACK；丢失 ACK 后重放产生相同状态。同键不同内容是协议/存储错误，停止推进游标并报告，不能覆盖旧文。连接中断/进程重启重新载入持久游标；未知可靠事件类型不跳过，不允许 ACK 跨过缺口。partial 单独作为临时展示快照，不阻止可靠记录落盘。

<a id="m09-fr-007"></a>
**M09-FR-007 — 总结独立执行。** 收到 completed ended 且该 session 的 final 已保存后，外部在本地持久队列创建总结任务；输入来自 final 原文，记录 `(device_id,journal_id,session_id,final_seq,source_text_hash,summary_profile_hash)` 为稳定 job key。保存文本与创建待执行任务应为同一事务或可重建 outbox，避免崩溃后永久漏总结；ACK 不等待模型。空 final 标 `SKIPPED_EMPTY`；ABORTED/INTERRUPTED/FAILED 默认不自动生成正式总结。总结任务使用 QUEUED/RUNNING/SUCCEEDED/FAILED，可重试，重试不重复创建任务；远端推理调用是否重复另由调用方幂等能力决定，不宣称网络 exactly-once。

总结结果保存模型/提示词版本、覆盖 final_seq、输入hash、输出、起止时间和错误。模型不可用、慢响应或返回不合法业务结构只影响总结状态，不改变 ASR session 或文本 ACK。M9 首版只要求 reference collector+summary stub 能证明这个合同，PC 完整 UI、模型选择和另一块 Zynq 的模型部署独立排期；用真模型做演示时记录其配置，不能把 stub PASS 写成大模型功能已上线。

上位机展示至少包括：设备/网络、会话状态、selected stop policy、最新字幕、最终文本、已交付进度、总结状态和首错。浏览器关闭只取消订阅；重新打开从后台当前状态恢复。外部协议可复用到 PC/第二块 Zynq，但后者的内存、模型容量和推理吞吐需要独立证据。

## 12. 性能口径与资源验收

<a id="m09-num-002"></a>
**M09-NUM-002 — 增量开销与时基。** 测量同一 bundle、音频输入、mode、ORT线程、板/镜像下，M9 关闭、M9 运行但无订阅、primary+observer 正常、primary 断网四组。先固定负载/阈值再执行。报告原始样本数、warm-up、次数、持续时间、p50/p95/max 或明确样本不足；不把本机与 PC 的 monotonic 时间直接相减。跨机器单向时延需要同步误差证据，否则只报告各端本地处理区间、RTT 或时延上界。

| 指标 | 精确定义与要求 |
|---|---|
| control_accept_ms | 服务完成收到合法请求→意图持久化并发出202；与真实Ready/停止完成分别计时 |
| start_ready_ms | 持久接受start→RuntimeBridge Ready；长模型加载不能混入网络延迟 |
| stop_drain_ms | 接受stop→健康final/ended事务；同时报告等待有限窗口自然完成、音频排空、解码和资源清理各段 |
| result_commit_ms | M4结果可取→M9 final事务提交；记录本机origin boot/time和队列时延 |
| delivery_ack_ms | 同boot_id内本地可靠提交→板端收到有效ACK；含网络及PC持久化，不含LLM；跨重启无可校准时记unavailable，不相减两个boot的monotonic |
| live_backlog / RTF | 继承现有Benchmark定义；报告音频样本积压和丢样；网络展示及时不等于ASR实时 |
| memory/storage | 应用峰值RSS、队列高水位、DB/WAL与未ACK bytes、M5/CMA独立账本、线程/FD数 |
| resilience | 重连次数、补传/去重数、partial合并、observer断开、journal失败和所有错误终态 |

功能硬判据 F：active≤1；正常EOF final恰一次；可靠seq无洞/重放内容一致；错误不造正常final；无静默音频缺口；队列/文本/连接有界；已成功提交事件在声明故障模型内恢复；新会话不复用未隔离资源。D：spool需求按实际事件率、最大消息、允许离线窗口和事务放大推导。M：新增CPU/RSS、RTF变化、实际延迟/停止上界和长期稳定性待测。

既有 P1-004 离线 CPU_ONLY 的 RTF 不作为新服务达标证据；输入超过处理能力时明确有限窗口/积压边界，不能因为录音以实时速度进行就声称实时推理。M9 测试不修改现有 CMA 64 KiB 判据，相关 [Issue #1](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/1)继续按原要求跟踪。

## 13. 独立验证与验收合同

本节是未来测试的执行合同；没有已存在的 runner 或 PASS。验证 agent 先根据条款建立独立 FSM、事件/存储账本和固定语音 Golden，再看实现输出。竞态使用 barrier/fault hook 控制，不凭 sleep “碰巧没发生”。模拟/host、QEMU ARM32、目标用户态、真实 MIC+DMA、完整 HYBRID 分别报告。

| Test ID | 输入、步骤与故障点 | 独立 oracle／通过条件 | 层级与主要需求 |
|---|---|---|---|
| T-APP-01 | 合法消息与 UTF-8中文/空文/控制字符；重复key、畸形JSON、uint64临界/非法前导零、未知major/type、恰好上限/超1byte、分片WS超限 | 固定schema fixture；按字节和类型判定；无精度损失、溢出、截断或未授权副作用 | Host+ARM；IF002/003/004、NUM001 |
| T-APP-02 | 两个并发start；同键同参/异参；HTTP响应丢失后重试；重启后查意图；旧epoch键回收后再提交；命令表将满时stop | 独立命令账本；active最多1；副作用计数恰一次；迟到旧键不执行；保留停止槽 | Host；FR002、IF005、TM001 |
| T-APP-03 | p1→p2→同文本→空partial→final；两个sink；旧epoch迟到；正常空EOF；畸形/截断JSONL | 仅一个结果消费入口；observer/primary分发各自正确；partial替换不拼接；真实final恰一次；空流一次空final；坏输入无正常final | Host+真实M4 replay；IF001、FR003/004 |
| T-APP-04 | queued audio时stop；有限MIC策略stop_pending；验证selected window≤max_input_ms；abort后采集自然收尾；EOF前后/空输入停止 | 独立样本前缀账本+M4锁定文本；先健康EOF再final；source停止、DMA停写和owner退出均单独有证据；未证不启动新流 | Host→Board；TM001/002/004、IF001 |
| T-APP-05 | 用barrier安排abort先于M4发布、发布先于abort、final产生但cleanup未完、超期与正常完成竞争 | 独立序列模型；尊重M4发布决定点；无旧流final冒充；仅健康最终事务发completed；超期未释放DMA | Host+相关M4/M5层级；TM003/004/005、FR004 |
| T-APP-06 | 在意图提交前后、RuntimeStart前后、final事务中间、提交后发网前、ACK提交前后强制退出；提交超时后旧writer刚好落盘再通知；重启回读；损坏DB/错schema | 数据库重开后仅完整事务；UNKNOWN先隔离writer并回读，不竞写第二终态；已提交结果原样恢复；未终结session记录interrupted而非伪final；旧资源未隔离时FAULT | Host/ARM进程故障；FR005、ERR001/004、IF009；物理断电单列 |
| T-APP-07 | replay期间追加新会话；跨多个断线期间完整会话；H边界；ACK丢失；板ACK=4/PC保存7/H=7；伪造cursor>ACK；old/expired/future/journal错游标；重读时并发GC | 接收DB与源journal逐seq/内容比较；有效base=min(cursor,ACK)；无漏/乱序；重复可去重；空闲系统也能推进ACK7；历史缺失明确失败 | Host网络→Board；IF006/007/008/009 |
| T-APP-08 | primary连接替换，旧lease延迟ACK；observer冒充primary；slow observer及stalled primary；连续分片消息 | 旧lease ACK无效；observer无法回收记录；慢observer仅自身断开；主RAM有界，可靠数据仍在journal；连接数/bytes不越界 | Host/ARM；IF008、TM005、NUM001、ERR003 |
| T-APP-09 | 预留不足start、seq距最大值仅剩0/1/2/3槽、active期间EIO/ENOSPC/read-only、journal writer卡住、DB/WAL增长、max text超1byte、日志队列满 | 不足三seq槽拒绝start，已接受必有终态空间；UNKNOWN不假装回滚；已有线程可报告FAULT并请求安全收尾；未ACK不删、final不截断；内存/队列不无界增长 | Host故障注入+目标存储；ERR002/004、NUM001、FR005 |
| T-APP-10 | collector落盘前/后ACK前崩溃；重放去重；同键异文；LLM延迟/失败/重试；保存ended到建任务之间崩溃；关闭再开UI | 外部DB唯一键+outbox；连续游标无洞；ACK严格晚于持久提交；恢复后最终有一条有效job；summary慢不阻塞接收；空/中断会话不误总结 | 独立PC参考+stub；IF011、FR007 |
| T-APP-11 | 实际ARM32依赖构建/启动，双实例、已有数据升级/降级、服务重启、网络掉线、源busy；断开GUI | sysroot/ABI manifest、进程/FD清单和数据库oracle；无自动录音；双实例不争硬件；恢复/迁移按版本合同；QEMU结果不能替代板 | ARM32真实rootfs；FR006、IF010、ERR001 |
| T-APP-12 | 真实有限MIC，start→partial→stop自然窗口结束→final→ended→PC持久ACK→summary stub；在final前后拔网恢复；CPU_ONLY/已具证的HYBRID分别执行 | 板端归档音频按同bundle/mode replay的锁定文本或独立既有reference；样本索引、一次final、实际停止策略、PC落盘seq一致；报告已有Issues限制 | Board+独立PC；FR001/002/004、TM002、IF007/011 |
| T-APP-13 | §12四组配对负载；预冻结时长/轮数；反复启停与receiver outage，跨journal回收、命令epoch轮换 | 完整原始时间/资源账本；阈值预冻结；无单调泄漏/超预算、无静默丢样、无死锁；RTF/网络/LLM分开；未达阈值如实FAIL | Board性能/长稳；NUM001/002、TM004/005、IF009/010 |
| T-APP-14 | 无token/错误role、未列source/mode/path、HTML样式转录、巨大header、未知配置、schema migration失败 | allowlist/schema和预定义响应；拒绝无副作用；不执行转录内容；无token/全文默认日志泄漏；迁移失败保留原记录 | Host→目标部署；IF004/005/010、ERR003、FR006 |
| T-APP-15 | 网络服务开/关复跑受影响的M4文件/JSONL/空EOF/reset；目标模式对照；无设备时CPU_ONLY运行 | 固定原始语音golden、M4事件计数与资源账本；现有接口仍兼容；CPU_ONLY不新增PL访问；仅声明实际执行的层级 | Host/ARM/适用Board；FR001、IF001、FR003/004、FR008 |

表中 `IFxxx/FRxxx/TMxxx/NUMxxx/ERRxxx` 均省略同一前缀 `M09-`，不是新别名；需求追踪表保留完整 canonical ID。所有测试初态 NOT_RUN。已有 M4 测试、T-E2E-02、T-DMA-03/04 的失败与未覆盖项不得通过 M9 PASS 清除。

每个 run 必须交付 `summary.md`、`manifest.json` 与原始路径；manifest 记录 source commit/patch hash、spec hash、API/schema/profile、build/dependencies、board/kernel/driver/bundle、source/audio hash、primary身份（无secret）、所执行test及环境、输入操作序列、fault point、退出码、oracle版本和结果。需保留可靠事件账本、客户端去重结果、请求/outcome、队列高水位、存储快照或校验hash、设备清理状态。未实现runner写计划路径，禁止在报告填造命令/结果。

### 13.1 应用门槛与原项目 Gate 分离

| Gate | 进入／通过要求 | 能声明的范围 |
|---|---|---|
| APP-G0 | 本合同评审；P8-001 固定库/协议fixture/host参数与真实平台缺口 | 可并行开发与独立验证；不代表应用已实现 |
| APP-G1 | T-APP-01～10、14、15 的受影响 host 层级通过，crash/ACK窗口全覆盖 | host 协议与参考接收链路成立 |
| APP-G2 | T-APP-11 + T-APP-12 的明确有限实板profile通过；接口能力与Issue限制一致 | 该配置的有限会话网络闭环；不承诺连续MIC/即时停采 |
| APP-G3 | T-APP-13和所有适用故障/资源/部署项通过，原相关阻塞已解决或明确限制在不受影响的profile | 该冻结配置可交付；原G0～G5及加速目标仍独立 |

未完成即时硬件stop不阻塞host网络开发，但阻塞 `cutoff_at_verified_boundary` 能力声明。未证明持续SG不阻塞有限窗口应用，但阻塞持续录音产品声明。不能为通过APP-G2把某个真实场景改成mock仍使用同一标签。

## 14. Agent 执行计划与交接包

P8 是本次新增的上层应用工作包，M9 为新增功能模块；保留 M1–M8、P0–P7、G0–G5 的原意与任务状态。下列任务都是 NOT_STARTED，写完本文不等于完成P8-001的平台冻结。

| Task | 可写范围／主要输出 | 直接依赖 | 最小验收／交接 |
|---|---|---|---|
| P8-001 | 本规格后续受控修订、`docs/spec/schemas/application_v1/`、`configs/application/`、依赖manifest；固定真实source能力、网络库/SQLite/ABI和host验收profile | 当前spec、M4/M5来源、平台审计；架构评审 | APP-G0；JSON fixture可独立校验；真实数值TBD有取证人角色/Issue/影响，不编造部署完成 |
| P8-002 | M9.S02/S03，session_manager/runtime_bridge；mock控制和事件接口 | P8-001；M4.S06/S07接口 | T-APP-02～05；控制队列/锁顺序、真实stop缺口与共享文件变更由对应owner接收 |
| P8-003 | M9.S04/S05，codec/dispatcher/journal/ACK/恢复；持久存储单元 | P8-001；可使用P8-002事件mock | T-APP-01/03/06/09；命令副作用前提交，final+ended事务、资源账本 |
| P8-004 | M9.S06，HTTP/WS/角色/游标；新服务自身构建入口 | P8-002/003冻结的公共私有接口 | T-APP-01/02/07/08/14；丢ACK空闲尾部与replay/live边界必须通过 |
| P8-005 | 独立reference collector、summary stub/outbox和上位机协议说明；不修改板端实现来适配测试 | P8-001 wire contract；P8-004可用或独立fake server | T-APP-10；client进程崩溃、去重、UI断开与模型慢响应证据 |
| P8-006 | M9.S01/S07、ARM32应用包、service/init配置、部署/回退说明；与M4/M1/M2/M5 owner联合接真实源 | P8-002～005 host通过；真实source/profile和runtime bundle已具相应证据 | T-APP-11/15；二进制/依赖/权限/持久卷身份，健康停止能力声明准确 |
| P8-007 | 真实板+PC测试入口、event/audio oracle报告；必要的局部集成修正各owner处理 | P8-006；P6相关有限录音证据与板资源占用许可 | T-APP-12；APP-G2，断网恢复与最终文本逐项核对 |
| P8-008 | 资源/故障/长稳配置、报告和需求追踪更新；release manifest | APP-G2；预冻结§12阈值与清理/持久化能力 | T-APP-13及遗漏故障场景；APP-G3，已知问题逐条引用而非改旧验收门槛 |

并行建议：P8-002 与 P8-003 仅在已冻结内部类型/事件后并行；P8-005 独立判据可提前准备。共享Spec/schema/构建清单只由主整合者写入。按仓库[开发约定](../../AGENTS.md)和主计划§14–15分离实现与验证，涉及新行为由架构角色评审；不得让功能agent按实现输出重写oracle。

### 14.1 开发 agent 领取任务模板

```text
任务：P8-00x / M9.Sxx，目标和本次有限范围
基线：实际commit + 本spec v0.1/hash + API/schema/profile/hash
首读：本spec相关章节、M4.S06/S07、公共接口身份/停止条款
允许改：精确源文件/测试/配置；共享M4/音频/驱动改动需对应owner协作
输入：已有证据与独立oracle；实际source/mode/bundle/stop_policy
验收：具体T-APP编号、host/ARM/board层级、预先固定负载与阈值
已知问题：#1 CMA、#2 HP1即时停止、#3 HP0恢复、#4持续采集的适用范围
禁止推断：HTTP202≠运行完成，send≠ACK，close≠DMA停写，partial≠final
交付：代码/配置、复跑命令、report+manifest、NOT_RUN/FAIL、清理状态、下一依赖
```

首个实际编码任务应是 P8-001 后的 host RuntimeBridge/session+journal 原型。先以固定结果源证明生命周期和持久事件，再接网口、现有JSONL和真实MIC；不在网络任务中顺带重写现有音频/DMA/模型路径。

## 15. 平台取证、已知问题与后续扩展

### 15.1 需要测量的参数，不留行为歧义

| 取证项 | 责任／获得方法 | 阻塞的具体声明 |
|---|---|---|
| 实际GEM/PHY、地址、网络接口和RootFS依赖 | P8-001平台；板配置、驱动/连接测试 | 板上网络就绪；不阻塞host协议 |
| 真实MIC有限窗口、正常截止/abort策略 | M1/M2/M4/M5 + P8-006；复用具版本证据并增加stop输入测试 | 实板能力声明，尤其即时停止 |
| 服务额外RSS、栈、队列、DB缓存与文件系统余量 | P8-006/008；§12配对账本与故障注入 | APP-G2/3的具体负载和离线窗口 |
| source输入时长、ASR启动/drain/恢复上界 | M4/M5 + P8；来源profile与受控测量 | deadline配置；不允许以猜测上界强杀 |
| 持久卷同步和目标介质恢复 | P8-006/008；事务故障、进程重启；需要时单列断电实验 | 所声称的故障模型，不混同process和power loss |
| HTTP/WS库版本与ARM32兼容、init方式 | P8-001/006；目标构建和rootfs核对 | 目标包可运行；不改变已定API语义 |

这些是实现准入/性能参数；本合同中的seq作用域、ACK、状态、丢弃与停止行为已经明确，agent不能再次任意选择。实现时发现缺陷或尚无充分缓解的风险，按仓库约定查重后登记Issue，并链接任务/需求/test/证据，不仅写在聊天中。

当前直接相关的已登记问题：[#1 CMA](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/1)、[#2 HP1实麦即时停止](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/2)、[#3 HP0在途恢复](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/3)、[#4持续实麦/SG复用](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/4)。本文不给它们改状态，也不以应用层超时绕过底层恢复要求。

<a id="m09-fr-008"></a>
**M09-FR-008 — 后续版本与兼容性。** `continuous_segments_v2` 另行冻结：端点判据、未消费音频保留、segment样本区间、M4状态转换、final不可变/更正事件、持续采集资源证明及增量总结覆盖范围。v0.1的segment_id=1和EOF-only final保持不变；不得悄悄每N秒reset、按标点提交或将partial快照伪装成final。新major、消息不兼容改动、持久格式变化先修改合同/迁移/fixtures/客户端；新增可选信息保持旧读者可工作。USB/UART/SPI和第二块Zynq只扩展适配/部署，保持文本身份和确认语义，不能把具备网络接收能力当作模型推理性能证据。

## 16. 参考依据与版本记录

应用协议字段、队列默认值、任务划分和FSM是本项目设计决定；以下资料用于机制核对，不证明本项目已经部署成功。

- [AMD Zynq-7000 UG585：GEM](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Gigabit-Ethernet-Controllers-Two)、[GEM DMA](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/DMA-Block)。
- [AMD Linux MACB driver](https://xilinx-wiki.atlassian.net/wiki/spaces/A/pages/18841740/Macb+Driver)：现有Linux GEM驱动、设备树/PHY边界。
- [RFC 6455](https://www.rfc-editor.org/rfc/rfc6455.html)、[RFC 9293](https://www.rfc-editor.org/rfc/rfc9293.html)、[Linux send(2)](https://man7.org/linux/man-pages/man2/send.2.html)：WebSocket/TCP机制与发送返回值；应用持久确认由本文另定。
- [SQLite WAL](https://www.sqlite.org/wal.html)、[SQLite synchronous](https://www.sqlite.org/pragma.html#pragma_synchronous)：事务/同步及checkpoint依据；实际构建和介质仍需取证。
- [PetaLinux 2025.2 自定义应用](https://docs.amd.com/r/2025.2-English/ug1144-petalinux-tools-reference-guide/Creating-and-Adding-Custom-Applications)、[Linux USB Gadget](https://www.kernel.org/doc/html/latest/usb/gadget_configfs.html)：应用打包与可选连接机制。

v0.1（2026-11-26）：新增M9/P8应用层合同；采用有限会话、Linux用户态服务、HTTP+WS、设备级持久journal、单primary与事务ACK；基于现有M4结果接口和HP1停止限制定义真实集成门槛。本次不改变原模型、M1–M8行为或任何实测验收结果。
