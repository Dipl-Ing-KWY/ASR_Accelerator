# P3-005 M5.S08 Audio SG Period 所有权核心

> 2026-11-24 · `m5-audio-period-core-v1` · Proposed 内部实现合同 · 合成测试 `deployable=false`
>
> 本次实现和验收只包含 Linux 与宿主共用的纯 C period 所有权核心。它登记调用方提供的事实，授予一次性 DMA/CPU 所有权许可；不分配内存、不调用 DMAEngine、不操作音频硬件，也不自行创建线程、定时器或引用。独立 SG 板级 adapter 是后续候选，不由宿主通过替代验收。

导航：[M00](../00_INTERFACE_CONTRACT.md) · [M05](../05_SHARED_MEMORY_DMA.md) · [M5.S08](05_SHARED_MEMORY_DMA_IMPL.md#m5-s08) · [M1](../01_AUDIO_CAPTURE.md) · [M2](../02_AUDIO_PREPROCESSING.md) · [音频实施合同](AUDIO_IMPLEMENTATION_HANDOFF.md) · [audio_types.h](../../../ps/include/audio_types.h) · [SG provider 审计](../../../reports/P3-005/20261124-audio-sg-provider-audit/summary.md)

## 1. 范围、依据和不变边界

源码归属 `ps/driver/asr_audio_period.c` 和相邻私有头 `asr_audio_period.h`，保留 M5.S08 文件职责。核心可编译为内核对象或普通 C11 程序：`__KERNEL__` 下使用 u32/u64，宿主使用 stdint 定宽类型，公共别名为 `asr_audio_period_u32/u64`。本头不是 ioctl、共享内存或磁盘 ABI；不修改已有生产 staging UAPI，也不把 C++ `PeriodMetadata`/`PeriodLease` 的内存布局当序列化格式。

本核心落实 M00-IF-002/003/015、M00-ERR-003、M00-TM-201，M05-TM-004/009、M05-ERR-001/201，M01-TM-002/006/007、M01-ERR-002/201，M02 的 period lease 和 epoch invalidation 边界。父规格第 5 节省略 QUEUED 的简写状态链，应以 M05 第 9.5 节的完整链为准，不另造自动 cyclic overwrite 语义。

```text
AVAILABLE → QUEUED → DEVICE → COMPLETE → CPU_OWNED → release → AVAILABLE
                 descriptor obligation ─────────────→ retire/drain
```

descriptor obligation 与 CPU lease 是不同义务。CPU 归还后可能仍须等待旧 callback context 退役；反之 callback 已退出也不能回收尚由 CPU 持有的 slot。core 的 AVAILABLE 表示没有 CPU/DMA 所有权转移占用，不单独保证此 slot 可重新入队，仍须检查 descriptor_ref、epoch 状态及停止证明。

正常 EOF、音频源停止后的完整 period 排空截止点、持续录音的进展期限、实际 Linux file/mmap 生命周期和硬件 adapter 不在首片。本文 STOP 表示中止当前 epoch 并作废未消费数据，不能把它解释为 M1/M2 的正常 EOF。所有生产 P、N、采样率、FIFO、时钟、吞吐和调度余量继续由 profile 与板测确定。

## 2. 执行模型与存储

调用方提供零初始化 state、至少 cfg.slot_count 个 slot storage，以及同长度只读 slot_config 数组，并先验证实际数组容量及 N×元素大小可表示。state/slot 对象在 callback、lease 或观察者仍可引用时不得覆盖或释放。init 成功后核心复制配置和每 slot 的 allocation 身份；不借用随后可能改变的配置表。slot storage 的布局由实现维护，功能验收通过公共 API/view 和独立模型检查。仅对有限公开调用难以到达的 u64 算术极限，可在单独标注的宿主白箱边界测试中，从已初始化合法对象准备计数边界；期望仍按本合同独立推导，不把这类注入称作完整公开 API 可达性证明。

所有调用由调用方同一 pool 锁串行；查询使用同一锁或等价一致快照。core 无锁、无原子操作、无动态内存、无 buffer/descriptor 指针、无 Linux 类型依赖。Linux adapter 和宿主 executor 自行实现内存、对象引用、provider 和时钟事实。返回 OK 只表示该状态动作被受理，不等于收到健康 period，也不等于可以直接 free。

调用方选择的有界 N 决定扫描和锁持有成本：acquire 寻找 expected、账本汇总和 invalidation 至多扫描 N 个 slot；初始化的 handle 唯一性检查可为 O(N²)。不能声称 callback/core 操作均为与 N 无关的常数时间。生产 N、锁延迟和可支持采样负载仍须测量，不能从合成小池外推。

queue 先保留一个逻辑 descriptor obligation，再允许 executor 建立或提交真实 descriptor。bind_cookie 在实际提交取得有效 cookie 后登记；device 是该 period 可以交给 DMA 的一次许可，须先于可能触发 callback 的实际 issue。callback 可能在 issue 返回前执行，因此完整身份、context 引用和 DEVICE 状态必须已可见。只有 device 返回 OK 才取得新许可，DUPLICATE 绝不授权再次 issue。

正常副作用只由 executor 提交。停止时在短 guard/锁内封闭新许可、保留已许可动作和 stop ownership，锁外停止源、终止 DMA、同步 callback/IRQ、清 stream/FIFO/半 period。已许可动作属于停止方必须等待退出的 executor；不能持 pool spinlock 等待 provider。独立监督通过 tick 提供时间，即使 provider worker 被阻塞也应继续执行。

## 3. 配置、身份和输出结构

以下代码用 u32/u64 表示上述 portable typedef。结构均使用命名字段访问，不承诺 sizeof/偏移为外部 ABI。

```c
struct asr_audio_period_cfg {
    u32 slot_count, period_samples, sample_rate_hz, valid_bits, min_ready;
    u64 recovery_budget_ns;
};
struct asr_audio_period_slot_config {
    u64 buffer_handle, allocation_generation, capacity_bytes;
};
struct asr_audio_period_id {
    u64 capture_epoch, sequence, allocation_generation;
    u32 slot;
};
struct asr_audio_period_lease_id {
    struct asr_audio_period_id period;
    u64 serial;
};
struct asr_audio_period_lease {
    struct asr_audio_period_lease_id key;
    u64 buffer_handle, offset_bytes, length_bytes, first_sample_index;
    u32 sample_count, sample_rate_hz, valid_bits, flags;
};
struct asr_audio_period_event {
    struct asr_audio_period_id id;
    u64 cookie, actual_bytes;
    u32 outcome, raw_status;
};
struct asr_audio_period_view {
    u64 capture_epoch, next_sequence, expected_sequence, recovery_deadline_ns;
    u32 phase, epoch_valid, closing, reason, first_reason, raw_status;
    u32 stop_proofs, slot_count, available_slots, queued_slots, device_slots;
    u32 complete_slots, cpu_owned_slots, descriptor_refs, lease_refs;
    u32 reusable_slots, release_allowed;
    u64 published_periods, released_leases, stale_events, duplicates, conflicts;
};
struct asr_audio_period_slot_view {
    struct asr_audio_period_id id;
    u64 buffer_handle, capacity_bytes, cookie, lease_id, actual_bytes;
    u32 state, descriptor_ref, completion_seen, completion_valid;
    u32 lease_active, reusable;
};
```

cfg 在一个 pool 实例的生命周期内固定：N=slot_count>0、P=period_samples>0、4P<=UINT32_MAX、sample_rate_hz>0、1<=valid_bits<=32、1<=min_ready<=N、recovery_budget_ns>0。乘法先在足够宽的类型中检查，不允许 u32 先 wrap。每 slot 的 handle/generation 非零，handle 在 pool 内唯一，capacity>=4P。handle 只是一项不透明 allocation 身份，不是 CPU 或 DMA 地址；core 的 payload offset 固定为 0，adapter 可把 handle 映射到真实 allocation 内已验证的 payload slice。

capture_epoch 由 M5 分配，非零、严格大于本实例已使用值；它独立于 accelerator device_epoch 和 M4 stream_generation。每健康 epoch 的 sequence 从 0 按 queue 顺序预分配，不能按 IRQ 到达顺序分配。allocation_generation 属于真实 allocation 生命周期，不能因换 capture_epoch 改写旧 lease 的 generation。callback 固定持有提交时 pool/context 引用和完整 id+cookie，不能查全局“最新 slot”再补身份。

lease serial 在整个 pool 实例中单调非零、每次成功 acquire 新分配，不随 epoch 清零。所有 u64 身份禁止回绕。sequence 分配前同时检查 sequence 可递增，以及完整半开区间 `[sequence*P, sequence*P+P)` 的 end-exclusive 可表示；不能仅检查首样本乘法或最后样本。等价的分配界为 `sequence <= (UINT64_MAX-P)/P`，并检查 sequence 自身的下一值。P=3、sequence=UINT64_MAX/3 必须拒绝。lease serial 可使用 UINT64_MAX 作为最后一个唯一值，下一次 acquire 才耗尽。queue/acquire 的运行期身份/索引耗尽返回 EXHAUSTED、作废当前 epoch 并进入 COUNTER 恢复，不产生 output 或 wrap 身份；普通容量不足为 BUSY，不是 EXHAUSTED。外部传入的非递增 epoch 返回 STALE；UINT64_MAX 可作为最后一个新 epoch，但之后不得回绕。实例销毁后仍有旧引用时，不能仅把相同内存清零当新服务。

健康 acquire 输出：sample_count=P、length_bytes=4P、offset_bytes=0、first_sample_index=sequence*P、rate/W 来自 cfg、flags=0。该公式依赖当前 epoch 未发生源错误，不能证明 ADC 没丢样。非健康 period 不通过设置某个 flag 继续作为 DATA 发布；invalid reason 经独立控制路径送往 M2/M4。

## 4. 枚举、返回码与时钟

以下名称统一加表内前缀，枚举 tag 使用 `asr_audio_period_` 对应名称；数值仅为内部 C 合同。

| 前缀 | 值 |
|---|---|
| ASR_AUDIO_PERIOD_RC_ | OK=0, INVALID=1, STALE=2, DUPLICATE=3, CONFLICT=4, BUSY=5, EMPTY=6, EXHAUSTED=7, OFFLINE=8, CLOSED=9 |
| ASR_AUDIO_PERIOD_PHASE_ | STOPPED=0, PREPARING=1, RUNNING=2, RECOVERING=3, OFFLINE=4, CLOSED=5 |
| ASR_AUDIO_PERIOD_SLOT_ | AVAILABLE=0, QUEUED=1, DEVICE=2, COMPLETE=3, CPU_OWNED=4 |
| ASR_AUDIO_PERIOD_EVENT_ | OK=0, ERROR=1, ABORTED=2 |
| ASR_AUDIO_PERIOD_REASON_ | NONE=0, STOP=1, CLOSE=2, DMA=3, LENGTH=4, OVERFLOW=5, FRAME=6, CLOCK=7, PROTOCOL=8, CONFLICT=9, COUNTER=10, STOP_TIMEOUT=11 |
| ASR_AUDIO_PERIOD_PROOF_ | DMA_QUIET=1, SOURCE_QUIET=2, STREAM_CLEAR=4, CALLBACKS_DRAINED=8, EXECUTOR_QUIET=16, ALL=31 |
| ASR_AUDIO_PERIOD_READY_ | DMA_ARMED=1, SOURCE_CONFIGURED=2, CONSUMER_READY=4, ALL=7 |

INVALID 表示 null、结构/枚举/slot 范围非法、零必要身份、非法 mask 或时间回拨，整个 state 和所有输出不变。STALE 表示结构正确但身份/cookie 不匹配，或失效 epoch 的完成；只增加饱和 stale_events，不推进当前时钟。DUPLICATE 拒绝重复动作，同时可推进当前合法时间；不能据它再次 issue、acquire、release 或 put。CONFLICT 是已识别对象的矛盾事实，锁存原因并使 epoch 失效，并非无副作用的参数错误。

BUSY 表示阶段/所有权/预挂深度不足，包括全部 slots 占用、AVAILABLE 但 descriptor_ref=1、重复 init，以及 RECOVERING 时 acquire。EMPTY 仅表示健康 RUNNING 中没有可按 expected sequence 授予的完整 period。OFFLINE/CLOSED 表示新工作的准入被封闭；合法旧 lease 归还不受这两种准入拒绝。只有 OK 写入 queue/acquire 的输出；所有其它返回保持输出原值。诊断计数达到 UINT64_MAX 饱和，不与身份计数的拒绝回绕混同。

全部 mutator 的 now 为调用方同一单调时钟 ns；相同 now 的多次串行调用合法，锁内调用顺序是观察顺序。先验证结构及 `now < last_now`，再校验身份；回拨 INVALID 完全无变更。合法 stale 只记诊断，不更新时间；有效当前动作及合法旧 lease 归还才更新时间并裁决恢复期限。observe/observe_slot 严格只读，不驱动 tick。

核心只维护恢复期限：首次 invalidation 的 `recovery_deadline=now+recovery_budget`，`now>=deadline` 超期。加法溢出立即 OFFLINE/reason=COUNTER，保留 first_reason/raw 和所有资源义务。正常超期为 OFFLINE/reason=STOP_TIMEOUT。first_reason/raw 保留首次 invalidation 原因，后续错误/重复 stop 不重设期限或替换首因。源时钟停止、无 period 进展等监测由 adapter 提供 CLOCK/PROTOCOL invalidation，不能从本核心的 tick 通过宣称已验证音频实时进展监督。

## 5. 纯 C API 与状态规则

函数统一前缀 `asr_audio_period_`，返回 `enum asr_audio_period_rc`；observe 返回 void。s 为非 const state 指针，cfg/config/id/event/key 输入为 const 指针，out 为输出指针。now 类型为 u64。

| API | 准确作用与前置 |
|---|---|
| init(s,cfg,slots,slot_configs,now) | 要求零初始化且未 initialized；一次验证所有配置后提交。成功 STOPPED、epoch=0、全 AVAILABLE、stop_proofs=ALL、无引用、release_allowed=1；已 initialized 返回 BUSY，完整对象不变 |
| begin_epoch(s,epoch,now) | epoch=0 为 INVALID；非零但不大于旧值为 STALE，只记诊断。严格新 epoch 仅可在未 closing 的 STOPPED 接受，且无 lease/descriptor 的可用 slot 至少 min_ready。成功 PREPARING、epoch_valid=1、next/expected=0、清本 epoch 原因/证明/期限；保留旧 CPU lease 身份及 lifetime 诊断。准备不足 BUSY，不消费新 epoch |
| queue(s,slot,now,id_out) | 仅健康 PREPARING/RUNNING；slot 必须 AVAILABLE 且 descriptor_ref=0。分配下一 sequence、绑定本 epoch/generation、进入 QUEUED，建立一个 descriptor obligation。一个 slot 不能重复入队 |
| bind_cookie(s,id,cookie,now) | 当前 QUEUED，登记真实非零 cookie；相同绑定 DUPLICATE，改变已绑定 cookie 为 CONFLICT 并恢复，不覆盖旧值 |
| device(s,id,now) | 当前 QUEUED 且已绑定 cookie，转 DEVICE；是该一次真实 issue 之前的许可。当前已 DEVICE 的重复为 DUPLICATE；其它相位 BUSY，不授权重发 |
| run(s,epoch,ready_proofs,now) | 当前 PREPARING，ALL ready 及至少 min_ready 个 DEVICE slot，转 RUNNING；合法 partial 为 BUSY，未知 bit INVALID。相同健康 RUNNING 的完整重复请求 DUPLICATE |
| complete(s,event,now) | 登记该 id/cookie 的真实来源事实；正常 DEVICE/RUNNING、OK 且 actual=4P 才转 COMPLETE。错误/长度问题作废 epoch，见第 6 节 |
| acquire(s,now,lease_out) | 仅健康 RUNNING；找到当前 expected 的 COMPLETE 才原子转 CPU_OWNED、分配唯一 serial、expected++、published_periods++。其它已完成后序暂存，前序未到返回 EMPTY |
| release(s,key,now) | 按 key 原 id+serial 校验 CPU_OWNED lease，允许旧 capture_epoch。归还一次，转 AVAILABLE、lease_refs--、released_leases++；descriptor obligation 独立，仍在时不准重挂 |
| retire_descriptor(s,id,now) | 调用方已实际同步该成功完成 context 后，归还其 descriptor obligation 一次；并非调用 provider。匹配的 obligation 已归还时先返回 DUPLICATE；否则无历史已接受 OK/4P completion 为 BUSY。即使随后 epoch 失效，先前成功完成的 context 仍可按原 id 退役，不能用已被清除的 completion_valid 否定历史完成 |
| invalidate(s,epoch,reason,raw,now) | reason 仅 1..10；匹配当前 epoch，立即关闭发布/新 DMA 许可并进入恢复。重复已有 invalidation 返回 DUPLICATE、保留首因/期限，仍裁决当前时间 |
| close(s,now) | 锁存 closing；活 epoch 走 CLOSE invalidation，STOPPED 直接 CLOSED；OFFLINE 不改回正常。重复 close 为 DUPLICATE。仍允许归还旧 lease/迟 proof |
| tick(s,now) | 独立提供时间，RECOVERING 到期发布 OFFLINE，不操作硬件或释放对象 |
| stop_proof(s,epoch,mask,now) | 当前恢复/隔离的真实停止事实；累计合法 partial。ALL 后按第 7 节回收非 lease 所有权；0/partial/repeat 均 OK，未知 bit INVALID；已经安全 STOPPED/CLOSED 的相同 epoch 重复证明亦幂等 OK |
| observe(s,view_out) | void，一致只读全池快照 |
| observe_slot(s,slot,slot_view_out) | OK 返回只读 slot 快照；非法输入 INVALID，输出不变 |

run 是软件允许源启动的边沿，READY_DMA_ARMED 来自真实 adapter 证据，不由 DEVICE 许可计数冒充。READY_SOURCE_CONFIGURED 表示格式/时钟/FIFO 等实际准备完成；READY_CONSUMER_READY 表示旧流退出 ACK 和新 stream READY 等外部条件成立。adapter 向上层报告 start 成功，仍须等待 M1 对匹配 epoch 的真实 RUNNING 应答。核心的 RUNNING 不是该硬件应答。

新 queue、device、run、acquire 在 RECOVERING 返回 BUSY，在 OFFLINE 返回 OFFLINE，在 CLOSED/closing 拒绝新工作。begin_epoch 在非 STOPPED 拒绝；新 epoch 不得等于或小于已使用 epoch。错 epoch 的控制请求不能清除当前状态。旧 lease/descriptor 的归还按 slot 中仍保留的身份判断，不能先用当前 capture_epoch 一刀切拒绝。

## 6. 完成、乱序与 epoch invalidation

event 必须有非零 epoch/generation/cookie、合法 slot 和 outcome。ERROR/ABORTED 的 actual_bytes=0；OK 的 actual_bytes 可为实际观测的任意 u64，包括 0，用于识别短包，不能把短包当结构 INVALID 而继续健康 epoch。raw_status 是诊断，不代替实际长度/身份检查。

在健康 epoch 中，匹配 DEVICE 的首个 OK/4P 进入 COMPLETE，completion_seen=completion_valid=1。首个 OK 短/长包、ERROR 的输入被受理返回 OK，但分别以 LENGTH/DMA 立即 invalidation；不能因为 complete 返回 OK 就授予 CPU lease。仍在 QUEUED、或 PREPARING 尚未获源运行许可时的匹配完成返回 CONFLICT、原因 PROTOCOL，必须恢复。健康 RUNNING/DEVICE 中首个意外 ABORTED 是已接受事实，返回 OK 并以 PROTOCOL 恢复；恢复/旧 epoch 的合法 callback 只记录 STALE，不再发成功或覆盖原因。

已经接受的规范化完成按 id/cookie/outcome/actual_bytes 比较；同一事实重复 DUPLICATE，不重复完成或增加发布次数，raw_status 的诊断变化不制造冲突。相同身份发生不同长度/outcome 等矛盾为 CONFLICT，保留首份事实并使当前 epoch 失效。完整身份或 cookie 错误只 STALE；不能因旧 descriptor 的错误把新的 epoch 作废。callback/context 的实际引用仍由 adapter 归还，STALE 不是释放新对象的命令。

顺序由 queue 分配，发布由 expected 决定。例如 2、0、1 顺序完成：第一次 acquire 为 EMPTY；完成 0 后先授予 0；1 未完成时仍 EMPTY；随后依次 1、2。slot 在池中的下标与 sequence 无必然关系，release 后重挂会取得新 sequence 和新 cookie。

任何有效源 OVERFLOW/FRAME/CLOCK、短包、冲突或 abort invalidation 都使该 epoch 尚未授予的 COMPLETE 无效；不能跳过坏 period 或靠 seq*P 拼接余下数据。QUEUED/DEVICE/COMPLETE 状态可作为尚待停止的账本保留，但 completion_valid 清零、acquire 不再成功。先前已经授予的 CPU lease 保留原地址和唯一归还权，该 slot 不能换 generation、重挂或覆盖。

错误和 acquire 的竞争以同一锁线性化：错误先到则不授予；acquire 先到则形成必须保留的旧 lease，但随后 epoch invalidation 栏栅仍禁止把尚未提交的旧音频发布为新流。若一次硬件事实快照同时包含源 fault 与 completion，adapter 必须先 invalidation，不能按任意数组顺序先发布。core 不控制 M2 的线程和输出队列，adapter/协调器必须以 release/acquire 等价同步传递 invalidation。内存 lease 仍存在与语义上允许继续发布 DATA 是两回事。

有效旧 lease 的第一次 release 返回 OK，包括 RECOVERING、OFFLINE、CLOSED 和新 epoch 已开始。重复同一尚保留 identity/serial 的已归还 key 返回 DUPLICATE，不能再 put；slot 已绑定新 sequence/epoch 后的旧 key 返回 STALE。serial 不匹配、allocation_generation 不匹配同样 STALE，不撤销当前 lease。序号 0 合法，epoch/generation/serial 0 非法。

## 7. 停止证明、独立监督与旧 lease

| proof | 必须已经真实成立 |
|---|---|
| DMA_QUIET | 受影响 Audio DMA 不能再读写旧 payload/descriptor 内存；固定 provider 需 terminate/synchronize 及实际停止读回，不能只看返回 0 |
| SOURCE_QUIET | 音频捕获已停止产生新样本或已在约定边界隔离；M1 STOP 应答本身不能证明 DDR 已停写 |
| STREAM_CLEAR | 旧 AXIS pending、FIFO 两域和半 period 已协调清理，下一 epoch 不再出现旧样本；不能在 stalled beat 上擅自撤销 valid |
| CALLBACKS_DRAINED | 该 epoch 所有真实 callback/IRQ context 已同步，旧 descriptor 不会再访问将复用的 slot/context |
| EXECUTOR_QUIET | 已许可的 submit/issue、复制/适配和配置动作均已退出，不会在停止后重新启动 DMA |

这些 proof 是调用方提交的事实，不是可由用户态任意设位的开关。任一缺失时不回收 QUEUED/DEVICE、不重挂旧 slot、不 free。core 只能检查 mask/身份与状态，不能替调用方证明硬件真相。

stop_proof 累计 OR，ALL 到齐后清旧 descriptor obligations，将非 CPU_OWNED slot 归 AVAILABLE；仍持有 CPU lease 的 slot 原样保留，lease_refs 不因 reset 清零。若未到恢复 deadline，phase 转 STOPPED，或 closing 时转 CLOSED。只要足够无 lease/descriptor 的 slots 满足 min_ready，就可在 STOPPED 准备新 epoch；旧 lease 持有的地址继续排除在新队列外。不足则 BUSY，不能强行复用，也不应自动假报源 overflow。

ALL 与 deadline 同边沿采用保守规则：先 OFFLINE，再接收 proof。迟 ALL 可以解除硬件/descriptor 义务；旧 lease 都归还后 release_allowed 可为 1，但 phase 保持 OFFLINE、reusable_slots=0，begin_epoch 仍 OFFLINE。重新上线必须经过外层显式重探测/协调 reset 和新实例，不把迟 provider 返回当自动成功恢复。

release_allowed 仅在 STOPPED/CLOSED/OFFLINE、ALL proof、descriptor_refs=0、lease_refs=0 时为 1，表示 provider/源已经停止且核心已登记的整池义务可释放。它不是逐 slot 授权，不能绕过任一 CPU lease、descriptor ref、epoch 或调用方的其它引用；需要重挂时必须经该 slot 的 queue/device 规则。adapter 仍必须另外确认真实文件、映射、worker、timer、IRQ、device/module 引用全部安全；这个布尔值不执行 free。init 的 ALL 是“尚未把任何对象交给硬件”的初态事实，begin_epoch 后清除，不能沿用旧证明覆盖新工作。

reusable_slots 和 slot.reusable 仅统计 AVAILABLE、descriptor_ref=0，且 phase 为 STOPPED/PREPARING/RUNNING、未 closing 的 slot；RECOVERING/OFFLINE/CLOSED 为 0。available_slots 等五种状态计数只是分区账本，总和始终为 N。descriptor_refs 为每个 queue 建立、尚未实际 drain/retire 的逻辑 obligation 数；lease_refs 等于真实未归还 CPU lease 数。它们不伪称 Linux kref 的总数。

published_periods/released_leases 为实例 lifetime 诊断，epoch 切换不清零；expected_sequence 表示当前 epoch 已授予的顺序前缀。COMPLETE 的数量可包含因 invalidation 而暂留的旧记录，不保证可 acquire。slot 中保留的完成历史和最后 lease key 直到下一 queue 替换，供幂等/旧事件诊断使用，不表示继续拥有 payload 访问权。

Audio 的局部恢复只能影响独立 Audio DMA、音频源和其 stream/FIFO reset，不 reset accelerator M6/M7/M8 或其 DMA。若板级实际共享 reset 无法隔离，须在适配之前报告并重新设计/明确影响；不能用加速器复位悄悄完成本核心的音频 proof。

## 8. 与现有 C++ 音频接口的桥接

adapter 将成功 acquire 的 lease 输出逐字段转换为 `asr::audio::PeriodMetadata`，将 handle 解析为仍被 pin 的 payload 地址，构造 move-only `PeriodLease`。release callback 捕获原 pool 对象引用和完整 lease key，调用核心 release 并归还自己的引用；不得捕获“当前 epoch/slot”的可变全局值。

M2 `PeriodIngest::Consume` 在有效 lease 内复制为独立 OwnedPcm，归还后不再持 DMA 指针做重采样。复制失败/格式错误也须归还一次并通过协调器 invalidation；不修改现有 RAII 的非抛出 release 约定。旧 lease 在 reset 后可完成本地收尾并归还，但其 metadata 不能冒充新 epoch。core 不生成 EOF/RESET_ACK，不创建 sherpa stream，M4 ACK 与真实 DMA 停写证明仍独立。

参数变更不在活动 pool 内改一半格式。首片要求销毁/重新建立已安全结束的 pool 实例来改变 P/Fs/W/N；旧 lease 尚存时保留旧实例和配置。未来支持更细的可变配置必须另行定义版本和容量证明，不能更改正在持有 lease 的 metadata。

## 9. 宿主独立验证

测试输入是显式非部署 fixture，不冻结生产数值。至少使用 P=1、7、64，N=1、3、4 和不同 min_ready，合法 Fs/W 仅用于元数据校验；没有物理采样率测量含义。provider 与 M1 事实由独立脚本/参考状态模型产生，不能使用核心内部状态字段作为期望结果。

| 用例组 | 必需判据 |
|---|---|
| 配置和结构 | 零/超界 P、4P 溢出、N/min_ready、W、重复 handle、零 generation、短 capacity、null、重复 init；失败 state/output 不变 |
| 正常链 | AVAILABLE→QUEUED→DEVICE→COMPLETE→CPU_OWNED；cookie 在 device 前绑定；acquire metadata 精确，release 恰一次 |
| 双义务 | CPU release 先于 descriptor retire 时不能 requeue；descriptor retire 先于 CPU release 也不能 requeue；两者都完成才取得新 sequence/cookie |
| 乱序 | 0/1/2 的全部完成排列、缺前序、slot 下标与 sequence 不同；只发布 expected 前缀，不跳过缺口 |
| 身份与重复 | 错 epoch/sequence/generation/cookie/lease serial、同源重复、冲突长度/结果、双 acquire/release、slot 重用后的旧事件 |
| 完成错误 | 短/长/零字节、DMA ERROR、健康时 ABORTED、QUEUED 或 PREPARING 早完成；整个 epoch 失效，未消费后序不得发布 |
| fault 栏栅 | fault→acquire 拒绝；acquire→fault 保留旧 lease，但语义 invalid；源 OVERFLOW/FRAME/CLOCK 与后续 completion 的顺序组合 |
| 跨 epoch | 持有旧 CPU lease，ALL proof 后仅其它 slots 可入新 epoch；不足 min_ready BUSY；旧 lease 仍能归还，旧 callback 不影响新 epoch |
| 停止和期限 | partial/零/重复/非法 proof；无 callback 仅 tick 到期；ALL 在 deadline 前、恰好、之后；OFFLINE 迟 ALL 和旧 lease 归还可释放但不恢复上线 |
| close 与账本 | close 在 QUEUED/DEVICE/COMPLETE/CPU_OWNED，重复 close、旧 lease 在 CLOSED/OFFLINE 归还；无 double-put，五状态总和 N，refs 与每次动作一致 |
| 整数与时间 | 时间回拨、同 now 串行调用、恢复截止加法溢出；身份/索引不回绕；无法经有限公开调用覆盖的极限明确记录，不伪称已跑到 u64 序号上界 |

本轮测试应给出独立可复跑入口、编译器/平台、实际用例数、退出码和新证据目录。Linux/ARM32 能编译同一核心是可移植性证据；只有宿主事实注入时仍只能关闭 T-DMA-03/04 的逻辑所有权子项，不关闭真实 SG、MIC、压力或生产接入验收。

## 10. 后续独占 SG 板级候选

[provider/IP 离线审计](../../../reports/P3-005/20261124-audio-sg-provider-audit/summary.md)已在 XC7Z020 上核实 AXI DMA 7.1 可实例化 SG=1、仅 S2MM、32-bit AXIS、64-bit memory、32-bit address、16-bit length、无 DRE/Micro，并出现独立 M_AXI_SG、M_AXI_S2MM 和 S2MM IRQ。候选将 descriptor/payload 两个 master 经独立 HP1 路径访问 DDR，控制接 GP0，IRQ 和局部 reset 均独立于 accelerator。地址、SPI、profile/fixture ID、FCLK、N/P 和容量必须在下一份板级 profile/DT 中显式确定，本文不分配生产常量。

P2-001 的[三轮 ADC→PL 短样本复测](../../../reports/P2-001/20261121-es8388-adc-diagnostics/summary.md)已验证 ES8388 配置、256 样本、P=64 的 TLAST/TKEEP 和无掉样快照，且明确保留 DMA→DDR→WAV、采样率实测和长录音未验收。该证据是 M1 硬件前置，不是 Audio SG provider 或 PCM lease 的通过证据。

首板适配可先用可控合成 AXIS32 源代替 MIC，只验证固定 packet、ownership 和错误恢复。每 period 一个 DMAEngine transaction、一个长度 4P 的 SG entry，且该长度不超过 provider 单 segment 上限，避免把多段 residue 误解为单 period 长度。以 `callback_result.residue` 和绑定 descriptor 长度计算 actual=4P-residue，先检查 residue<=4P、结果无错，再与 payload/guard 和真实硬件状态独立交叉验证。不能把 Simple 模式的 S2MM_LENGTH 规则或固定 residue=0 搬到 SG。

固定源码 `build/board/p3_001_boot_image_audit/xilinx_dma.c` 的 SHA-256 为 `62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b`。它从 DMASR.SGIncld 探测 SG；pending batch 的 tail descriptor 和 coalescing 取决于该批描述符数；IRQ 完成路径会直接 start_transfer 下一 pending batch。因而“submit 之后、显式 issue 之前一定不执行”对运行中的 SG 队列并不成立。

候选 adapter 必须在提交前解决该自动启动边界，不能等 callback 才发现尚未绑定 cookie/DEVICE。首个有限合成验证可采用已停/idle 且旧 batch callback/context 已 drain 的分批 staging，源保持门控，完整建立该批所有 cookie/DEVICE/context 后才启动；需按固定源码证明旧硬件 IRQ/pending 不会在 staging 中自动启动新批。单独调用 dmaengine_synchronize 不应被当作通用硬件停机证明。若无法证明，则以已 terminate/reset 并读回 halted 的批次边界建立候选，代价是它不验证无缝持续采集。生产连续追加的安全适配与吞吐必须后续单独设计和测试。

候选板测至少覆盖：正常已知 PCM/长度；持有一个 CPU lease 时耗尽其它可用 slots，确认持有 payload 不变、无未授权 DDR 写入；归还和 context drain 后以新 sequence 重挂；乱序回调的逻辑重放与真实批次轨迹分别报告；故意短 TLAST 使 epoch 失效；旧 lease 跨停机/新 epoch；真实 S2MM terminate/synchronize、CR/SR 停止读回、音频源/FIFO reset 和恢复首包。上游在无 descriptor 时可能仍接受少量 AXIS beat，不能仅凭 TREADY 暂降/某几次握手证明旧内存安全，需以 payload、descriptor 状态和实际停止为准。

发生错误后只停止和复位音频实例。候选与加速器若同 bitstream 共存，需独立记录加速器身份/状态未被音频局部恢复重置；若测试镜像只含音频实例，则不能据此宣称已经实测两者独立复位。真实 MIC 不可背压，FIFO 满时必须 M1 报错并 invalidation；可停的合成源不替代该连续性压力验收。

后续 adapter 必须另交付硬件/DT/固件/provider/profile hash、真实 cookie/residue/IRQ/DDR/guard、停止证明、lease/ref 账本和卸载记录。只有这些实际证据完成后，才能推进 P3-005 的板级 SG 子项；本核心或 Vivado IP 实例化通过不自动完成 P3-005、M5.S08、T-DMA-03/04 或 G4。
