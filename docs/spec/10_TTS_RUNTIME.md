# M10 — 中文 TTS Runtime 规格

> v0.1 · 2026-11-27  
> 状态：Proposed；本文需求均未实现，验证状态 **NOT_RUN**。  
> 架构基线：GitHub 基准 `f85812f81337460b5f8e29cd6d286bb9e441e294`。  
> 实测模型、资产 revision/hash、目标机时延与内存均未取得，不能据此宣称可部署或满足实时性。

导航：[M9 串口应用](09A_PS_SERIAL_PROTOTYPE.md) · [M9 控制规格](09B_SPEECH_MODE_CONTROL.md) · [音频播放](11_AUDIO_PLAYBACK.md) · [总体设计](../OVERALL_DESIGN.md) · [测试计划](../verification/TEST_PLAN.md) · [TTS 实施计划](../TTS_DEVELOPMENT_PLAN.md)

## 1. 范围与职责

M10 将受信任应用层提供的中文 UTF-8 文本转换成有界、单声道、有限幅度的 float PCM。负责模型/前端准备、短句生成、返回音频的所有权和本地生成生命周期；调用者再将完整片段交给 M11 播放。M10 不控制音频设备、DMA、I²S、ASR stream、M9 会话协议或外部网络。

模型推理沿用 sherpa-onnx v1.12.40 与 ONNX Runtime 1.24.4 C/C++ CPU Execution Provider。ASR 的 Zipformer 与既有图、权重、子图、Fbank 和 M4/M5 边界保持原样。TTS 的统一候选接口为 VITS；模型只从本地冻结资产目录加载，不允许 wire 请求指定路径、下载 URL 或任意 speaker/model 参数。

跨模块音频对象的唯一逻辑类型在本规格定义为 `OwnedAudioBlock`；M11 播放规格只引用该类型，不得复制定义。M10 生命周期静止事件名为 `MODEL_QUIESCENT`；M11 的输出静止事件名为 `OUTPUT_QUIESCENT`，二者不得混用。库构建、资产冻结、ARM32 ABI、许可和目标运行仍待对应任务取证。 下文双静止/切换条件统一按 09B 第 4 节解释：每个 owner 必须提供真实 QUIESCENT，或由 M9 原子证明该请求从未授权启动；已授予动作后不得以超时或空队列冒充 NOT_STARTED。

未来代码建议路径：`ps/app/tts/{tts_engine,tts_frontend,tts_worker}.h/.cc`；准备脚本 `scripts/model_preparation/freeze_tts_sources.py`、测量脚本 `scripts/benchmark/benchmark_tts.py`，测试目录 `tests/ps_only/tts/`。这些是规划路径，不应为此规格创建空实现。

## 2. 架构、依赖与来源

| 单元 | 所有者与职责 | 输入 / 输出 | 状态 |
|---|---|---|---|
| `TtsProfile` | M10 初始化时只读；固定模型文件、frontend 资源、采样率、默认 speaker、线程及限值 | 冻结 manifest → profile | Proposed；需 P9-T01/T02 |
| `TtsFrontend` | M10.S02；UTF-8/长度/规范化/读音策略与 token 预检 | 完整文本 → 有序 bounded segment 序列 | Proposed；具体前端随模型冻结 |
| `TtsEngine` | M10.S03；同一 TTS owner 独占 sherpa offline VITS 会话 | 一个 TtsSegment → 独立生成音频 | Proposed C++ 逻辑接口 |
| `TtsWorker` | M10.S04；唯一 owner 执行 prepare/Generate/析构，处理控制请求 | 一个活动请求 + 顺序 segment handoff → 完成/错误事件 | Proposed；控制请求由 M9 投递 |
| PCM / telemetry | M10.S05；有界已生成音频与计量 | `OwnedAudioBlock` → M11 | Proposed；源 PCM 总字节与并存块受限 |
| `SpeechModeController` | M9 唯一全局 CPU 推理 permit 仲裁者 | ASR/TTS 请求互斥授权 | 已定架构；具体 C++ 句柄签名待跨模块对齐 |
| M11 playback | M11 播放 worker 拥有播放队列、已移交源波形及 TX 数据面 | 拥有的 PCM segment → 播放/输出静止事实 | 由 `11_AUDIO_PLAYBACK.md` 定义；不拥有 DMA 设备 |
| M5 / M1 | M5 拥有 DMA 编程与 DMA coherent buffer/lease；M1 audio profile owner 协调共享 codec 配置 | DMA 安全证据 / codec profile | M10/M11 不取得这些所有权 |

冻结资产候选如下。下列公开模型目录仅证明候选资料入口，不等于本地资产已取得、hash 已知、许可已审查或目标机可执行。

| 候选 | 公布特征 | 前置不确定性 |
|---|---|---|
| AISHELL3 VITS low | 30.5 MB；8 kHz；174 个 speaker | sherpa VITS 适配、中文规范化、声音选择、运行时资源待 P9-T01/T02 |
| Piper huayan x_low | 20.6 MB；16 kHz；1 个 voice | piper-phonemize/espeak-ng 构建依赖、词典和多音字质量、ARM32 兼容性待测 |

两者接口统一为 VITS 合成请求，但模型特定前端/资源不得假设相同。P9-T02 在同一板卡、相同运行时版本和冻结负载下实测并选定一个部署候选；另一候选保留实验配置或明确淘汰。禁止将“较小文件”直接解释为更低峰值 RAM 或足够实时。

