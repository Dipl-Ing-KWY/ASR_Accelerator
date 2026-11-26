# P5-001a 固定投影 ORT 与显式注入后端

2026-11-25 · M4.S05 / M5.S04，复用 M3.S03～S07 · `offline_injected` · `deployable=false`

[公共合同](../00_INTERFACE_CONTRACT.md) · [M4 行为](../04_ASR_RUNTIME.md) · [M4 实现](04_ASR_RUNTIME_IMPL.md#m4-s05) · [HAL 包合同](M5_P3_002_HAL_STAGING.md) · [固定提交边界](M5_P3_002_FIXED_SUBMIT.md) · [双投影数值证据](../../../reports/P1-005/20261123-dual-projection/summary.md) · [8×8 参考包](../../../reports/P1-006/20261123-navigator-8x8-reference/summary.md)

## 1. 可交付范围

本片在真实本地主机 ORT CPU EP 中执行固定投影 Custom Op：校验 Tensor → 构造自有 `PreparedJob` → 调用显式注入的同步 backend → 核对并解码完整私有输出 → 裁决成功许可 → 无失败操作地拷贝 ORT Tensor并返回。功能代码提供一个从真实打包字节解码计算的 host backend；测试另提供受控错误、取消和阻塞 wrapper。

此片保留现有 `asr.poc::AddOne`、`asr.ref::FixedMatMulInteger`、原始模型与 reference DLL。新域是 **`asr.test.hal`**，算子 `FixedMatMulInteger`，版本 1，仅供本片 host 集成图使用。不得把同名测试结果登记为 HYBRID、真实 DMA 或生产部署包通过。

`LinuxStagedJob::submit_fixed()` 仍只建立内核不可变快照，其 token 不代表开始或完成 DMA；本片不调用该接口，不增加执行 ioctl。TX/RX/M6 联合完成、真实 provider 停机、非安全资源隔离与完整 submit/wait/cancel 接口按 M5 后续 executor 单独交付。本片同步注入接口不模拟其尚未实现的资源安全承诺。

| 路径 / 归属 | 本片职责 |
|---|---|
| `ps/include/asr_fixed_projection_backend.h` / M4、M5 共享 | 无 ORT/Linux 依赖的 C++11 进程内类型、RunContext 与 Backend |
| `ps/ort_custom_op/fixed_projection_op.h/.cc` / M4.S05 | 注册、共享 run 绑定、Tensor 验证、PreparedJob、结果核验、ORT 返回与异常边界 |
| `ps/pl_hal/host_projection_backend.h/.cc` / M5.S04 | 显式 factory 与包解码、INT64 算术、有效 tile 及完整 aggregate 组装 |
| `scripts/model_preparation/generate_hal_projection_tables.py` / M3 | 从已验证参考包产生 host 解码所需的段与形状元数据，保持已有生成入口兼容 |
| `tests/ps_only/runtime/custom_op/` / 独立验证 | 真实 ORT session、原矩阵数值 oracle、打包 oracle、故障 backend 与生命周期验证 |

本片接口为内部 C++ 接口，不是 Linux UAPI、跨 DLL 稳定 ABI 或可部署硬件协议。构建须使用匹配的编译器运行时和 ORT 版本；本轮以已固定 ORT 1.24.4 的真实 host SDK 为基线。

## 2. 固定输入和同源身份

四个输入按 `A, B, Za, Zb` 排列；类型依次为 U8、S8、U8、S8。一个 I32 输出。A、B 必须是 CPU 可读的 dense row-major Tensor。Za、Zb 必须是 rank-0 标量，Zb 精确为 0；长度为 1 的 rank-1 Tensor 不等价于标量。

| 投影 | A | B | Y | 展平 M/K/N |
|---|---|---|---|---|
| `Projection::out` | `[1,32,2432]` | `[2432,192]` | `[1,32,192]` | `32/2432/192` |
| `Projection::ffn3` | `[32,1,640]` | `[640,192]` | `[32,1,192]` | `32/640/192` |

shape 白名单来自 [M3 固定配置](../../../configs/model_preparation/fixed_projection_reference.json)，HAL 布局来自已核验的 [参考包 manifest](../../../model/prepared/20261123-navigator-8x8-reference/manifest.json)。构建生成元数据时须核对配置与包的投影、维度和 schedule 对应，不从数组顺序猜投影，不手写第二份 tile、段偏移或 packet 长度。生成结果记录配置、manifest、profile 与各 schedule 的 SHA-256；任何原始包身份检查失败必须在构建生成阶段失败。

本轮每投影 96 work、完整输出 24,576 B。out/ffn3 的 TX slots 分别为 3,741,696 / 989,184 B；这些是所选参考包的值，功能代码消费生成元数据。每次调用重新读取 A、B、Za，保持现有 PreparedJob 的动态快照语义。

固定投影 Custom Op 可在每个 ORT kernel 实例内保留一个只读 TX 模板和对应的自有 B 字节快照。模板由当前冻结工作表生成，复用前比较投影、B 长度和 B 的全部字节。B 变化时重建并替换模板。每次调用复制模板，再用当前 A 与 Za 覆盖动态区域，产出独立的 TX 快照。零点填充、B 的有符号字节表示和工作顺序与直接构包一致。模板生命周期限定在 kernel 实例内，调用执行期间持有快照所有权。

测试域允许在固定形状内使用边值、随机或修改后的 B，以验证字节与整数规则。它未将运行期 B 的内容认定为生产模型权重，也未完成 M00-IF-007 的全部模型/库/驱动/bitstream 身份匹配；因此不能把 shape 和 schedule 匹配当作生产模型身份通过。

在取得数据指针之前验证 dtype、rank、每维精确值及元素数。禁止把负维度、元素数乘法溢出、另一投影的 B、非标量零点或不支持的 Tensor 送入 backend。ORT 在模型加载或 Run 输入检查时先行拒绝 dtype/shape 也符合零 backend 调用要求。

## 3. 共享接口和所有权

命名空间为 `asr::fixed`；`PreparedJob` 沿用 `asr::hal`。共享头不包含 ORT 或 Linux 头，声明如下；私有同步实现不属于公共结构布局。

```cpp
struct RunIdentity {
    std::uint64_t capture_epoch, stream_generation, chunk_sequence;
};
struct CallIdentity {
    RunIdentity run;
    std::uint64_t invocation_sequence;
};
class RunContext {
public:
    explicit RunContext(RunIdentity);
    RunIdentity identity() const noexcept;
    void cancel() noexcept;
    bool cancelled() const noexcept;
    bool wait_cancelled_until(std::chrono::steady_clock::time_point deadline) const;
};
enum class BackendStatus {
    success = 0, error = 1, cancelled = 2, timeout = 3, offline = 4
};
struct BackendResult {
    CallIdentity identity;
    BackendStatus status;
    std::uint32_t raw_status;
    std::size_t completed_works;
    std::string schedule_sha256;
    std::vector<std::uint8_t> output_le;
};
class Backend {
public:
    virtual ~Backend() {}
    virtual BackendResult execute(const asr::hal::PreparedJob &,
                                  const CallIdentity &,
                                  const RunContext &) = 0;
};
```

RunIdentity 的 capture_epoch、stream_generation 非零，chunk_sequence 可以为 0。构造 RunContext 时拒绝非法身份；身份之后不可变。cancel 为单调且幂等的线程安全请求，不能清除后复用旧对象。invocation_sequence 在 Registration 生命周期内从 1 单调分配，不能随 begin/end 重置；即将耗尽时在 backend 调用前失败，不允许 u64 自然回绕。失败尝试可以消耗序号，测试不要求错误调用后序号连续，只要求非零且不重用。

进程内后端可使用 `wait_cancelled_until` 观察同一 context 的取消边沿。Worker 的绑定顺序与等待契约见 [RunContext 取消联动](M4_RUN_CONTEXT_CANCEL.md)。

CallIdentity 的序号作用域是对应 Registration，不是已经实现的全局 M5 job token。并发使用多个 Registration 时，caller 为活动 run 分配不同的 RunIdentity；共享 backend 不得把缺少 Registration 作用域的裸 sequence 当作全局缓存键。本片不建立可延迟回调的 token 路由器。

execute 的三个引用只借用到本次 execute 返回或抛异常。backend 在这之后不得继续读写 job、借入 context 或返回结果的存储；不在后台保留原 Tensor 指针。功能 host backend 本身同步执行。共享 Backend 对象如被不同 Registration 使用，须自行保证并发安全；本片 host 实现使用调用局部数据和只读元数据。

BackendResult 通过值返回拥有完整输出 bytes；后续释放或修改 backend 的内部工作区不影响该 vector。只有经过 §5 核验后才读取 output_le。非 success 的 bytes 不允许当作部分输出发布。

显式 host factory 位于 `host_projection_backend.h`：

```cpp
namespace asr { namespace hal {
std::shared_ptr<asr::fixed::Backend> make_host_projection_backend();
} }
```

调用方必须主动将 factory 结果传给 Registration。没有默认 backend、环境变量自动切换或失败后的 CPU fallback。

## 4. ORT 注册、run 与控制边沿

`fixed_projection_op.h` 包含 ORT 头，并声明 `asr::fixed::Registration`：

```cpp
Registration(Ort::SessionOptions &, std::shared_ptr<Backend>);
~Registration();
void begin_run(std::shared_ptr<RunContext>);
void end_run();
// Registration 不可复制。
```

空 backend 构造为 `std::invalid_argument`，空 run context 同样拒绝。注册对象、domain 和 op 必须活到使用它们的所有 Session 与 SessionOptions 销毁之后；kernel 保持所需 backend/state 的有效引用。Registration 析构不是取消或强制终止仍运行 ORT 的接口，外层必须先结束 Run 和 Compute 借用，再销毁 Session/Options/Registration。

一个 Registration 同时绑定一个 run，由外部唯一 owner 按 `begin_run → Ort::Session::Run → end_run` 使用。所有退出，包括 Run 抛异常，均执行 end_run。begin_run 重入、end_run 无活动绑定、end_run 时仍有 Compute 借用均为 `std::logic_error`，并保持原绑定不变。caller 不能利用两个 Compute 之间暂时 borrow=0 的间隙提前 end_run；它必须等整个 ORT Run 返回。

begin_run 允许已 cancelled 的合法 context，以便明确表达提交前取消。Compute 在 Registration 的共享同步域中取得当前 context 的强引用及唯一 CallIdentity；不依赖调用者线程 TLS，不设置进程全局“当前 job”。未绑定 run 的 Compute 返回 ORT_FAIL。Compute 退出所有路径均归还借用；end_run 后可释放其绑定引用。两处固定节点在同一次 Run 中共享 RunIdentity，但具有不同 invocation_sequence。

取消可来自任意控制线程，只操作 RunContext，不销毁 ORT、修改 Tensor 或调用 sherpa。Compute 校验输入后检查一次取消；完成 PreparedJob 后、execute 前再检查。任何一次已见取消则不调用 backend。执行前最终检查是本次同步 backend 调用的许可边沿：在它之后才到达的取消可以与已经许可的 execute 并行，不能反称该调用未获许可。

execute 期间不持有 Registration 或 RunContext 的控制锁。取消不承诺强制中断任意第三方同步 backend；本片 host backend 在有界 work 间检查 cancelled 并可以尽早返回 cancelled。受控测试 backend 可保持 gate，直到测试明确释放；这种 gate 不是 provider 挂死的模拟证据。

健康结果通过 §5 检查后，先解码为私有完整 INT32 数组，并取得、校验 ORT output span；此时尚未写 ORT 输出。然后在 RunContext 中与 cancel **共用一个短 mutex** 做最终 commit 检查。该决定是 Compute 的成功线性化边沿：

- cancel 先取得同步域：该健康候选返回取消失败，预分配 ORT 输出的原字节保持不变。
- commit 先取得同步域：锁外执行完整、不分配且不抛异常的 memcpy，然后本次 Compute 返回成功；之后的取消不倒改此决定。
- backend 的真实错误、异常或结构不合法结果优先于同时取消，保留其分类与原始诊断。

不能在此锁内执行 backend、分配大 buffer、整体 Tensor copy 或等待。所有可能失败的解码、分配、ORT API 调用和 span 校验均在 commit 之前；许可之后只执行已验证范围的整段 memcpy 和成功返回，不再做可能失败的验证、日志或分配。更高层 M4 Run/文本发布仍须按 M04-TM-201 再检查当前 generation/control；Compute 先成功不能授权后来被废弃的整流结果发布。本片尚未实现该文本层。

## 5. Compute 步骤和错误协议

顺序为校验当前输入 → 借用有效 run / 分配 CallIdentity → 检查取消 → PreparedJob → 再检查取消 → execute → 结果核验 → 私有 INT32 解码及 ORT span 获取/校验 → commit → 无失败复制与成功返回。

输入验证与 run 借用可以在内部先取得只读 metadata，但任何失败路径不得调用 backend；若同一调用既有非法输入又有预先取消，输入错误归为 invalid_input。原 Tensor 保持稳定至 PreparedJob 构造结束；此后功能 backend 仅从自有 TX 快照读数据。

返回结果按下列顺序核验，不能先看 success 就复制：

| 顺序 | 必须成立 / 否则 |
|---|---|
| 1 | status 是五个已定义枚举之一；未知值为 protocol |
| 2 | 全部 CallIdentity 字段与本次调用相同；不匹配为 protocol，不接受另一 chunk/call 的输出 |
| 3 | schedule_sha256 与 PreparedJob 的完整 64 位小写十六进制字符串相同；不匹配为 protocol |
| 4 | 非 success：保留其分类与 raw_status，停止输出处理；completed_works/output_le 仅为失败诊断，不代表可消费数据 |
| 5 | success：raw_status=0、completed_works 精确等于 work_count、output_le 长度精确等于 aggregate_bytes；任何不符为 protocol |
| 6 | 逐元素从 LE bytes 解码到私有完整 INT32 数组；分配/取得精确 Y 形状的 CPU I32 ORT 输出并核验完整 span，但不写其内容；之后才申请最终 commit 许可 |

禁止将 vector 的 byte 指针直接 reinterpret_cast 为可能未对齐或与 host 端序不符的 int32 指针。结果的有符号转换应按明确的 32-bit 二进制补码数值完成，避免借实现定义的无符号大值强转来声明跨平台等价。

本片全部失败判定在 ORT 输出首写之前完成，因此受控失败或取消不会改变 caller 合法预分配 output span 的 sentinel。已经取得 commit 许可后不可再返回取消失败：执行无失败 memcpy 后成功，上层再按 run/control 抑制已经废弃流的结果。此规则依赖已验证、存活且不被 caller 并发修改的合法 ORT CPU 输出范围，不声称恢复进程崩溃或非法内存写入。ORT 可能已分配了输出对象，失败时其生命周期仍由 ORT 管理。

| 情况 | ORT code / 稳定文本分类 |
|---|---|
| Tensor 类型、维度、字节/元素数、零点不支持 | ORT_INVALID_ARGUMENT，`asr.fixed/invalid_input` |
| Compute 无活动 run | ORT_FAIL，`asr.fixed/no_run` |
| 控制取消或 backend cancelled | ORT_FAIL，`asr.fixed/cancelled` |
| backend error / timeout / offline | ORT_FAIL，分别 `asr.fixed/backend_error`、`backend_timeout`、`backend_offline` |
| backend 抛 std::exception 或未知异常 | ORT_FAIL，`asr.fixed/backend_exception`；可用时保留 what() |
| result 枚举、身份、hash、计数、长度或成功 raw 不合法 | ORT_FAIL，`asr.fixed/protocol`，注明 status/identity/schedule/work_count/output_bytes/raw_status 的实际不匹配项 |
| adapter 分配、序号耗尽等资源问题 | ORT_FAIL，`asr.fixed/resource` |

backend 的任何非 success 结果文本包含 `raw=0x%08x`，使用八位小写十六进制；cancel control 本身没有虚构 raw 硬件状态。backend 抛 invalid_argument 仍属于 backend_exception，不能误称为 ORT 输入校验失败。catch 边界保证 C++ 异常不越过 ORT C ABI；原始错误不被 context 归还或析构覆盖。

上表 code/分类约束本片 Compute 返回。ORT 在加载非法图或检查 feed 时已拒绝的输入保留 ORT 自身 code/text；独立测试须记录拒绝发生的位置，并确认 backend 次数0，不要求 ORT 内建错误带本片前缀。

本协议没有 WAIT_EXPIRED/PENDING。同步 backend 返回必须是本片定义的已结束调用；要接真实 M5 wait/cancel_and_drain、OFFLINE 但仍 pin 的资源，需要后续拥有独立资源对象的 adapter，不能扩充错误字符串来绕过此边界。

## 6. Host backend 的真实包执行

host backend 从 PreparedJob 取得 Projection、schedule、完整 TX、每个 Work 和 copy_row；从同源生成元数据取得 PARAM 和 A/B 段、tile extent、有效 K。不能读取保存的原始 ORT Tensor 或直接对输入矩阵计算后跳过包。

每个 work 以 PARAM 的 Za 初始化数学上下文，按生成段顺序取 U8 A、S8 B，计算有效坐标 `sum((A-Za)*B)`。INT64 中间值与最终 I32 范围逐元素检查。无效 A/B 的填充值、段偏移、有效 K、slot 与 packet 范围按 M3 包合同使用；TX slot 对齐尾部不是 operand。不同 work 不保留旧部分和。

每个成功 tile 形成紧凑的 `m_valid*n_valid*4` LE bytes，按生成 output copy plan 逐行复制到本次调用私有 aggregate。所有 offset、length、乘加范围必须在对应 TX/tile/aggregate 内；不允许用 malformed table 访问越界内存。所有 work 成功且整个 aggregate 完整后返回 success、completed_works=work_count、匹配身份/hash、raw_status=0。

host backend 直接调用也先校验 CallIdentity：capture_epoch、stream_generation、invocation_sequence 非零，完整 RunIdentity 与 RunContext.identity() 相同；不满足先抛 std::invalid_argument，即使 context 已取消。有效请求在进入执行时或各 work 边界观测取消，返回 cancelled、匹配身份/hash、raw_status=0、completed_works 为已完成数，output_le 为空。任何失败不能将已完成的前几个 work 拼成成功响应。

表、packet 或 copy 范围等不变量失败抛 std::runtime_error 或其具体标准派生；I32 溢出抛 std::overflow_error；分配异常原样传播。ORT adapter 将这些 execute 异常映射为 backend_exception，功能 backend 不编造真实 DMA 状态。功能 backend 的实现细节不成为独立数值 oracle。

factory 与 Registration 均不打开 `/dev/asr-staging`、访问 CSR 或触发 DMA。profile 只证明固定包到完整整数输出的软件数据通路。

## 7. 独立测试与证据

对应 M04-IF-002/003、M04-TM-001/006/201、M04-ERR-201、M00-IF-007/015、M5.S04；以 T-RUNTIME-01/02 的后端子项及 T-RUNTIME-03 的受控事件子项登记，不关闭完整 P5-001 或 G4。

数值测试的原矩阵 oracle 使用 A/B/Za 的独立 INT64 dot；打包 oracle依据 M3 原始 schedule/段与坐标计算。不得从功能 host backend 输出反向生成预期。测试可另写从 packet 解码的 backend 以检查注入，但至少一次真实 ORT 流程须使用功能 factory，证明交付代码能执行完整路径。

| 测试组 | 至少覆盖 |
|---|---|
| 真实 ORT 两投影 | 两个精确单节点测试图或等价真实调用；每投影 96 work、6,144 I32 全元素比较；记录真正 Compute/backend 次数 |
| 已归档输入 | P1-005 捕获 A/B/Za 与 P1-006 对应 TX/RX/copy plan 全字节核对；动态 Za、重复运行不能残留旧参数 |
| 整数边界 | Za=0/255，A/B 有符号边界和非均匀数据；固定范围内 INT64 oracle 与完整输出逐元素相同 |
| 输入拒绝 | dtype、rank、每维、混搭投影、非标量 Za/Zb、Zb 非0；有效 ORT 层错误且 backend 次数0 |
| 结果拒绝 | 未知 status、全部 identity 字段逐一错、schedule错、success raw非0、work少/多、短/长 bytes；均没有成功返回 |
| 后端故障 | 五个status、std异常/未知异常；错误与cancel同拍时真实错误优先，文本保留分类与raw |
| 控制 | 预cancel零execute；backend受控gate中cancel并最终返回healthy→取消失败且ORT sentinel不变；健康完成→成功后再cancel不倒改已成功调用 |
| 共享生命周期 | Run在不同于begin_run的线程执行；缺context、重复begin、活跃borrow时end拒绝；异常退出后借用清零，可正常end及绑定下一run |
| 隔离和快照 | 修改原A/B/Za不改变已构造job；两次调用输出存储独立；两个Registration相同形状不串identity；无默认backend或设备打开 |

测试 gate 的释放由测试线程控制，具有有限 watchdog，所有线程 join 后才销毁 Session、Options、Registration 或 backend。仅使用预期 gate，不把任意永久阻塞当成完成的取消验收。

本地主机真实 ORT 执行与 ARM32 编译/链接、QEMU 或开发板执行分别报告。已存在的 ARM32 AddOne 或 CPU 模型证据不等于本片目标执行；当前本片不要求接板，也不恢复 PL。接双投影完整模型、sherpa stream 错误重建和真实设备 executor 分别形成后续证据。

每轮保存 profile/config/bundle/schedule/生成头/功能源码/独立测试 hash、ORT/编译器运行时、模型文件、命令、退出码与日志到新的 `reports/P5-001/<run_id>/`；构建放 build。单节点图必须明确新测试域，不能覆盖原图或 reference 改图。用例全部通过才报告 P5-001a；测试存在、DLL加载或静态编译不能代替真正的 Compute 调用。
