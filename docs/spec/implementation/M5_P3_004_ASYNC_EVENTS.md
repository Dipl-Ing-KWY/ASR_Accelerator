# P3-004 M5.S06 异步事件归约与期限边界

> 2026-11-24 · `m5-async-events-v1` · Proposed 内部实现合同 · 宿主测试配置 `deployable=false`
>
> 本文定义可由 Linux adapter 与宿主测试共同编译的纯 C CompletionReducer。它接受已验证的硬件/软件事实，确定唯一结果及副作用许可；不读硬件、不调用 provider、不分配或释放 Buffer，也不自行启动线程/定时器。已有 Linux staging UAPI 保持不变。

导航：[公共合同](../00_INTERFACE_CONTRACT.md) · [M5 父规格](../05_SHARED_MEMORY_DMA.md) · [M5.S06/S07](05_SHARED_MEMORY_DMA_IMPL.md#m5-s06) · [P3-002 提交模型](M5_P3_002_SUBMIT_MOCK.md) · [固定提交](M5_P3_002_FIXED_SUBMIT.md) · [M6 联合探针](M5_P3_004_M6_JOINT_PROBE.md) · [测试计划](../../verification/TEST_PLAN.md)

## 1. 范围、归属与验收层级

代码归属为 `ps/driver/asr_completion.c` 和相邻私有 [asr_completion.h](../../../ps/driver/asr_completion.h)，保持 M5.S06 的目录与职责。核心使用 C11 可表达的定宽整数和有界结构，内核构建通过 `__KERNEL__` 选用内核类型，宿主使用 `stdint.h`；不依赖 pthread、POSIX clock、内核锁或动态内存。结构不属于 ioctl/wire ABI，不修改 `ps/include/asr_uapi.h`，不使现有 `SUBMIT_FIXED` 自动开始硬件执行。

本次实现承接 M00-IF-015、M00-TM-003/008/201、M05-TM-005～009/201、M05-ERR-002/201、M05-FR-003。主要验证为 T-DMA-04 的事件/期限/取消/关闭/隔离归约子项；M5.S07 仅提供停止事实和监督事实的接口，不实现实际 provider 恢复线程。

P3-002 mock 的 `complete()` 注入的是已经裁定的结果；本核心负责把独立 TX/RX/PL 和取消/期限等事实变成裁定，不能把该 mock 的结果反过来当 oracle。联合板级探针证明固定硬件路径的 RX armed、START、IRQ 和安全停止；宿主事件测试不替代其 provider/IRQ/DDR 证据。生产可复用指核心不依赖测试桩，不表示生产 Linux executor、close/remove 或阻塞恢复已集成验收。

## 2. 执行模型与副作用所有权

每个接受的 job 有自己的 caller-owned、零初始化 `asr_completion_state`；初始化后不原位覆盖尚被 callback/timer/观察者引用的对象。调用方持有 job 锁串行调用所有 mutator；纯查询也取得同一锁或等价一致快照。core 不加锁、不保留外部输入指针、不操作对象引用数。

每次合法调用是一个线性化边界。同一 `now_ns` 可有多次串行调用，调用顺序就是事实的观察顺序，不依据相同时间戳虚构同时发生。IRQ/callback/timer 只归入事实、取得 view 并唤醒执行方。executor 是正常配置、DMA submit/issue 和输出复制的唯一调用方；恢复 adapter 在封闭正常编程后执行 cancel/terminate/reset/隔离。两者均在锁外执行有副作用或可睡眠的操作，不能让 core 的返回码直接调用硬件。

正常提交与恢复共享 config guard，锁顺序仍为 config → registry → job。每次真正编程前在 guard 内以新 `now_ns` 重查 core 尚未 RECOVERING/FINISHED；不能凭旧 view 在取消后 issue。等待 RX armed、START witness、DMA callback 或停止不持该 guard。停止监督必须能在 provider worker 被阻塞时独立调用 `tick()`，不能共用唯一可能睡死的 worker。

`claim_copy()` 只授予一次复制占用。取得 claim 后发现取消/期限时，executor 可以不再开始复制，但必须以 `copy_done(SKIPPED)` 归还占用；已进行的复制须结束/退出后报告。恢复证明不能越过尚存的 copy claim。真实 Buffer/job/module/timer 引用由 adapter/registry 管理，view 不是 `free()` 命令。

## 3. 定宽类型与输入结构

`asr_completion_u32/u64` 分别固定为 32/64-bit 无符号数。所有时间为调用方同一单调时钟的 ns；cookie 是不透明 u64 身份，不做加减。

```c
struct asr_completion_job_id { u64 epoch, job_seq; };
struct asr_completion_work_id {
    struct asr_completion_job_id job;
    u32 work_seq, host_tag;
};
struct asr_completion_cfg {
    struct asr_completion_job_id id;
    u32 work_count;
    u64 job_budget_ns, recovery_budget_ns;
};
struct asr_completion_work {
    struct asr_completion_work_id id;
    u64 expect_in_bytes, expect_out_bytes, work_budget_ns;
};
struct asr_completion_event {
    struct asr_completion_work_id id;
    u32 source, outcome;
    u64 cookie, in_bytes, out_bytes;
    u32 count_valid, reason, raw_status;
};
```

代码块的 u32/u64 为字段宽度简写，实际头文件使用上述 portable typedef。init 要求 epoch/job_seq/work_count/job_budget/recovery_budget 非零；job 截止加法必须可表示。work_seq 从 0 开始，依次等于 `completed_works`；每 work 长度在 `1..UINT32_MAX`，work_budget 非零，截止加法检查溢出。

HOST_TAG 在本 job 内采用非零严格递增分配，禁止回绕；跨 job、同 device epoch 的不复用由 adapter 的全设备分配器负责。core 不伪装持有所有历史 job 的 tag 集。它复制当前 work 描述，不借用 mutable schedule；完整固定表及 copy plan 仍由 M3/M5.S02/S04 验证。

TX/RX cookie 分别在 submit 返回有效 cookie 后、issue 前绑定到当前 work。callback 早于 issue 返回时已经能匹配。source=PL 的 cookie 必须 0，非零属于结构 INVALID，不能当作身份 STALE；实际 Linux adapter 仍检查 DMAEngine signed cookie 的合法范围。cookie 绑定后不更改：同值重复幂等，改值为冲突并恢复，不覆盖原 cookie。

## 4. 枚举、位图与返回码

以下为私有 C 符号与值，不冻结生产 UAPI 错误编码。表内省略各行所示公共前缀。

| enum / 公共前缀 | 值 |
|---|---|
| `asr_completion_rc` / `ASR_COMPLETION_RC_` | OK=0, INVALID=1, STALE=2, DUPLICATE=3, CONFLICT=4, BUSY=5, WAIT_EXPIRED=6, TERMINAL=7 |
| `asr_completion_phase` / `ASR_COMPLETION_PHASE_` | READY=0, ACTIVE=1, COPYING=2, COPIED=3, BETWEEN=4, PUBLISH_READY=5, RECOVERING=6, FINISHED=7 |
| `asr_completion_result` / `ASR_COMPLETION_RESULT_` | PENDING=0, SUCCESS=1, ERROR=2, CANCELLED=3, TIMEOUT=4, OFFLINE=5 |
| `asr_completion_source` / `ASR_COMPLETION_SOURCE_` | TX=1, RX=2, PL=3 |
| `asr_completion_event_outcome` / `ASR_COMPLETION_EVENT_` | OK=0, ERROR=1, ABORTED=2 |
| `asr_completion_copy_outcome` / `ASR_COMPLETION_COPY_` | OK=0, FAILED=1, SKIPPED=2 |
| `asr_completion_reason` / `ASR_COMPLETION_REASON_` | NONE=0, DMA=1, PL=2, LENGTH=3, CONFLICT=4, COPY=5, EXECUTOR=6, TIME_OVERFLOW=7, PROTOCOL=8, CANCEL=9, CLOSE=10, DEADLINE=11, STOP_TIMEOUT=12 |

`ASR_COMPLETION_COUNT_IN=1`、`COUNT_OUT=2` 是长度有效位；`ASR_COMPLETION_MASK_TX=1`、`MASK_RX=2`、`MASK_PL=4` 是完成源位。`received_mask` 只统计已经合法匹配且长度校验通过的成功源；ERROR/ABORTED 不增加成功位。

- INVALID：null、字段/枚举/掩码非法、时间回拨、非法 proof 等；完整 state 不变。错误参数不能部分更新时钟或关闭位。
- STALE：合法输入但 job/work/tag/cookie 不匹配，或已退休 work 的晚事件；只增加饱和 stale 诊断，不更新当前时钟、不触发当前 job 期限或完成位。
- DUPLICATE：同一规范化事实重复；不重复完成/复制/退休，可处理合法当前时间的期限。
- CONFLICT：身份匹配但事实相互矛盾；锁存首错并进入恢复，绝不是“无副作用参数失败”。
- BUSY：当前阶段不能执行该动作；动作未获许可，但可由当前 `now_ns` 推进期限而进入恢复。调用方不能仅凭 BUSY 推断 state 未变。
- TERMINAL：已有结果，历史结果保持；close 仍可撤销消费资格，晚停止证明仍可改变独立 release_allowed。
- OK 表示输入/动作被受理，不等于 job SUCCESS。调用方必须读取 view。

## 5. 内部 API 与阶段前置

参数 `s/cfg/work/id/event/view` 均为相应结构指针，`now` 为 u64 ns；函数名前缀统一为 `asr_completion_`。除 `observe()` 为 void 外均返回 `enum asr_completion_rc`。

| 函数及参数 | 唯一作用与返回边界 |
|---|---|
| `init(s,cfg,now)` | 接受新 job 的纯状态初始化：READY/PENDING，publication_count=0；已初始化对象拒绝覆盖。adapter 在此之前已完成接受预留和 pin |
| `begin_work(s,work,now)` | 仅 READY/BETWEEN，按 work_seq 开新 work，清当前源/cookie/copy 信息并进入 ACTIVE；不启动硬件 |
| `bind_cookie(s,id,source,cookie,now)` | 当前 ACTIVE 的 TX/RX 独立绑定；cookie 非零；PL 不调用此接口 |
| `event(s,event,now)` | 当前源事实归约；不复制、不退休、不自动发布 SUCCESS |
| `cancel(s,job_id,now)` | 锁存显式取消；未终态进入恢复；重复取消幂等 |
| `close(s,job_id,now)` | 锁存 owner_closed；未终态等价取消且禁止输出消费；终态后不推翻历史结果 |
| `fail(s,job_id,reason,raw,now)` | 接受后 setup/executor 失败入口；reason 仅错误类 1..8；本地 first_error_source=0 |
| `tick(s,now)` | 独立时钟事实，即使没有任何 callback 也裁决 job/work/recovery 期限 |
| `claim_copy(s,id,now)` | 仅当前 ACTIVE，三源成功、无高优先级事实且未到期；进入 COPYING、copy_inflight=1；否则 BUSY，不发复制许可 |
| `copy_done(s,id,outcome,now)` | 必须有本 work 的 copy claim；接受结果并清 copy_inflight；OK 未到期才进 COPIED，FAILED 锁 COPY 错误，恢复中的 SKIPPED 只归还占用；OFFLINE 后尚存 claim 允许迟回收，见第 8 节 |
| `retire_work(s,id,proof_bits,now)` | 仅 COPIED，单次必须 ALL proof；增加 completed_works 一次，进入 BETWEEN 或最后一项的 PUBLISH_READY；不会自动开始下一项 |
| `publish_success(s,job_id,now)` | 仅 PUBLISH_READY 且 completed_works==work_count；最终锁内重裁决后才发布 SUCCESS |
| `stop_proof(s,job_id,proof_bits,now)` | RECOVERING 或 OFFLINE 清理的停止事实；累计合法 partial；不是硬件停止操作 |
| `observe(s,view)` | 一致只读快照，不推进时间，不消费结果 |
| `wait(s,job_id,now,wait_deadline,view)` | 只读观察：终态返回 TERMINAL；pending 且 now>=wait_deadline 返回 WAIT_EXPIRED，否则 OK/pending；不取消、不延长 job、不解 pin |

所有 mutator 先检查结构和 `now < last_now`，回拨 INVALID 完全无变更；再检查身份/cookie。相同 now 合法。合法 stale 只记诊断，不推进 last_now。有效当前输入才推进当前时间并进行下面的裁决。wait/observe 不改变 last_now；wait 仍拒绝低于已有 mutator last_now 的查询，但其较晚查询时间不能重定义之后 mutator 的时钟历史。例如 mutator=112、wait=150 后，tick=149 仍合法。终态 close 和 OFFLINE 迟 copy_done 是 mutator，仍推进 last_now，但不改历史结果。

begin_work、bind_cookie、claim_copy 在本边沿执行期限到达而不能执行动作时返回 BUSY，进入 RECOVERING，不新增 active work、绑定或 copy claim；不能返回 OK 使 executor 错以为获得编程许可。copy_done 已有 claim 时，即使本边沿到期也接收并归还占用，返回 OK 并进入/保持 RECOVERING。SKIPPED 仅在入口已恢复或本调用到期导致恢复时合法；正常未到期的主动跳过为 INVALID。retire_work/publish_success 在本边沿 job 到期时返回 BUSY、进入 RECOVERING，不退休或发布。

同一 work 的重复 claim 返回 BUSY；在 COPIED 中重复同 id/COPY_OK 的 copy_done 返回 DUPLICATE，不重复完成，改变其已接受的复制结果返回 CONFLICT。刚退休 work 在 BETWEEN/PUBLISH_READY 中重复 retire 返回 DUPLICATE，不再次增加 completed_works；下一 work 已开始后旧 id 为 STALE。已退休 work 的 copy_done 为 STALE。已有终态且无 copy_inflight 时 copy_done 返回 TERMINAL；OFFLINE 仍有占用时的收尾例外见第 8 节。header 的 bookkeeping 布局是实现细节，测试以 API/view 为判据，不直接写 state 字段制造预期。

## 6. 独立事件、cookie 和冲突

adapter 必须在构造事件前验证来源真实性：DMA cookie completion、callback_result、实际接收长度、M6 tag/STATUS/ERROR/counts。core 不把用户传入的“成功”布尔值当作 provider 证明。成功事件必须规范化为：

| 来源 | cookie | count_valid / bytes | 其它条件 |
|---|---|---|---|
| TX | 等于当前 TX 绑定值 | 0；in=out=0 | outcome=OK、reason=NONE；TX 传输事实由 adapter 校验，不伪造一个 provider 没提供的 actual length |
| RX | 等于当前 RX 绑定值 | OUT；in=0，out=真实接收长度 | out 必须等于 expect_out_bytes |
| PL | 0 | IN|OUT；in/out 为 M6 实际计数 | 两者等于固定期望值；adapter 已确认 DONE 且无 ERROR/ABORTED |

来源字段正确但首个成功事件的实际长度不符，记录 LENGTH 错误，不置该成功位。任何两个成功源都不允许 claim_copy。三源可任意顺序到达，包括 RX callback 在 issue 返回之前。一个 source 的首个规范化事实被保存；success 重复以身份/source/outcome/cookie/count_valid/有效字节/reason 完全相同判断，raw_status 仅诊断，不参与等价比较。

ERROR 事件的 reason 必须是错误类 1..8，count_valid=0、in=out=0，raw_status 保留原始错误；详细 raw counters 由 adapter 日志保存。同一 ERROR 的身份/source/outcome/cookie/reason 一致即幂等，允许 busy ERROR 到安全错误终态时 raw_status 改变。M6 ERROR 不需要等正常 work_rsp 或 BUSY 清除才能归约。

同一 source 已成功后收到不同成功长度/结果、从成功改成错误，或同一身份的其它不相容规范化事实，视为 CONFLICT，保留首份事件和原 cookie，增加 conflicting_events。若已有更早首错，不覆盖其 reason/raw/source；冲突只增加诊断。不同源在不同 API 调用中分别报错时，首次锁内观察的错误为首错，相同 timestamp 不改变调用的线性化顺序。

ABORTED 必须 reason=NONE、count_valid=0、in=out=0。只有 API 入口已处 RECOVERING 或既有 OFFLINE 的清理阶段，它才是预期停止噪声：不设置成功位、不升级取消为 DMA_ERROR、不替代已有首错。正常 ACTIVE/COPYING/COPIED 收到意外 ABORTED 为 PROTOCOL 错误，**即使 now 恰好到执行期限也由错误优先**，不能用时间到期掩盖未知中止。

旧 epoch/job/work/tag/cookie 一律 STALE。已经 retire 的 work 即使仍是最后一项、下一 work 尚未开始，其晚事件也为 STALE；不能以一份冲突 callback 劫持已经关闭的 work。真正的全局 provider 故障由 adapter 对当前 job 调用 fail()，不伪装旧 work completion。callback 必须持有提交时 job 对象引用并调用该对象，不查全局“当前 job”指针。旧事件归还自己的引用由 adapter 处理，不能据 core 的 STALE 释放新对象。已发布终态的匹配最后 work 晚事件只记 late 诊断；即使晚错误也不改历史结果或启动新的成功路径。

## 7. 执行 deadline、恢复 deadline 和发布边沿

```text
job_deadline = accepted_now + job_budget
work_deadline = min(job_deadline, begin_work_now + work_budget)
recovery_deadline = first_recovery_now + recovery_budget
expired = now >= deadline
```

加法先检查，不能先 wrap 再比较。init/begin_work 输入加法溢出返回 INVALID，且该动作不生效；已经接受 job 的 adapter 应随后用 fail() 进入安全恢复。若进入恢复时 `now+recovery_budget` 不可表示，立即发布 OFFLINE、保留资源并记录 TIME_OVERFLOW，不能将期限截成未来可正常重试的值。

READY/BETWEEN/PUBLISH_READY 由 job deadline 约束。ACTIVE/COPYING 由 min(job,work) 约束；从准备、RX armed、START、TX 到输出复制都计入 work。copy_done 同一边沿先裁决 min(job,work)，仅其 OK 且未到期才进入 COPIED并停止 work 计时。COPIED 的 callback/上下文退役等待和最终 publication 仍受 job deadline；retire_work 不是延长 work 预算的机会。

未终态的每个有效边界先归入该调用的错误/取消/关闭/复制事实，再依次裁决 `首错 > cancel/close > 执行期限到达 > 正常推进/成功`。因此 COPY_FAILED+deadline 是 ERROR，close 在最后 publish 之前取得锁则取消，publish 先取得锁则 SUCCESS 保持。wait_deadline 只决定观察返回，不参与这些优先级。

首次进入 RECOVERING 立即封闭正常推进，固定 first_recovery_trigger 和 recovery_deadline，后续取消/错误/tick 不重设停止预算。first_recovery_trigger 是为什么开始恢复的历史诊断；最终 reason 在终态发布前按锁存事实重新裁决。例如先因 deadline 恢复、之后 close、最后证明停止，则结果可为 CANCELLED；更晚真实错误可升级 ERROR。已有首错永不被后来的错误替换。

恢复停止证明与监督期限必须保守裁决：在同一次 stop_proof 调用中，即使 ALL 恰好补齐，只要 `now >= recovery_deadline`，先发布 OFFLINE。proof 仍可被记录并使独立 release_allowed=true，但历史 OFFLINE 与 buffers_reusable=false 保持；不能把迟到的 provider 返回变成正常恢复成功。监督 tick 没有任何 callback 时也执行同一规则。

final publication 是 `publish_success()` 的锁内边沿，不是第三完成源、copy_done、retire_work 或调用者首次 wait 的时刻。result 从 PENDING 到唯一终态时 publication_count 恰加 1，之后不再变化。

## 8. 正常退役、停止证明与 OFFLINE 保留

proof 不是任意测试开关，必须由 adapter 按实际 provider、IRQ、executor 和 local-reset 证据提供，含义如下：

| 符号，公共前缀 `ASR_COMPLETION_PROOF_` | 位值 | 必须已经成立的事实 |
|---|---:|---|
| TX_QUIET | 1 | 该 work 的 TX 不可能再访问旧输入；正常完整 completion 或恢复后的真实停机证明 |
| RX_QUIET | 2 | 该 work 的 RX 不可能再写旧内存；正常 DDR completion 或恢复后的真实停写证明 |
| STREAM_ISOLATED | 4 | 旧流不会重新进入后续 work；正常无 pending 流且入口门控，或恢复隔离 |
| LOCAL_CLEAR | 8 | 正常成功 quiescent/无旧内部上下文；恢复时已协调 reset/旧 generation 清理，不能只看一个 BUSY=0 |
| CALLBACKS_DRAINED | 16 | 当前 work 的 DMA callback/PL IRQ 旧上下文已同步，不会再访问被复用的 RX/事件槽 |
| EXECUTOR_QUIET | 32 | 本 work 的编程/复制已经退出，无仍持有的 copy claim |
| ALL | 63 | 上述所有事实 |

retire_work 仅接受完整 ALL；部分返回 BUSY，不增加 completed_works。正常退役不要求每个 work 复位 DMA；完成、quiescent 和上下文 drain 可以构成正常 proof。它只允许下一 work 复用 RX，整个 job 的 TX/RX/aggregate 仍保持 job pin，直至最终发布和外层引用条件允许。

stop_proof 可以在 RECOVERING 累计各合法部分位，采用 OR；同一事实重复幂等且不延长期限。合法 partial、ALL、仅重复已有位及 mask=0 均返回 OK，仍按 now 裁决期限；空证明不能提供释放资格。任何未定义 bit 为 INVALID。copy_inflight=1 时提交含 EXECUTOR_QUIET 的 proof 是自相矛盾，整调用 INVALID、所有位不变；其它位可先到达。copy_done 不自动声称 executor/IRQ/provider 全部退出，调用方仍须提交对应 proof。

只有 proof=ALL 且 copy_inflight=0、恢复未超期，才发布 ERROR/CANCELLED/TIMEOUT，并给 buffers_reusable=true、release_allowed=true。首错优先，其次 cancel/close，再 timeout。资源具体释放仍需 registry 检查 map/job/callback/timer/module/device 引用；core 不把 proof 当作已经执行了 free。

监督到期而 proof 不齐，发布 OFFLINE、device_offline=true、buffers_reusable=false、release_allowed=false，持续隔离。若 OFFLINE 时 copy_inflight 仍为 1，迟来的同 id copy_done(OK/FAILED/SKIPPED) 返回 OK、清占用并记 late 诊断，不能更改已发布结果或其首错；它不自动补 EXECUTOR_QUIET，随后仍需停止证明。迟来的同一 job proof 可以补齐并使 release_allowed=true；原结果和原 buffers_reusable 值保持不变，device_offline 不自动清除。重新上线需要外层显式重新探测/复位和新 epoch，本核心没有 OFFLINE→RUNNING 入口。

正常 SUCCESS 在最后 work 完整退休并经 publish_success 裁决后，output_valid=true、buffers_reusable=true、release_allowed=true。callback/timer 的 metadata/job/module 引用仍须各自归还；尚有映射或观察者时可以允许逻辑 buffer 重用而仍不能销毁对象，真实回收由 M5.S03 负责。

## 9. close、取消、wait 和 view

close 不表示无引用。接受 close 后 owner_closed 永久为 1；未终态锁存 cancel 并恢复，在 copy 中也不解除占用。输出即使最终曾组装完成，close 在 publication 前胜出时不能发布 SUCCESS。close 在 SUCCESS 后仅使 `output_consumable=false`，不把历史 SUCCESS 改为 CANCELLED、不重新 reset、不释放仍有 VMA/观察者的对象。

view 的基础字段为：id、phase/result/reason、first_error_reason/raw/source、first_recovery_trigger、work_count/completed_works/current_work_seq、received_mask/cookie_bound_mask/publication_count；四项 u64 时间为 job/work/recovery/next_deadline_ns；布尔字段 owner_closed/cancel_requested/copy_inflight/output_valid/output_consumable/buffers_reusable/release_allowed/device_offline 使用 u32 的 0/1。stale_events/duplicate_events/conflicting_events/late_events 为饱和 u64 诊断，不回绕，也不因诊断达到上限制造新 job 错误。

output_valid 表示历史 SUCCESS 的完整结果有效性；output_consumable 还要求 owner 未关闭。buffers_reusable 是终态发布的历史安全声明；release_allowed 是当前额外停止证据允许的回收资格，两者在 OFFLINE 后迟证明场景可不同。它们均不表示外层引用已归零。

next_deadline_ns 为当前需要独立唤醒的期限：READY/BETWEEN/COPIED/PUBLISH_READY 为 job；ACTIVE/COPYING 为 min(job,work)；RECOVERING 为 recovery；FINISHED 为 0（无下一期限）。now=0 合法，实际预算非零，所以活动 deadline 不用 0 表示无穷。adapter 必须对 view 变化重排独立 timer，不能靠下一次 DMA IRQ 或用户 wait 才检查期限。

wait 只观察相同 job：终态可立即重复读取；pending 且观察期限到达返回 WAIT_EXPIRED，所有 phase、期限、pin 资格、首错、计数不变。它不代替 tick；若宿主故意只调用 wait 而不投递 timer，得到的是“未驱动监督”的模型状态，不能据此宣称实际异步期限已实现。

## 10. 可执行场景与退出要求

宿主采用独立期望模型/显式事件表和虚拟单调 ns，线程竞争用可控 barrier 或明确线性化顺序；不用 sleep 的概率决定结果。固定测试数据仅代表协议计数，不能声明真实 tensor 数学或 DMA/provider 性能。

| T-DMA-04 scenario | 操作与精确判据 |
|---|---|
| `three_source_permutations` | TX/RX/PL 六排列及每个 pair-only 前缀；三项前 claim_copy 均 BUSY；完成后只 claim 一次，copy/retire/publish 缺任一不 SUCCESS |
| `early_callback_cookie` | RX cookie 在 issue 前绑定，先送 RX 完成，再绑定 TX/送余下源；合法；未绑定/错 cookie 事件 STALE，不污染位图 |
| `duplicate_and_conflict` | 精确重复、仅 raw 变化、成功长度改变、成功→错误、ERROR raw 演变；重复幂等，冲突锁首错，已锁首错不覆盖 |
| `stale_epoch_job_work_tag_cookie` | 每个身份分量单独改变，退休后晚事件、下一 work 旧 callback、下一 job 旧引用；仅 stale 诊断，不更改当前时间/完成/资格 |
| `multi_work_retire` | 至少两项，work_seq=0,1；未复制/未 ALL 不能进入下一项；单调 tag；最后一项退休只到 PUBLISH_READY |
| `deadline_without_irq` | 不送 callback，仅 tick 到 job/work deadline−1、deadline、deadline+1；恰边恢复；其它 wait 不改变执行期限 |
| `timeout_during_assembly` | claim 后到期再 copy_done；先禁止发布/回收，copy_done 归还占用；过早 EXECUTOR_QUIET proof 整调用 INVALID |
| `copy_boundary` | copy_done 在 work deadline 前成功，COPIED 等待跨过旧 work deadline但未过 job deadline合法；copy_done 恰边不能进入 COPIED |
| `final_publication_race` | 全部复制/退休后 close/cancel/error/tick 与 publish 两种锁序；先 publication 的 SUCCESS 不变，先高优先级事实则不 SUCCESS |
| `close_refs` | READY/ACTIVE/COPYING/PUBLISH_READY close；逻辑不可消费但 proof 不齐不释放；SUCCESS 后 close 保留结果只撤消费资格；外层 mock 另核 VMA/job pin |
| `stop_proof_and_supervisor` | 逐位 proof、重复位、缺一位、错 job、copy 未退出、与 recovery deadline 恰边；partial 不可复用，恰边 OFFLINE优先 |
| `blocked_recovery_provider` | caller 模拟 provider 永不返回，独立 tick 仍 OFFLINE且保留；迟 ALL 只打开 release_allowed，不改 result/buffers_reusable/device_offline |
| `time_and_ranges` | 相同 now、回拨、u64 加法溢出、u32 长度边界、零预算/身份/长度、未知枚举/bit；INVALID 全 state 不变，不自然回绕 |
| `abort_classification` | 正常阶段意外 ABORTED（含期限恰边）为 PROTOCOL；已 RECOVERING 的停止 ABORTED 不覆盖原因、不置成功位 |

证据按新 `reports/P3-004/<run_id>/` 保存 requirement/S/test/scenario ID、输入配置 hash、源码/header/编译器 hash或版本、命令、退出码和原始事件轨迹。宿主测试必须分别记录模型逻辑 PASS 与未运行的 Linux adapter/线程/实际 IRQ/provider/板级事实。生产 job/close/remove、永久阻塞的真实独立监督、epoch 分配器和实际引用回收仍需后续 Linux/板级验收，不能用注入 ALL proof 关闭。

父规格的“锁定原因”在本子合同中精确分为 first_recovery_trigger 与最终 reason；M5.S06 摘要中的期限判断统一为 `now >= deadline`。这些澄清与公共优先级一致，不新增 UAPI、不将合成 profile 变成部署输入。
