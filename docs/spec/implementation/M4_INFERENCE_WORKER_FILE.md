# M4.S04 文件输入的 InferenceWorker

适用既有 M04-TM-004/005/007/201/202 与 T-RUNTIME-02/03 的主机子项。输入采用 M2 的 `WaveQueue`，受控调用者驱动一个专用 worker 线程上的同步步骤。backend 由调用方注入，沿用已有 CPU、Custom Op 与 HAL 的所有权边界。

## 内部接口

`ps/app/runtime/inference_worker.h/.cc`，命名空间 `asr::runtime`，C++11。借用的 WaveQueue 与 InferenceBackend 必须覆盖 worker 生命周期。

```cpp
class InferenceBackend {
 public:
  virtual ~InferenceBackend() = default;
  virtual bool Create() = 0;
  virtual bool Feed(const float*, std::size_t, std::uint32_t rate) = 0;
  virtual bool Ready(bool* ready) = 0;
  virtual bool Decode() = 0;
  virtual bool Finish() = 0;
  virtual bool Text(std::string* text) = 0;
  virtual void Destroy() noexcept = 0;
};
enum class InferenceResultKind { kPartial, kFinal, kInterrupted, kResetAck };
struct InferenceResult {
  InferenceResultKind kind;
  std::uint64_t epoch, generation, chunk, samples, request_id;
  std::string text;
};
class InferenceWorker {
 public:
  InferenceWorker(audio::WaveQueue&, InferenceBackend&, std::size_t result_capacity);
  ~InferenceWorker();
  audio::AudioStatus Start(std::uint64_t epoch, std::uint64_t generation,
                           std::uint32_t rate);
  audio::AudioStatus Step();
  audio::AudioStatus RequestReset(const audio::ResetRequest&);
  audio::AudioStatus TryPopResult(InferenceResult*);
};
```

- Start、Step 和析构在同一个 owner 线程。Start 创建 stream、绑定 WaveQueue，成功后才允许生产者送入 DATA/EOF。epoch、generation 均非零且跨成功绑定严格递增。上一流须已 FINISHED 或已完成 RESET/错误清理。创建或绑定失败回收已创建的 stream。capacity 至少为 3，容纳已发布的 final、interrupted 和 ACK。
- 活动流、待处理控制或未读取结果阻止 Start，返回 kInvalidState。空闲时收到未递增的 epoch 或 generation 返回 kStale。WaveQueue 绑定与新 epoch 生效在同一控制域完成。
- backend 所有方法只由 owner 调用。Create 成功时才交付 stream 所有权，返回 false 或抛出时由 backend 清理临时对象。Feed 返回后输入可释放，Finish 包含绑定 profile 的尾部输入与 InputFinished。正常方法返回 false 或抛出异常均视为 backend 故障。当前同步 backend 调用返回时已结束其借用。本接口没有实际 DMA 取消/排空适配，后续接入时须先证明该义务再允许 Destroy 或 ACK。
- Step 非阻塞取得一个 WaveQueue 事件，处理该事件的 feed 与所有当前 ready 的 Decode。队列为空返回 kEmpty。每次 backend 调用后检查控制，先处理当前 RESET/ABORT；每次已成功提交的 Decode 增加 chunk（从 1 开始），入队 partial。samples 为已接受的模型样本累计数。DATA lease 在同步 Feed 后释放，成功后才计入 samples。EOF 核对模型样本累计数，空流直接发布空 final（chunk 0），非空流 Finish 一次并 drain 后发布 final。正常 final 恰一次。成功终结时释放 stream。EOF 后到达的 RESET 仍按该 epoch 处理，已发布结果保留。
- RequestReset 与 TryPopResult 可跨线程调用。所有控制请求经本 worker 转交 WaveQueue，生产者直接调用 WaveQueue 的接口限 DATA/EOF。控制与结果入队共享短锁，以结果入队为发布边沿。禁止持该锁进行库调用、析构、容量等待或慢速 sink。RESET 先被接受时，后续旧结果不得入队。保留此前已发布的结果，并发出一次 interrupted 诊断。正常 RESET/ABORT 在 owner 回收 lease、销毁 stream 后发 ACK，使用首次 request_id；同 epoch 重复请求幂等。旧 epoch 请求不影响当前流。已接受控制可令当前 Step 优先收尾，无需再额外调用一次 Step。
- 结果队列有界。为 interrupted 与 ACK 保留两个槽，partial 可丢弃或替换最旧 partial，保留的结果按提交顺序阅读。Start 要求上一流结果已取完。backend 故障终止旧流，一次 interrupted，返回 kIoError。无请求时不合成 ACK，故障结算后同 epoch 的 RESET 返回 kStale。清理期间已受理的 RESET 按首次请求 ID 发 ACK。

独立测试以真实 WaveQueue 和可阻塞 mock backend 驱动非空 EOF、空 EOF、重复控制、故障、旧 epoch、新 generation、阻塞 Decode 与 RESET 竞争、lease 回收及 owner 线程检查。文件输入可使用本地已验证的 16 kHz f32le fixture。完整 MIC 与真实 PL 验收保留在各自任务。
