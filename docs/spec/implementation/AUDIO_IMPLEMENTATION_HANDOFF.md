# 音频接收与前处理实施合同

> v0.3 · 2026-11-18 · Proposed Contract · 本机实施 profile 为 `synthetic`、`deployable=false`

本文落实 M1.S01～S06、M2.S01～S06 的源级接口。行为依据[公共合同](../00_INTERFACE_CONTRACT.md)、[M1](../01_AUDIO_CAPTURE.md)、[M2](../02_AUDIO_PREPROCESSING.md)。模型元数据、Codec 寄存器、板级采样率与资源容量继续由对应 TBD 取得证据。模块负责 Agent 将本文的同一版本交给功能和验证子 Agent。

## 1. 文件与共同类型

既有 `i2s_rx.sv`、`pcm_packetizer.sv` 和 `pcm_normalizer.{h,cc}` 沿用首轮接口。新增文件遵循目录总表，私有头与各自 `.cc` 同目录。共享源级音频类型放 `ps/include/audio_types.h`，C++11 命名空间为 `asr::audio`。这些类型承担进程内对象传递，设备 UAPI 由 M5 单独序列化。

| 类型 | 字段/值 |
|---|---|
| `AudioStatus` | `kOk,kEmpty,kFull,kInvalidArgument,kInvalidState,kDiscontinuity,kStale,kClosed,kNoMemory,kUnsupported,kIoError,kTimeout` |
| `PeriodMetadata` | `uint64_t epoch,sequence,first_sample_index`，`uint32_t sample_count,sample_rate_hz,flags`，`uint8_t valid_bits` |
| `OwnedPcm` | `PeriodMetadata metadata`，`std::vector<uint8_t> bytes` |
| `WaveBlock` | `uint64_t epoch,first_model_sample_index`，`uint32_t sample_rate_hz`，`std::vector<float> samples`，长度从 vector 获取且发布 DATA 时大于 0 |
| `EndOfInput` | `uint64_t epoch,total_source_samples,total_output_samples` |
| `ResetRequest` | `uint64_t old_epoch,request_id`，`uint32_t reason,auxiliary_reasons`，`bool abort` |
| `ResetAck` | `uint64_t old_epoch,request_id,stream_generation`，`bool success` |
| `EventKind` | `kData,kEof,kReset,kAbort` |

错误返回保持调用者 output 对象原值。回调必须非抛出，租约 move 后原对象无所有权。u64 计数在加法前检查溢出，耗尽按 discontinuity 处理。源码中的枚举数值只用于此逻辑合同。

## 2. M2.S01 PeriodIngest

文件为 `ps/app/audio/period_ingest.{h,cc}`。

```cpp
class PeriodLease {
 public:
  PeriodLease(PeriodMetadata metadata, const std::uint8_t* data,
              std::size_t bytes, std::function<void()> release);
  PeriodLease(PeriodLease&&) noexcept;
  PeriodLease& operator=(PeriodLease&&) noexcept;
  ~PeriodLease();
  void Release() noexcept;
  const PeriodMetadata& metadata() const noexcept;
  const std::uint8_t* data() const noexcept;
  std::size_t bytes() const noexcept;
  bool valid() const noexcept;
  // copy construction/assignment deleted
};
class PeriodIngest {
 public:
  AudioStatus Configure(std::uint64_t epoch, std::uint32_t rate,
                        std::uint8_t valid_bits);
  AudioStatus Consume(PeriodLease lease, OwnedPcm* output);
  void Invalidate() noexcept;
  std::uint64_t source_samples() const noexcept;
};
```

Configure 验证 rate>0、W∈[1,32]，初始化 expected sequence/source index 为 0。Consume 按父规格校验有效 lease、output、epoch/rate/W、flags=0、sample_count>0、bytes=4×count、seq 和 source index。健康 period 的长度由 M5 保证为配置 P。先完成独立 bytes 拷贝，再归还 lease，最后提交 output 与预期计数。返回前的每条路径释放该 lease 恰一次。无效输入/复制失败使本 ingest 失效，直到新的 Configure。分配失败返回 kNoMemory。release 回调读取的原缓冲可在 Release 返回后立即重用。

## 3. M2.S03 StreamResampler