P9-T01 下载后必须固化来源 URL、revision/commit、每个文件 SHA-256、文件清单、许可和下载/转换工具版本。资产哈希未知时 profile 必须不可部署，禁止填写猜测 hash。TTS 构建开关引入时，核对 sherpa `v1.12.40` 的 `CMakeLists.txt` 中 `espeak-ng-for-piper` / `piper-phonemize` 依赖。ARM32 需单独核验依赖 ABI、交叉构建和实际目标执行，ORT 支持本身不足以证明可用。ORT `allow_spinning` 虽是上游选项，sherpa v1.12.40 `session.cc` 不直接透传；如需该设置，需有独立、可追踪补丁与验证，不得在 profile 中虚报生效。

参考上游接口/实现：[`c-api.h` v1.12.40](https://github.com/k2-fsa/sherpa-onnx/blob/v1.12.40/sherpa-onnx/c-api/c-api.h)、[`offline-tts-vits-impl.h` v1.12.40](https://github.com/k2-fsa/sherpa-onnx/blob/v1.12.40/sherpa-onnx/csrc/offline-tts-vits-impl.h)、[`CMakeLists.txt` v1.12.40](https://github.com/k2-fsa/sherpa-onnx/blob/v1.12.40/CMakeLists.txt)、[AISHELL3 VITS 候选](https://huggingface.co/csukuangfj/icefall-tts-aishell3-vits-low-2024-04-06/tree/main)、[Piper huayan 候选](https://huggingface.co/csukuangfj/vits-piper-zh_CN-huayan-x_low/tree/main)、[Sherpa VITS 模型说明](https://k2-fsa.github.io/sherpa/onnx/tts/pretrained_models/vits.html)。

## 3. 逻辑接口合同（规划，不是现存 API）

以下 C++ 签名表达行为，最终公共类型由集成负责人与 M9/M11 对齐后冻结；不得在此单方面定义共享 ABI。

```cpp
struct TtsRequest {
  std::string request_id;     // opaque ASCII, <=64 bytes, e.g. "tts-1"
  uint64_t generation;
  std::string utf8_text;
};
struct TtsSegment {
  std::string request_id;
  uint64_t generation;
  uint32_t segment_seq;
  std::string utf8_text;      // one frontend-validated segment
};
struct TtsSegmentPlan {
  std::string request_id;
  uint64_t generation;
  uint32_t total_segments;
  std::vector<TtsSegment> segments; // immutable, complete plan before audio work
};
struct OwnedAudioBlock {      // M10 权威定义；M11 只引用此类型
  std::string request_id;
  uint64_t generation;
  uint32_t segment_seq;
  uint32_t native_sample_rate_hz;
  uint32_t num_frames;
  std::vector<float> samples; // mono f32，num_frames 个值，独立拥有
};
struct TtsModePermit;          // M9 持有；覆盖模型准备至模式切出边界
struct TtsInitLease;          // M9 初始化子许可；BOOT 或请求模式许可派生
struct TtsComputeBorrow;       // 当前 TTS 模式内的单次 Generate 使用权
struct TtsResult; // Audio 或带稳定错误码的失败

TtsStatus prepare(const TtsProfile& profile, const TtsInitLease&);
TtsStatus build_plan(const TtsRequest&, TtsSegmentPlan* out);
TtsStatus synthesize_one(const TtsSegment&, const TtsComputeBorrow&, TtsResult* out);
void post_control_request(TtsControlRequest); // Submit(TtsRequest)/cancel/prepare/shutdown; non-blocking
TtsStatus await_quiescent(Deadline deadline); // external lifecycle observer
```

`TtsRequest` 表示 M9 已受理的完整文本请求；`TtsFrontend` 先对整请求做 UTF-8/scalar/规范化检查并生成完整、不可变的 `TtsSegmentPlan`，记录 `request_id`、`generation` 与 `total_segments`，再允许任何 PCM 生成或硬件提交。全计划交给 M9/adapter，M9/adapter 按计划把请求与所有 segment 元数据交 M11。`synthesize_one` 只接受 plan 中一片已验证 segment；单片上限为 40 scalar/256 token IDs，不能用它代表完整 200-scalar request。计划中的 segment 数无另设上限；完整请求仍受 1024 byte/200 scalar 限值约束。`OwnedAudioBlock` 只携带当前片身份及 PCM，不重复 `total_segments` 等计划元数据。

M9 保存 1 个活动与 1 个待执行完整请求；M10 不独立接收/排队新 request，只处理当前活动 request，内部最多一个尚未生成的 segment handoff。槽位忙时反馈 `BUSY`，请求留在 M9 的既定队列。

模型生命周期由唯一 TTS owner 线程串行执行：模型准备/预热、所有 Generate、销毁均在该线程。其他控制线程只投递控制请求并唤醒 owner，不直接调用上述模型函数或删除 session。`await_quiescent` 是外部观察者等待，不由 owner 自己 join；join 由生命周期协调者执行。取消控制请求必须优先于普通 segment 工作被处理，但不得销毁当前 Run 所用 session。

`MODEL_QUIESCENT` 是请求级事件：正常路径仅在最后一个 segment 已成功移交，或取消/失败已封闭新工作，且无在途 Run、callback 或 M10 临时借用时发出。请求中间片段暂时没有在途 Run 不构成请求级静止。已经转交的 `OwnedAudioBlock` 由 M11 持有，不阻止模型静止；M11 播放阻塞不得妨碍 M10 处理取消或完成当前 Run 后发静止事件。`OUTPUT_QUIESCENT` 是 M11/M5 的另一独立事实，不由 M10 发出。

BOOT 时没有活动 TTS request，初始化/预热使用 09B 定义的 TTS 初始化专用生命周期许可（遵守 M09V-TM-001 的 compute_owner 互斥）。初始化许可只在没有设备工作、初始化 owner 已退出其模型借用后归还；不能要求不存在的 `OUTPUT_QUIESCENT` 阻塞启动。未开始的请求由 M9 按 09B 的 `MODEL_NOT_STARTED` 语义给出原子证明：该请求的 start/初始化/执行权从未授予且无该请求资源/借用（静止驻留模型不算本请求已启动）；一旦发生该请求 owner 的 grant 或资源创建，M9 必须等待真实 owner 静止确认，超时不能推断 never-started。

| 接口/事件 | 调用者 / 执行者 | 所有权、并发与结果 |
|---|---|---|
| 完整 `TtsRequest` / `TtsSegmentPlan` | M9 → M10 owner；plan 回送 M9/adapter → M11 | plan 先完整预检，绑定 request/generation/total_segments；M9 管活动/待执行槽与终态容量 |
| `prepare` / warmup / destroy | M10 owner thread | BOOT 可持初始化专用生命周期许可；无设备工作且 owner 退出借用后归还，不等待不存在的输出静止 |
| `synthesize_one(TtsSegment)` | M10 owner thread | 有效 TTS request 模式许可下短借计算许可；单 Generate 完成/复制后归还短借用 |
| 非末片 segment ACK | M11 → M9/adapter → M10 owner | 确认本片真实发送完成后才允许下一片 Generate；入队成功不算 ACK，M10 不接触 M11 设备 |
| 最后一片移交 | M10 owner → M9/adapter → M11 | 成功移交后由 M9/adapter 立即且仅一次 `finish_input`；不等待最后片发送 ACK，M10 不发 EOF |
| cancel control | M9 → M10 owner | 高优先级无阻塞投递；请求代次失效；不销毁 Run 中资源 |
| segment 发布 | M10 owner → M9/M11 | 当前 request/generation/segment_seq 且未取消才移交独立 PCM 对象 |
| `MODEL_QUIESCENT` / await | M10 owner 发事件 / M9 observer 等待 | 模型静止与输出静止分离；owner 不 self-join |

请求期许可与初始化许可不同：BOOT 中 M9 发初始化专用生命周期许可给唯一 TTS owner；只在无设备工作且 owner 归还初始化借用后释放，不要求输出 drain。一次已受理播报期间，M9 `compute_owner=TTS` 模式许可贯穿该请求，直到 09B 第 4 节的 model_safe 与 output_safe 均确认后才可切换到 ASR。M10 每次 Generate 仅短借 TTS owner 内的推理使用权，Run/复制完成后归还该借用，但 M9 的 `compute_owner` 仍为 TTS，期间 M4 不得 Decode。播放期间无 M10 推理借用，但仍处 TTS 模式，不能启动 ASR。

状态/队列锁仅用于短时读写；等待/接收模式许可、推理、callback、await 和 join 均不持控制锁。`prepare` 和预热只持 M9 发放的 TTS 初始化子许可执行（由 BOOT 生命周期许可或已受理 request 的 TTS 模式许可派生），不能绕过模式仲裁在 ASR 活动态加载或运行。

## 4. 功能与接口需求

每个需求 ID 只在本节定义；实现/测试须按 ID 引用。`Fixed` 描述合同已确定，不代表已经验证。

<a id="m10-fr-001"></a>

**M10-FR-001 — 职责隔离（Fixed）。** 收到应用层一个有效中文文本请求时，M10 只生成 PCM 并交还拥有对象；不得访问/修改 ASR stream、DMA、设备节点、codec 或 M11 播放状态。验收 oracle：运行期依赖/调用轨迹仅包含冻结 profile 的前端、sherpa TTS 和 permit；任何 M5/M4 资源写入均失败。

<a id="m10-if-001"></a>

**M10-IF-001 — 版本化模型 profile（Proposed）。** `prepare` 只接受进程预先配置并校验的本地 profile manifest；manifest 必须绑定 sherpa、ORT、模型文件、前端数据、sample rate、固定 speaker、speed、线程数、边界和文件 SHA-256。缺少任一身份或不匹配即拒绝 READY；绝不从请求参数覆盖。oracle：对每种缺项/错 hash fixture 均观察到稳定初始化错误，无下载/路径回退。

<a id="m10-if-002"></a>

**M10-IF-002 — UTF-8 请求和分段（Proposed）。** 整个请求为合法 UTF-8，最多 1024 编码字节且最多 200 Unicode scalar；空字符串、NUL、控制字符和非法 UTF-8 拒绝。M10 不按 byte 切分。前端将文本规范化/数字展开后，每个 Generate segment 最多 40 Unicode scalar 且最多 256 个该模型实际前端 token/phoneme IDs；超限拒绝或在自然标点/词边界拆分，不切开 UTF-8 scalar、词素或模型要求的读音单元。重写后再次验证；前端无法可靠预检则 BLOCKED，不可绕过限制。oracle：独立 UTF-8/token 计数器验证各限额的联合谓词；200/201 scalar 及每段 40/41 scalar、256/257 IDs 按其余条件成立时测试。合法 UTF-8 的 200 scalar 最多 800 bytes，所以 1024-byte 请求上限是独立早拒绝防线，不构造 1023-byte 且仍满足 200 scalar 的不可能正例；wire 编码字节另测。记录每段文字和 token 数。

<a id="m10-if-003"></a>

**M10-IF-003 — 读音与规范化（TBD-TTS-01）。** Profile 必须声明数字、标点、拉丁缩写、空白、多音字、罕见字及模型 OOV 的确定性策略；禁止悄然删字或改写关键字词。定稿前未知读音策略使部署不可签核。oracle：冻结的人工标注中文样本及 token 轨迹逐条匹配合同策略。

<a id="m10-if-004"></a>

**M10-IF-004 — 采样与音频缓冲（Proposed）。** 输入为 profile 规定的 Unicode 文本；输出采样率为模型原生 rate，不在 M10 重采样；mono f32，`num_frames == samples.size()`，samples 向量连续、值 finite 且位于 `[-1.0, 1.0]`。结果对象独占样本存储。调用者不能引用 sherpa 内部指针。oracle：格式/边界检查及持有结果、销毁 engine 后再读缓冲的生命周期用例。

<a id="m10-if-005"></a>

**M10-IF-005 — sherpa callback 使用（Fixed 上游约束）。** 仅使用 v1.12.40 可用的 `SherpaOnnxCreateOfflineTts`、`SherpaOnnxOfflineTtsGenerateWithConfig`、`SherpaOnnxDestroyOfflineTtsGeneratedAudio` API 家族。callback 在完整句批处理/ONNX Run 后触发；返回 0 可阻止后续批，但不是即时中止，也不能取消正在执行的 Run。callback 的 samples 仅在回调期间有效。oracle：源版本 API 与生命周期检查、取消期间 Run 仍未释放 callback/audio 背后的对象。

<a id="m10-fr-002"></a>

**M10-FR-002 — 短句隔离（Fixed）。** 完整请求经前端切分后，每个 segment 独立调用 Generate；只有该短句完整生成并通过验证后才交 M11 播放，不能依赖 callback 做流式实时输出。较长请求按序交付多个完整短句；若后段失败，只抑制该坏段，M9 以 `ERROR` 和 `partial_played` 如实终结，不能伪称整请求原子回滚。这样避免库内累积无界 `GeneratedAudio`。oracle：多片请求核对 Generate 和输出次序；注入后段失败确认先前合法片不撤回且终态准确。

<a id="m10-fr-003"></a>

**M10-FR-003 — 全局推理互斥（Fixed 架构合同）。** M9 的 `SpeechModeController` 是 ASR/TTS 唯一全局许可所有者。只有在 `compute_owner=TTS` 模式已建立时，M10 才可在每次 Generate 前短借计算使用权；无有效借用、过期代次或取消请求不得进入 ONNX。短借覆盖整段 ORT Run 和结果复制，结束即归还；归还不释放 TTS 模式许可。M9 保持 TTS 模式直至 09B 第 4 节的 model_safe 与 output_safe 均确认，期间 M4 不得 Decode；M4 ASR stream 保持原单一 owner。oracle：双 worker 与播放状态交错轨迹证明任何时刻至多一个推理 Run 且 TTS 模式期间 ASR Decode 数为零。

<a id="m10-if-006"></a>

**M10-IF-006 — 请求与片段身份（Fixed wire v2）。** `request_id` 是不透明 ASCII 字符串，长度 1–64 字节，仅允许 `[A-Za-z0-9_-]`（例如 `tts-1`），由 M9 分配且不复用；`generation:uint64` 在 M9 内部绑定请求；`segment_seq:uint32` 从 0 顺序递增。M10 对完整 `TtsRequest` 生成的片段保留这三个身份字段，`OwnedAudioBlock` 原样携带。generation 失效时旧代未发布结果丢弃。oracle：独立账本核对请求身份及多片顺序；边界、非法字符及重用 ID 被拒绝。

<a id="m10-if-007"></a>

**M10-IF-007 — 取消优先（Fixed）。** 在结果发布线性化点之前请求取消即阻止结果发布；取消与发布竞争时以原子发布/取消状态转换决定唯一赢家。已发布结果之后的取消只影响未发布 segment，不撤销已交付对象。worker 不可在控制线程中销毁正在运行的 session；Run 返回后检查 cancel/generation，再决定丢弃或继续。oracle：以屏障控制两种竞态，各只允许一个合同结果且无 UAF。

<a id="m10-if-008"></a>

**M10-IF-008 — 完整分段计划及逐片 ACK（Fixed V1）。** M10 owner 必须在首次 PCM 生成及任何硬件提交前，将完整 `TtsRequest` 前端化成不可变 `TtsSegmentPlan`；每片预检 UTF-8、scalar、token 限额与读音策略，失败时不开始该请求 Generate/ONNX 执行。预检必须使用固定上游的 frontend-only 路径，对整个计划运行但不调用 ONNX；必要时在上游加可追溯入口补丁。冻结 token/phoneme 结果或可核验摘要，实际 Generate 复用这些结果，或在相同前端版本/配置下重算并在 Run 前验证一致。仅在每次 Generate 内临时 guard 不满足整请求预检。 请求期任何会触发 ONNX Run 的 warmup 也须在全计划预检成功后；创建 session/装载前端本身与 Run 分别计数。BOOT 独立、固定探针的预热属于生命周期准备，负例 oracle 在请求受理点重置/取计数差，不把先前 BOOT 基线计为该非法请求执行。M9/adapter 收到完整计划后交 M11 请求元数据与各片身份。V1 中每个非末片成功移交后，M10 不生成下一片，直到收到 M11 对本片真实发送的 ACK；ACK 由 M11 经 M9/adapter 作为控制事件通知 M10，不能用“入播放队列成功”替代。最后一片成功移交后，M9/adapter 立即且仅一次调用 M11 `finish_input`，不等待最后音频发送 ACK；M10 不直接结束播放器输入。oracle：拒绝计划中任一坏段时零 PCM/硬件副作用；对缺失、迟到和伪造 enqueue-ACK 注入，下一片只能在真实发送 ACK 后生成，finish_input 在末片移交后先于末片发送完成。

<a id="m10-tm-001"></a>

**M10-TM-001 — 初始化许可与播报模式许可（Fixed）。** BOOT 无播报 request 时，M9 按 09B 定义发放初始化专用生命周期许可；M10 owner 在该许可内准备/预热/必要释放模型，只有确认无设备工作且初始化 owner 退出模型借用后才归还初始化许可，不等待 `OUTPUT_QUIESCENT`。已受理播报另由 M9 持 `compute_owner=TTS` 模式许可直到 09B 第 4 节的 model_safe 与 output_safe 均成立。M10 每次 Generate 短借 TTS 计算使用权，结束后归还借用但不释放模式许可；期间 M4 不得 Decode。oracle：BOOT 许可无输出静止也可安全归还；播放期间无 TTS Run，仍无 ASR Decode。

<a id="m10-tm-002"></a>

**M10-TM-002 — 取消、发布、静止优先级（Fixed）。** 请求取消/代次失效在结果发布前胜出时，该 segment 必须丢弃；若发布先完成，则已移交的 `OwnedAudioBlock` 不撤回。M9 对多 segment 请求记录已发布/已播放状态；后段失败只保证坏段未发布，整个请求终态 `ERROR` 与 `partial_played` 由 M9 报告。shutdown 先拒新并取消待处理片段，再等待 Run 返回；无在途 Run/callback/临时音频借用时发 `MODEL_QUIESCENT`，已转交块不阻止静止。oracle：屏障固定两种竞争次序，并在第二段失败时检查前一段播放不可撤回、错误终态如实记录。

<a id="m10-tm-003"></a>

**M10-TM-003 — 请求级静止与未启动证明（Fixed）。** 正常请求仅在最后 segment 已成功移交后，或取消/失败已封闭后续工作，且无在途 Run/callback/临时借用时发出一次请求级 `MODEL_QUIESCENT`；非末片等待 ACK 期间即使暂时无 Run 也不能发该事件。已移交 PCM 不阻止模型静止。若该请求从未向模型 owner 发 start/初始化/执行许可且不存在本请求资源/借用（静止驻留对象除外），M9 可依 09B 原子状态语义生成 `MODEL_NOT_STARTED` 证明；已有 grant 或资源创建后必须等 M10 owner 的真实静止确认，超时不得推断从未启动。oracle：多片 ACK 等待期间不早发静止；逐项注入未 grant、已 grant、资源创建和 Run 中超期，只有前者可得到 MODEL_NOT_STARTED。

<a id="m10-fr-004"></a>

**M10-FR-004 — M9 背压与单 segment handoff（Fixed）。** 新完整请求及最多 1 个 pending 请求只由 M9 接受和保留；M10 同时只服务当前活动请求，内部至多保留一个尚未生成的 segment handoff。M10 忙于其他活动请求或该 handoff 满时不得另建请求队列，应返回/发出 `BUSY`，由 M9 保留 pending 请求并按状态推进。取消使用独立高优先级控制通道，不受 handoff 满影响。oracle：活动、pending、M10 handoff 各满时再提交请求，检查正确拒绝/排队归属、取消可处理且 M10 无额外 pending request。

<a id="m10-num-001"></a>

**M10-NUM-001 — 单段与同时存活 PCM 上限（Proposed 探索上限）。** 单 Generate 源音频最多 10.0 s；最多同时存活 2 个 `OwnedAudioBlock`；所有仍存活源 PCM 合计最多 2 MiB（float32 样本字节数）。这不是整请求段数上限：≤200 scalar 的请求可由前端按自然边界切成 5 段或更多，并按序处理。语速固定 1.0，speaker 固定在 profile。超时长坏段返回 `OUTPUT_LIMIT`，该段不发布；之前已发布/播放的段无法撤回，整请求以 M9 的 `ERROR`/`partial_played` 终结。上限只约束应用拥有的 PCM，不证明 ORT 中间张量或 sherpa 峰值内存受此限；P9-T02 实测峰值 RSS。oracle：多段请求跨越 2 块并发/2 MiB 边界及后段失败，核对只限当前坏段、释放时计数正确、M9 终态准确。

<a id="m10-num-002"></a>

**M10-NUM-002 — 延迟及资源门槛（TBD-TTS-02）。** ARM32 A9 上的初始化、单句/整请求 P50/P95/P99 延迟、峰值 RSS、CPU/线程数、热稳态趋势须用 P9-T02 在已冻结负载实测并预先与产品体验门槛比较；未获得门槛和实测值前标 TBD、不得声称实时或可部署。采样应记录请求长度、模型 hash、环境、N 和计时起止点。oracle：复现报告包含原始每请求数据、profile 和计算方法。

<a id="m10-err-001"></a>

**M10-ERR-001 — 前端输入拒绝。** 非法 UTF-8、空文本、控制字符、请求超字节/scalar/token 限制或不可处理读音须返回明确错误，且不得调用 Generate/ONNX；允许无模型执行的上游前端校验；不截断、清洗后继续或替用户改写。oracle：带计数的调用 mock 验证拒绝均为零 Generate 次数。

<a id="m10-err-002"></a>

**M10-ERR-002 — 资源与模型失败。** 文件缺失、校验失败、模型/前端不兼容、创建 session 失败均使 prepare 失败，状态非 READY；清理部分初始化资源后可诊断重试，不泄漏半构造对象。oracle：逐资源注入故障并统计构造/销毁配对。

<a id="m10-err-003"></a>

**M10-ERR-003 — Run、回调和异常。** Run 返回错误、callback 失败、异常/非有限/超范围样本、duration/sample_rate 不一致或输出超限时，结果是明确失败且部分样本不得发布；日志仅含 request/generation、错误类和可安全诊断信息。oracle：故障注入下无成功 PCM、无残留段进入 M11。

<a id="m10-err-004"></a>

**M10-ERR-004 — 取消、超时与退出。** 等待队列/permit 的工作可及时取消；已进入 ORT Run 的调用只能在 Run 返回后响应取消。shutdown deadline 不是强杀保证；超期时状态保持未静止，session/回调/缓冲维持存活，调用者不得误报 CLOSED。oracle：可控长 Run 与 shutdown deadline 交错，验证超期不释放资源，恢复后完成安全回收。

<a id="m10-err-005"></a>

**M10-ERR-005 — 队列与播放隔离。** segment handoff 满、TTS 模式许可尚不可得、M11 暂停/慢速消费不得使控制线程、ASR 控制路径或 DMA 安全收尾被 M10 锁住。TTS 模式未释放期间不允许 M4 开始 Decode；“控制/安全收尾可前进”不表示 ASR 推理可并行启动。oracle：慢播放/满 handoff/许可等待注入，确认取消与状态观察、资源收尾仍前进且 ASR Decode 计数仍为零。

## 5. 状态、时序与取消

| 状态 | 事件与优先级 | 后态 / 可观察结果 |
|---|---|---|
| UNPREPARED | `prepare` 开始 | PREPARING；拒绝请求 |
| PREPARING | profile/资源全部有效且 engine 创建成功 | READY |
| PREPARING | 任一校验/建构失败 | FAILED；清理完整，返回错误 |
| READY | M9 建立 TTS 活动请求并在安全边界取得模式许可 | PREPARING/ACTIVE；M10 owner 初始化/预热后服务该 request |
| ACTIVE | M9 提交下一个已切分 segment | SEGMENT_PENDING；M10 最多保存一个 handoff |
| SEGMENT_PENDING | cancel 或 generation 失效 | 丢弃待处理片段；不调用 Generate |
| SEGMENT_PENDING | M10 owner 短借 TTS 计算使用权 | GENERATING；唯一 owner 进入 Generate，M9 仍持有 TTS 模式 |
| GENERATING | cancel/generation 更新 | 设 discard 标记；等待当前 Run 返回，不销毁 session |
| GENERATING | Run 成功且仍有效 | COPYING；深拷贝、验证 sample 与限值 |
| COPYING | cancel 先于该 segment publish 线性化 | DROPPED；销毁该片临时对象，不撤回已发布段 |
| COPYING | 校验成功且 publish 先赢 | PUBLISHED；移交拥有音频对象，M11 可开始输出 |
| PUBLISHED，非末片 | 等待 M9/adapter 转来的 M11 实际发送 ACK | WAITING_SEGMENT_ACK；期间不生成下一片、不发请求级 MODEL_QUIESCENT |
| WAITING_SEGMENT_ACK | 收到当前片真实发送 ACK | ACTIVE；M9/adapter 可交付下一已验证 segment |
| PUBLISHED，末片 | 成功移交 | M9/adapter 立即发一次 `finish_input`；不等待末片输出 ACK |
| 当前 request 全片完成/失败/取消关闭新工作 | 无在途 Run/callback/临时借用 | 发一次请求级 `MODEL_QUIESCENT`；M9 另等 09B 定义的 output_safe；单驻留还需完成对应卸载/重载转换 |
| 任意非静止态 | shutdown/cancel control | STOPPING；owner 拒绝新片、取消未开始片段、等待在途 Run 静止 |
| 活动 request 的 STOPPING | owner 无在途 Run/callback/临时借用且已封闭新片 | 发该 request 的 `MODEL_QUIESCENT`；已移交音频可继续由 M11 播放 |
| BOOT 初始化许可归还 | 无活动 request、无设备工作、初始化 owner 退出借用 | 归还 init lease；不发 request 级静止事件，也不等待 `OUTPUT_QUIESCENT` |
| STOPPING | deadline 到期 | 未静止状态；session 仍存活，M9 不得授予 ASR 许可 |

完整 TTS 请求开始时，M9 先取得 TTS 模式许可；BOOT 初始化则使用 M9 定义的初始化专用生命周期许可。M10 每个 segment Generate 再短借计算使用权。当前 Run 不能被控制线程强行中断。取消标志检查点为：owner 取片前、短借用前后、Run 返回后、结果复制完成后及发布线性化点。取消先于某 segment 发布则丢弃该片；先前已发布片不回滚。非末片发布后只等待 M9/adapter 转来的 M11 实际发送 ACK，期间不触碰播放设备；最后一片成功移交后由 M9/adapter 立即调用 `finish_input`，M10 不直接送 EOF。已移交块由 M11 持有，不妨碍请求级 `MODEL_QUIESCENT`。

### 5.1 全句与优化合同

首版每片按 `Generate → 验证/拷贝 → publish → M11` 完成；200 scalar 请求可顺序产生多片。P9-T08 可评估当前片播放期间合成下一片，但需新规格明确 M9 模式许可仍归 TTS、M10 短借计算许可边界、M11 PCM 反压、取消和容量；即使模式许可保持 TTS，ASR 也不能在播放期间启动。是否双 session 常驻由 P9-T02 峰值内存实测决定。

## 6. 内存、数据和参数

| 数据 | 上限/布局 | 所有者与复用 |
|---|---|---|
| 输入 UTF-8 | ≤1024 bytes、≤200 Unicode scalar | 请求对象；入队前验证，结束时释放 |
| 前端 token/phoneme | 每段 ≤256 IDs；ID 宽度随前端实现冻结 | 单 worker 暂存；不得共享修改 |
| callback 样本 | sherpa 回调期间借用 | 仅 callback 栈有效；必须立即复制，不跨回调保存 |
| GeneratedAudio | sherpa 完整句生成对象 | 单次 Generate 临时对象；在深拷贝后通过对应 destroy API 释放 |
| `OwnedAudioBlock.samples` | 每块≤10 s；最多同时存活 2 块且合计≤2 MiB 源样本 | M11 持有已移交块；M10 不以其 PCM 引用阻止模型静止 |
| M9 完整请求槽 | 1 活动 + 1 pending request | M9 是唯一请求队列所有者 |
| M10 segment handoff | 1 个待生成 segment，另有至多 1 个正在处理 segment | M10 owner；满时 BUSY，不私存后续 request |
| 模型/session | 一个 TTS 引擎；双驻留指另保留一个 ASR 引擎，非多个 TTS 实例 | TtsEngine 独占创建/调用/销毁 |

输出回调/API 的寿命、sample rate 与返回对象布局需针对固定上游版本做封装级核验。必须处理空音频、不一致长度、浮点 NaN/Inf 与越幅值；除非具体模型有证据支持，不允许静默 normalize/clamp 改变音色。非法样本整段失败。

| 参数 | 状态 | 当前值 / 范围 | 来源 / 关闭方法 | 影响 |
|---|---|---|---|---|
| TTS 模型与前端 | TBD | AISHELL3 low / huayan x_low 候选；未冻结 | TBD-TTS-01；P9-T01 固化来源/hash，P9-T02 对照选定 | 包体、读音、采样率、构建依赖 |
| 推理资源/常驻实例 | TBD | 线程数与 session 数无生产值 | TBD-TTS-02；ARM32 同 profile 实测 RSS/时延 | ASR 互斥等待、可用 RAM |
| 用户体验/长稳阈值 | TBD | 延迟、句长、连续运行时长无生产门槛 | TBD-TTS-05；产品阈值冻结后 P9-T02/测试 | 能否宣称体验达标 |
| 请求文本上限 | Proposed | 1024 bytes / 200 scalar | M10-IF-002；实测/集成前评审 | API 拒绝策略 |
| 分段上限 | Proposed | 40 scalar / 256 IDs / 10 s 源 PCM | M10-IF-002 / NUM-001 | 各模型可接收句长和 RAM |
| 请求切分/队列 | Proposed | ≤200 scalar，可分多片；M9 为 1 active + 1 pending，M10 为 1 segment handoff | M10-IF-002 / FR-004 | 片段处理与背压 |
| 语速 | Fixed 首版 | 1.0 | 本规格；profile 固定 | 合成输出与时长 |
| 播放重叠优化 | Proposed gated | 首版关闭；P9-T08 评估 | 需 M11 合同及专项评审 | 延迟、队列、内存、体验 |

所有数字上限是探索合同或产品输入上限，不代表运行时可在其最大输入上满足体验/内存门槛。最终冻结需证明 profile 能检查这些限制；未能预检查的前端组合不得发布为可部署配置。

## 7. 故障恢复和验收

错误码至少区分 `NOT_READY`、`INVALID_TEXT`、`TEXT_TOO_LARGE`、`TOKEN_LIMIT`、`UNSUPPORTED_PRONUNCIATION`、`BUSY`、`CANCELLED`、`STALE_GENERATION`、`PERMIT_UNAVAILABLE`、`MODEL_INVALID`、`FRONTEND_ERROR`、`RUN_FAILED`、`INVALID_AUDIO`、`OUTPUT_LIMIT`、`QUIESCENCE_TIMEOUT`。若底层无法区分根因，可映射到稳定上层类别并保留底层诊断码。恢复不允许对 Run 做不安全重试；只有 worker 静止、资源完整清理且 M9 状态允许时重新 prepare。

以下测试均为执行合同，全部 **NOT_RUN**。独立 oracle、输入、失败条件和证据随实际任务落实；文档/spec 审阅不改变运行测试状态。

| Test | 需求 | 输入与独立判据 | 失败条件 / 证据 |
|---|---|---|---|
| T-TTS-01 来源与包校验 | S01；FR-001、IF-001、ERR-002 | P9-T01 按冻结 manifest 下载候选；独立 SHA-256、来源 revision、许可/依赖清单核对；缺文件、错误 hash、错版本逐项注入 | 任一身份缺失仍 READY、下载意外发生或文件身份不符；保存 manifest/hash/工具版本/报告，未下载阶段 NOT_RUN |
| T-TTS-02 前端与边界 | S02；IF-002/003/006、ERR-001 | 固定 UTF-8/非法字节、空/控制字符、1024 bytes/200 scalar、40 scalar/256 IDs 边界、多音字/数字人工标注集；独立 decoder 与 token 计数器 | 不合规文本进入 Generate、截断或拆坏 UTF-8/词边界、金标读音/规范化不符；保存请求、逐段文本/token、前端版与差异 |
| T-TTS-03 PC 音频和中文质量 | S03/S05；FR-001/002、IF-004/005、ERR-003 | 冻结 PC 环境与样本句；独立检查 sample rate/mono/finite/幅值/长度/顺序/深拷贝生命周期；人工预标中文数字/读音；跨 CPU 不做逐字节随机波形要求 | 格式/顺序错误、UAF、非有限样本、人工标注读音失败或部分结果泄漏；保存波形、hash、逐句耗时和人工判定，不用波形 bitwise 作通用 oracle |
| T-TTS-04 ARM32 与并发性能 | S03/S04；FR-003、TM-001、NUM-002 | 同版本实板/目标 ABI，线程 1/2 与候选常驻策略；一组冻结文本跑 ASR/TTS 模式切换；独立记录时间、RSS、CPU、线程与模型身份；BOOT 初始化许可与请求期许可分别测 | 目标 ABI 加载/推理失败、M9 TTS模式许可期间 ASR Decode、初始化等待不存在的 OUTPUT_QUIESCENT、数据错误或冻结体验门槛超限。报告记录板 revision、rootfs、编译器、N、RSS/时延原始数据；缺板则 BLOCKED |
| T-TTS-05 生命周期、取消与故障 | S04；IF-006/007/008、TM-002/003、ERR-002/003/004 | 可控 mock/屏障在 owner 控制投递、真实发送 ACK、permit 借用、Run 内、copy/publish 竞争取消；注入创建/Run/callback/shutdown 故障；独立状态/对象计数 oracle | Run 中销毁对象、取消后旧 generation 发布、无真实 ACK 就生成下一片、已移交 PCM 阻止 MODEL_QUIESCENT、未启动误报、UAF/泄漏/双发布、shutdown 超时却报告静止；保存事件轨迹、计数和 sanitizer/目标日志 |
| T-TTS-06 有界 PCM 与生命周期压力 | S05；FR-004、IF-008、NUM-001、TM-001/002/003、ERR-005 | 极限输入/输出、多段 >2 片、M9 1 active+1 pending、M10 handoff 满、最多2块/2 MiB及消费者暂停；独立测应用拥有字节与峰值 RSS，并校验完整计划先于PCM | M10 接纳额外完整 request、坏段验证后仍有PCM/硬件副作用、无真实 ACK 就推进下一片、PCM超合同、部分结果语义错误、无限增长或阻塞取消/安全收尾；确认播放时ASR Decode仍为零 |

T-TTS-03 的音质判据不能简单用其它中文模型比较；对中文读音、数字和关键标点逐条人工预标注。PC 通过不替代 ARM32。T-TTS-04 的引擎/ABI/资源子项由 P9-T02 执行，M9 控制与播放集成子项由 P9-T05/07 补齐；子项通过不能提前把整项记 PASS。T-TTS-06 同样区分局部容量与真实 ACK/模式集成。T-TTS-04 达标也不自动证明 A9 实时，因为 ASR/TTS 共享唯一推理 permit，必须分别报告等待/生成/播放时间并对照固定阈值。

## 8. 任务交付与开放项

| Task | 依赖 / 重点 | 计划交付与测试 | 状态 |
|---|---|---|---|
| P9-T01 来源与 PC 探索 | sherpa/ORT 版本；候选资产许可和来源 | S01/S02；下载/转换脚本、revision/SHA-256 manifest、包校验；PC 前端/数值探索；T-TTS-01/02/03 | 未开始 |
| P9-T02 ARM32 选型与驻留 | P9-T01；目标工具链/板卡 | S03/S04；候选 ABI、1/2线程、RSS/延迟、session 常驻策略；T-TTS-04 引擎/ABI/资源子项、T-TTS-06 局部容量；整机互斥/ACK 由 T05/T07 | 未开始 |
| P9-T05 模式控制与生命周期 | M9 permit、M10 worker、M11 PCM 所有权 | S04/S05；状态机、generation/cancel、`MODEL_QUIESCENT` 静止/关闭/资源故障；T-TTS-05/06 | 未开始 |
| P9-T08 优化评估 | P9-T07 功能 Gate 与 M11 输入合同 | 评估当前句播放+下一句合成；明确 permit、背压、队列和取消边界后单独决定是否实现 | 探索项，首版关闭 |

**开放参数注册引用（权威记录由 ADR/架构评审补充，本文件不重新定义）：**

- `TBD-TTS-01`：生产模型来源、revision/hash、中文前端、数字/多音字策略及 speaker。
- `TBD-TTS-02`：ARM32 A9 性能、峰值内存、线程与 resident-session 预算。
- `TBD-TTS-05`：延迟、体验、最大长稳时段及合格门槛。

建议子模块与未来代码入口如下；代码路径仅作归属规划，实施时按项目目录规则创建真实源文件。

| 子模块 | 职责 | 规划路径 |
|---|---|---|
| M10.S01 | 来源、profile、manifest 校验与运行时依赖 | `ps/app/tts/tts_profile.h/.cc`、`scripts/model_preparation/freeze_tts_sources.py` |
| M10.S02 | 中文 UTF-8 前端、规范化、读音与分句 | `ps/app/tts/tts_frontend.h/.cc` |
| M10.S03 | sherpa offline VITS 封装、OwnedAudioBlock 生成 | `ps/app/tts/tts_engine.h/.cc` |
| M10.S04 | 单 owner worker、M9 控制事件、permit借用、取消/静止 | `ps/app/tts/tts_worker.h/.cc` |
| M10.S05 | PCM 限额、深拷贝/移交、telemetry 与压测 | `ps/app/tts/tts_pcm_store.h/.cc`、`scripts/benchmark/benchmark_tts.py`、`tests/ps_only/tts/` |

生产模型 profile 需完成 P9-T01/T02；未满足前不得以猜测 hash 冻结资产或将 PC 成功写作 ARM32 证据。跨 M9 permit 行为、M11 音频缓冲所有权或公共 C++ ABI 的变更进入架构评审并同步相关规格/ADR/测试追踪。