文件为 `ps/app/audio/stream_resampler.{h,cc}`。固定复用 sherpa-onnx 的 C++11 `LinearResample`，源 revision 为 `5572246253d4ac994250d2e6686c9ffdbd72207a`。下载前后检查下表，保留原版权及 LICENSE。下载入口和清单由实现交付到 `scripts/build/`、`third_party/`，原文件放 `third_party/src/sherpa_resample_5572246/sherpa-onnx/csrc/`。任何兼容性修改单独记录补丁及修改后 hash。

| 文件 | SHA-256 |
|---|---|
| `resample.h` | `d1bf5b45c49aaedcb76dcf395e2b53fe3fa81a40acaea15002a8d3e0feef98f9` |
| `resample.cc` | `c9254951a732cd421f4bcb301598f744c811913b341812ea8d4a51405013209a` |
| 根目录 `LICENSE` | `cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30` |

源码依据来自[固定版本头文件](https://raw.githubusercontent.com/k2-fsa/sherpa-onnx/5572246253d4ac994250d2e6686c9ffdbd72207a/sherpa-onnx/csrc/resample.h)与[实现](https://raw.githubusercontent.com/k2-fsa/sherpa-onnx/5572246253d4ac994250d2e6686c9ffdbd72207a/sherpa-onnx/csrc/resample.cc)。该版本包含带窗 sinc 滤波、跨块历史和有理相位。此处固定的是所选重采样依赖版本。

```cpp
struct ResamplerProfile {
  std::int32_t input_rate_hz, output_rate_hz;
  float cutoff_hz;
  std::int32_t num_zeros;
};
class StreamResampler {
 public:
  AudioStatus Reset(const ResamplerProfile& profile);
  AudioStatus Push(const float* input, std::size_t count,
                   std::vector<float>* output);
  AudioStatus Finish(std::vector<float>* output);
  std::uint64_t input_samples() const noexcept;
  std::uint64_t output_samples() const noexcept;
};
```

本机基准 profile 明确使用 Fin=48000、Fout=16000、cutoff=7600 Hz、num_zeros=6。它用于可复现的算法与协议验收，板卡/模型 rate 的生产值待核对。Reset 丢弃历史，不产生尾数据。Push 的 output 是本次新增输出，允许空输出，状态延续跨块。Finish 调用一次 flush，随后重复 Finish 成功且返回空 vector，新的 Push 返回 kInvalidState，直到 Reset。空输入 epoch 的 Finish 输出为空。

滤波器对真实信号范围外的输入补零。输出时间位置从 0 开始，EOF 总输出数为 `ceil(N*Fout/Fin)`，使用宽整数计算避免乘法回绕。实时 Push 暂留需要未来输入的尾输出，EOF 发布后无额外超出真实时长的输出。wrapper 在调用上游前校验正采样率、有限正 cutoff、`2*cutoff<=min(Fin,Fout)`、num_zeros>0、每次输入长度不超过 INT32_MAX、有限输入以及 int32 LCM/int64 总计数可表示性。相位表、tap 索引和 allocation 大小必须可由上游对应 int32 类型与本机 size_t 表示，不能安全表示时返回 kUnsupported。当前 API 不含资源预算字段，因此不约定额外的固定 tap/相位容量上限；可表示不等于一定能分配，捕获 std::bad_alloc 返回 kNoMemory，失败保持 output 原值并要求 Reset 后再用。生产资源预算在未来 profile 中显式增加并冻结后再验收；本轮性能/内存结论仅针对上述合成 profile。

同一 executable 的整段/任意切块结果应逐 float 相等，上游独立整段结果作为一致性检查之一。另以 double 窗 sinc 求和或固定高精度输入验证数值，预设合成容差 `abs_error<=2e-6`，输入绝对值≤1。验证低频保留与高频衰减应直接比较对应滤波公式，不由测试后结果反推门槛。生产音频容差归 TBD-08。

固定上游以 float 计算非 flush 的前视窗口 tick，以 double 生成采样权重。若两个窗口计算的 tick 下取整不同，wrapper 初始化返回 `kUnsupported`。例如 48 kHz→16 kHz、375 Hz cutoff、7 个零点的配置会使固定上游对长度 448 的输入提前取样并触发断言。主机基准 profile 仍为 7600 Hz、6 个零点。

## 4. M2.S04 WaveQueue

文件为 `ps/app/audio/wave_queue.{h,cc}`，采用 C++11 mutex/condition_variable。构造时预分配 `block_slots` 个 `samples_per_block` 长度 float 数组。消费者租约保留 pool 的共享生命周期，queue 销毁后已取走的数据仍能合法释放。队列内部每个 slot 仅有 free/queued/consumer-owned 三种所有权。

```cpp
class WaveLease {
 public:
  WaveLease();
  WaveLease(WaveLease&&) noexcept;
  WaveLease& operator=(WaveLease&&) noexcept;
  ~WaveLease();
  const float* data() const noexcept;
  std::size_t size() const noexcept;
  std::uint64_t epoch() const noexcept;
  std::uint64_t first_model_sample_index() const noexcept;
  std::uint32_t sample_rate_hz() const noexcept;
  void Release() noexcept;
  // copy construction/assignment deleted
};
struct AudioEvent {
  EventKind kind;
  WaveLease data;
  EndOfInput eof;
  ResetRequest reset;
};
class WaveQueue {
 public:
  WaveQueue(std::size_t block_slots, std::size_t samples_per_block,
            std::size_t max_queued_samples);
  AudioStatus Bind(std::uint64_t epoch, std::uint32_t rate);
  AudioStatus TryPushData(const WaveBlock& block);
  AudioStatus PushDataUntil(const WaveBlock& block,
      std::chrono::steady_clock::time_point deadline);
  AudioStatus PublishEof(const EndOfInput& eof);
  AudioStatus RequestReset(const ResetRequest& request);
  AudioStatus TryPop(AudioEvent* output);
  AudioStatus PopUntil(AudioEvent* output,
      std::chrono::steady_clock::time_point deadline);
  void Close();
};
```

构造容量均>0，容量乘法溢出拒绝，分配失败可抛 std::bad_alloc 并由初始化调用者捕获。Bind 要求数据/EOF/控制槽已处理，绑定新 epoch/rate，output index=0，允许消费者仍持有旧 pool slot。TryPushData 在同一锁内检查有效 epoch/rate、正长度≤samples_per_block、连续 output index、空闲 slot 和 queued sample 容量，然后复制并发布。容量只在发布成功后改变。无空间返回 kFull，旧 epoch 返回 kStale，错误不消耗序号。已取走 slot 在 Release 前不能复用，仍会占用 pool 容量。

PublishEof 校验 epoch 与 total_output_samples=下一输出索引，锁定 EOF 后禁止后续 DATA。EOF 使用单独的尾标记，只有 queued DATA 全被 pop 后才输出，故 DATA 满也能登记 EOF。相同 EOF 重复幂等，冲突 totals 返回 kDiscontinuity。

RequestReset 在锁内使当前 epoch 无效、释放 queued slot、撤销待 EOF，再填独立控制槽。TryPop 优先返回 RESET/ABORT。重复同 old_epoch 请求合并辅助原因，保留首 request_id/首 reason。已经 pop 的 WaveLease 保持原所有权。不同 epoch 的请求返回 kStale。控制事件 pop 后仍保持 epoch 无效，直到 Bind 新 epoch。Close 唤醒所有 waiter，已排队事件可取完，随后返回 kClosed。等待操作使用 predicate 循环处理假唤醒，RESET/Close/Release 都应唤醒受影响 waiter。等待超期返回 kTimeout，旧 epoch 失效返回 kStale。

## 5. M2.S05 EpochCoordinator

文件为 `ps/app/audio/audio_epoch_coordinator.{h,cc}`。该对象由 Audio Worker 串行调用，内部不阻塞。返回 actions 由调用者在锁外执行并通过回调事件报告结果。

```cpp
enum class EpochState { kStopped, kAwaitReady, kRunning, kDraining,
                        kResetting, kAwaitEpoch };
enum AudioAction : std::uint32_t {
  kNoAction=0, kStopCapture=1, kResetStream=2,
  kReserveEpoch=4, kCreateStream=8, kStartCapture=16
};
struct EpochUpdate { AudioStatus status; std::uint32_t actions; };
class AudioEpochCoordinator {
 public:
  EpochUpdate BindInitial(std::uint64_t epoch, std::uint64_t generation);
  EpochUpdate OnStreamReady(std::uint64_t epoch, std::uint64_t generation,
                            bool success);
  EpochUpdate BeginReset(const ResetRequest& request);
  EpochUpdate OnResetAck(const ResetAck& ack);
  EpochUpdate OnDmaStopped(std::uint64_t old_epoch);
  EpochUpdate BindReserved(std::uint64_t epoch, std::uint64_t generation);
  EpochUpdate BeginEof();
  EpochUpdate CompleteEof();
  EpochState state() const noexcept;
  std::uint64_t epoch() const noexcept;
  std::uint64_t generation() const noexcept;
};
```

初始 Stopped 的 BindInitial 进入 AwaitReady，返回 CreateStream，调用者先重置 ingest/resampler、Bind queue，再建消费者。匹配且成功的 READY 进入 Running，返回 StartCapture 恰一次。失败进入 Stopped，返回 StopCapture。错误身份事件返回 kStale，状态不变。

同一协调器已绑定过采集周期后，后续 `BindInitial` 也要求 epoch 和 generation 严格递增。EOF 完成或 READY 失败后重新绑定仍执行此检查，确保迟到的旧 READY 不会启动新流。组合层先检查身份和配置，再提交队列绑定与协调器状态。

BeginReset 在 Running/Draining/AwaitReady 使 epoch 无效并进入 Resetting，保存 old epoch、request_id 和原 generation，返回 StopCapture|ResetStream。调用者同时执行 queue.RequestReset 和 ingest.Invalidate，重采样旧 context 放弃。重复相同 old_epoch reset 合并且 actions=0。OnResetAck 仅接受三项身份完全匹配且 success 的 ACK。OnDmaStopped 仅接受该 old_epoch。二者任意先后到齐，转 AwaitEpoch 并返回 ReserveEpoch 恰一次。BindReserved 仅在 AwaitEpoch 接受严格更新的 epoch/generation，进入 AwaitReady 并返回 CreateStream。READY 到齐后才允许 StartCapture。上游失效/期限由调用者转换为 BeginReset 或保持停机。

BeginEof 仅 Running→Draining。调用者先处理最后合法 period，Finish 一次、发布全部尾 DATA，再 PublishEof 并 CompleteEof→Stopped。若任一步失败，走 BeginReset。重复 EOF 幂等，Resetting 优先处理 reset，晚 EOF 返回 kInvalidState。epoch/generation/request_id 的来源归外部所有者，任何 u64 耗尽要求外部建立新实例。

## 6. M2.S06 FeatureContract 与整链组合

文件为 `feature_contract.{h,cc}`。`FeatureConfig` 采用显式字段 `uint32_t sample_rate_hz,mel_bins`，`double frame_length_ms,frame_shift_ms,dither,low_frequency_hz,high_frequency_hz`，`bool snip_edges`，`std::string window_type,tail_policy,implementation_id`。`AudioStatus ValidateFeatureContract(const FeatureConfig& manifest,const FeatureConfig& effective)` 验证有限值、正维度/时长/采样率以及每项精确相等。effective 的 implementation_id 来自实际 adapter 固定版本。不同尾策略/窗/维数/频率均失败，Fbank 执行归 M4。

两份配置传入前使用规范化生效值。频带为 `0 <= low_frequency_hz < high_frequency_hz <= sample_rate_hz / 2`。库使用零值或相对 Nyquist 的负值表示高频截止时，由适配器先换算为实际 Hz。`window_type`、`tail_policy` 和 `implementation_id` 必须明确填写，缺失字段返回 `kInvalidArgument`。

可在 `ps/app/audio/audio_frontend.{h,cc}` 增加组合 helper，属于 M2 集成。它顺序连接 Consume→NormalizePcm32Le→Push→按 samples_per_block 拆分→TryPushData。块 index 按实际输出数推进。任一失败将整个当前 epoch invalid，调用 coordinator.BeginReset、queue.RequestReset，已消费对象由消费者释放。离线入口使用 PushDataUntil 并由消费者持续读取，正常 EOF 完成尾数据和 EndOfInput 总数校验。验证入口至少用不等长 period 将已知 PCM 经此真实组合交付 WaveBlock，并与整段参考比较。输入可以来自 WAV 适配或显式 PCM32LE fixture，适配需证明文件格式转换。

## 7. M1.S01 AudioProfileManager

文件为 `audio_profile_manager.{h,cc}`。`AudioBoardProfile` 保存 `uint32_t profile_id,sample_rate_hz,period_samples`、`uint8_t valid_bits`、`std::string board_revision,evidence_id`、`bool synthetic`。真实 Codec 操作通过 `AudioHardwareAdapter` 注入，接口函数返回 AudioStatus，分别为 `StopAndIsolate()`、`ConfigureCodec(const AudioBoardProfile&)`、`VerifyCodec(const AudioBoardProfile&)`、`ConfigurePl(const AudioBoardProfile&,uint64_t epoch)`、`PreparePeriods(uint64_t epoch)`、`StartAndWaitRunning(uint64_t epoch)`。每次调用都在调用者指定的有限期限下执行，设备实际超时由 adapter 实现。

`AudioProfileManager(AudioHardwareAdapter&)` 提供 `Configure(profile,epoch)`、`Start()`、`Stop()` 和 `state()`。Configure 只在 Stopped/安全停止的 Fault 接受，依次 StopAndIsolate→ConfigureCodec→VerifyCodec→ConfigurePl 后进入 Configured。Start 执行 PreparePeriods→StartAndWaitRunning 后才 Running。重复 Start/运行中 Configure 返回 kInvalidState。任一步失败调用 StopAndIsolate 回滚并进入 Fault。Stop 重复幂等，只有 StopAndIsolate 成功才 Stopped。synthetic adapter 要在报告标识，实板 profile 必须有 evidence_id。具体 I²C 写序列留在冻结的 adapter/profile，单元测试通过记录 adapter 调用顺序、失败点与 epoch 验证本模块职责。

## 8. M1 时钟与复位边界

`audio_capture_top` 的 `clk_sample` 是板级时钟包装选定采样极性后的正沿时钟。内部 i2s_rx 固定 `SAMPLE_FALLING=0`，其 bclk 与 FIFO wr_clk 同接 clk_sample。板卡 BCLK 需要下降沿接收时，在板级时钟资源和约束中建立规范的反相采样时钟。RTL 测试提供同义的 clk_sample。`clk_audio` 同时承担控制和 AXIS 域。

各域复位异步断言、同步释放。两个域须持续运行直到 XPM reset busy 都清除并被对方确认。BCLK 停止时，控制侧可以保持 cancel、fault 和等待期限，源域停止确认及 FIFO 清理完成均须等待源域恢复或由外部可靠隔离证明后处理。状态位经至少两级同步，跨域 epoch/profile/request 多位字段在握手期间保持稳定。首个本域非复位边沿只建立本域 reset_done。

## 9. M1.S03 audio_cdc_fifo

参数 `INDEX_BITS`、`DEPTH`、`USE_XPM`。USE_XPM=1 使用 Vivado 2025.2 的 `xpm_fifo_async`，`READ_MODE="std"`、`FIFO_READ_LATENCY=1`、`CDC_SYNC_STAGES=2`，payload 宽度 32+INDEX_BITS。DEPTH 为 XPM 支持的 2 次幂且≥16。本轮活动仿真路径为 Vivado XSim 加真实 XPM，综合也使用同一 XPM。USE_XPM=0 保留为接口扩展值，本轮必须在 elaboration/构建时明确报 Unsupported；不要求另造行为 FIFO，不得把未实现值静默映射到无 CDC 的队列。既有独立 receiver/packetizer 的 Icarus 用例可继续使用。

| 方向 | 端口 |
|---|---|
| in | `wr_clk,rd_clk,rst`，rst 高有效、按 XPM 要求同步于 wr_clk，覆盖整个清理周期 |
| in | `wr_en`、`wr_pcm[31:0]`、`wr_index[INDEX_BITS-1:0]` |
| out | `wr_full,wr_ready`，都属于 wr_clk |
| in | `rd_ready` |
| out | `rd_valid,rd_pcm[31:0],rd_index[INDEX_BITS-1:0],rd_ready_for_capture`，都属于 rd_clk |

wr_ready 表示本域与同步后的对端 reset/busy 状态均允许工作。wr_full 包含实际 full 或 wr_ready=0。wr_en&& !wr_full 是唯一接纳条件，full 下不写入。rd_ready_for_capture 表示两域初始化完成，独立于 FIFO 当前是否有数据。读适配最多一个 pending 和一个受容量约束的在途请求，首版允许 pending 空且无请求时才向 XPM 发 rd_en。XPM data_valid 到来时锁住数据，直到 rd_valid&&rd_ready；stall 时数据/index 保持。复位丢弃 pending 和未返回请求。

## 10. M1.S05 capture_lifecycle

本叶子位于 clk_audio，逻辑状态编码 `STOPPED=0,CONFIGURING=1,ARMED=2,RUNNING=3,STOPPING=4,FAULT=5`。以下内部配置接口由未来 AudioControl CSR/UAPI adapter 映射，profile 和 epoch 在整个活动周期保持。

| 方向 | 端口 |
|---|---|
| in | `clk,rst_n` |
| in | 单拍 `configure,start,stop,clear_fault`，持续电平 `cancel` |
| in | `profile_valid,dma_armed,dma_stopped,fifo_domains_ready,cleanup_done,restart_ready` |
| in | `requested_epoch[63:0]`，仅 configure 时锁存 |
| in | `source_running,source_quiescent`，来自源域可靠握手并在本域同步 |
| in | `fault_in[3:0]`，本域同步的 overflow/frame/saturated/external-clock-error 位图 |
| out | `state[2:0],active_epoch[63:0],capture_enable,packet_admit,reset_request,source_stopped, fault_valid,first_fault[3:0]` |

configure 只在 STOPPED、profile_valid、dma_stopped、cleanup_done、restart_ready 时接受，锁 epoch 后 CONFIGURING。start 在 CONFIGURING 且 profile_valid、dma_armed、fifo_domains_ready、restart_ready 时进入 ARMED，capture_enable=1。source_running 确认首个完整选中样本后进入 RUNNING。packet_admit 在 ARMED/RUNNING 为1。source_stopped 仅转发与本次停机请求匹配的源域停机握手结果。

fault_in 非零优先于 stop/cancel 和 start，每个活动周期锁首错并进入 FAULT，capture_enable/packet_admit 清0。stop/cancel 在 CONFIGURING/ARMED/RUNNING 转 STOPPING。STOPPING/FAULT 保持外部 pending AXIS，等 source_quiescent&&dma_stopped 后才置 reset_request。cleanup_done 必须由 reset 完整周期之后给出，STOPPING 才到 STOPPED。FAULT 还需 clear_fault&&restart_ready，才清首错到 STOPPED。STOPPED 初始 source quiescent 和 cleanup 状态由边界 reset handshake 确认，重复 stop 幂等。操作在同一边沿的优先级为 reset、fault、cancel/stop、clear/configure/start、正常握手进展。

## 11. M1.S06 capture_status_snapshot

参数 `INDEX_BITS`，控制域 clk_audio 与源域 clk_sample。采用四相请求/应答，源域一次锁存完整 payload 并保持至控制请求撤销及返回 idle。跨域单比特使用两级同步器。

| 方向 | 端口 |
|---|---|
| in | `src_clk,src_rst_n,ctl_clk,ctl_rst_n` |
| in | 源域 `source_count,drop_count,first_gap_index[INDEX_BITS-1:0],saturated,epoch[63:0]` |
| in | 控制域 `req_valid,req_id[63:0],rsp_ready,cancel` |
| out | 控制域 `req_ready,rsp_valid,rsp_id[63:0],rsp_epoch[63:0],rsp_source_count,rsp_drop_count,rsp_first_gap_index[INDEX_BITS-1:0],rsp_saturated` |

只在四相握手 idle 接受一个请求。req fire 锁 req_id 并拉起跨域请求。源域看到请求时锁整个诊断 payload 后拉 ack，ack 同步到控制域后再等待一个 ctl 边沿采稳定 payload，形成 held response。rsp valid/payload 保持至 rsp fire，随后请求拉低并等待 ack 同步低，才允许下次请求。

cancel 优先且立即封闭本地响应；对于已经向源域发出的请求，必须保持请求为高直到本轮 ack 已同步为高，然后拉低请求并等 ack 同步低，才重开 req_ready。若取消发生在 ack 尚未升高时，不能直接撤请求并把当前 ack=0 当作已清理，否则迟到 ack 可能被下一请求误认。已呈现且受背压的响应被 cancel 撤销是上层协同无效化的明确例外，该请求不再产生响应。cancel 与 req_valid 同拍禁止接纳新请求；cancel 与 rsp_valid/rsp_ready 同拍禁止 response fire。另一条结束旧事务的途径是双方协调 reset，它清除请求、应答和同步链后方可复用。单侧 reset 不能声称协议已恢复。源时钟停止时，取消可让调用者结束等待，但模块保持排空旧握手且 req_ready=0，直到源时钟恢复或双方完成协调复位；外部 M5 期限处理不伪造 ack。

## 12. audio_capture_top 连接合同

参数为 `SAMPLE_BITS,SLOT_EDGES,MSB_DELAY,CHANNEL_LEVEL,INDEX_BITS,PERIOD_SAMPLES,FIFO_DEPTH,USE_XPM`。顶层端口包含 clk_sample/clk_audio、全局异步复位，以及第 10 节控制输入/状态输出、第 11 节 snapshot 控制/响应端口、I²S lrck/sd、AXIS master 四项与 tready。顶层只实例化叶子和清晰命名的 CDC/reset 适配 helper。

集成 helper 至少完成以下职责。

1. capture_enable 经双级同步到源域。源域回传启动确认必须在本次 capture_enable 已生效且看到首个完整选中样本之后，不能用残留 source_count 非零判定。停止请求经往返握手确认，使 source_quiescent 对应本次停机。同步延迟内的数据仍属于旧 epoch。
2. source fault sticky 位图经同步到 lifecycle，计数数据通过 snapshot。saturated 作为故障使 epoch 无效。源域 epoch 在 capture 禁止且稳定配置握手完成时锁存，整个运行期稳定。
3. receiver→FIFO 写发生在同一 clk_sample 边沿。FIFO→packetizer 采用标准 valid/ready，packetizer admit 接 lifecycle.packet_admit。pending AXIS 只有协调 reset 才可撤销。
4. reset_request 只有已证明源停机且 DMA 停写后才启动两域 reset。helper 保持 reset 至两域至少经历要求的复位时钟及 XPM busy，释放后等待双方 reset_done/busy 清除才给出新的 cleanup_done。若 clocks 停止，保持等待。cleanup_done 不能把前一次 idle ready 当作新请求的完成。
5. 健康 period 的 metadata 由 M5 基于描述符和 active_epoch 创建。snapshot index 供诊断，AXIS 不加入未定义 sideband。停止后的半 period 由 M5 丢弃。

## 13. 可独立验收的交付

| 交付 | 必测行为 |
|---|---|
| M1 FIFO 与集成 | 异相双时钟、读 stall、full drop-new、复位两侧 busy、两个以上 period、序号连续、fault 与 stop、迟到 snapshot、源时钟停顿后恢复 |
| M1 生命周期/profile | 禁止缺 profile/DMA/READY 启动、首完整采样后 RUNNING、停止证据顺序、失败回滚与重复操作 |
| M2 ingest/queue | 所有退出 lease 恰释放一次、重复/缺号拒绝、容量双重限制、消费者持有旧块时 RESET、满队列控制事件、超时/Close 唤醒 |
| M2 resampler | 任意切块与整段一致、空输入/短输入/EOF计数、Reset丢尾、有限输入、容量/整数范围负例、独立滤波参考 |
| M2 coordinator | ACK/停写任意先后、错误身份、重复reset、晚READY、失败READY、旧epoch不重启、EOF与reset竞争 |
| M2 实际组合 | PCM32LE 多period→独立复制→归一化→连续重采样→WaveBlock→EOF；索引连续、总数相等、满队列使整epoch失效 |

使用已有 T-AUDIO-01/03/04 与 T-PRE-01/02/03 子项记录证据。真实 CDC 工具、ARM32 与板级项独立填写 NOT_RUN/BLOCKED 和具体依赖。精确生产指标在模型/板级 profile 与测量后填写。
