# P3-004 M5.S06 异步联合板测

> 2026-11-24 · `m5-m6-async-board-v1` · Proposed 测试实现合同 · `deployable=false`
>
> 本增量使用独立测试模块，把已经验证的 M6/AXI DMA 硬件连接到同一纯 C CompletionReducer，取得真实文件关闭、事件身份、独立恢复监督与资源释放的板上证据。测试控制接口不属于生产 UAPI；旧同步联合探针和 `ps/include/asr_uapi.h` 保持原有行为。

导航：[公共合同](../00_INTERFACE_CONTRACT.md) · [M5](../05_SHARED_MEMORY_DMA.md) · [M5.S06/S07](05_SHARED_MEMORY_DMA_IMPL.md#m5-s06) · [异步核心](M5_P3_004_ASYNC_EVENTS.md) · [P3-002 mock](M5_P3_002_SUBMIT_MOCK.md) · [M6 联合硬件](M5_P3_004_M6_JOINT_PROBE.md) · [已有板测](../../../reports/P3-004/20261124-navigator-m6-joint/summary.md)

## 1. 交付范围与固定前置

实现为 `ps/driver/asr_m6_async_probe.c`、相邻测试头 `asr_m6_async_test.h` 及独立构建入口，模块名 `asr_m6_async_probe.ko`。内核直接编译已有 `asr_completion.c`，不复制另一份完成状态机。独立验证方维护用户态 smoke 和板端 runner。本文只冻结测试接口和验收行为；代码和脚本的最终路径由目录总表登记。

硬件、ROM、AXIS stub 和 DT 不变。唯一接受的基线为已完成板测的 hw4：

| 输入 | 固定身份 / SHA-256 |
|---|---|
| FPGA `.bit` | `navigator_m6_joint_probe.bit`；`6c5f50b9939438264e641eeb4889ca1aaa2c547b07741dff6b905b6e4151360d` |
| FPGA Manager `.bin` | `asr-p3004-m6-joint.bin`；`7c723f297795abe41db75a01a55db9a3420a387a510cecced33862a90d1b149f` |
| overlay | `navigator-m6-joint-test.dtbo`；`80a6db1959974f8cb7645db5d323b3fd8c4b5165bf826fa2559cf189ef35438d` |
| 板卡 / Linux | Navigator XC7Z020CLG400-2；ARM32 `6.12.40-xilinx-g31626ef92ff1` |
| DMA provider | `xilinx-vdma`，OF `xlnx,axi-dma-1.00.a`；源 commit `31626ef92ff11f9d3dee01926720572666fcc65a` |
| 已审查 provider 源 | `build/board/p3_001_boot_image_audit/xilinx_dma.c`；`62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b` |

基线文件哈希来自[包内校验表](../../../reports/P3-004/20261124-navigator-m6-joint/raw/package-SHA256SUMS)和[清单](../../../reports/P3-004/20261124-navigator-m6-joint/manifest.json)。异步模块、用户态程序和 runner 生成自己的新包及哈希，不冒用旧模块的验收。

FCLK0=100 MHz；GP0 控制 M6 `0x43c00000`、GPIO `0x43c10000`，DMA `0x40400000` 经 HP0 访问 DDR，各映射 64 KiB。DMA 是 Simple、32-bit 地址、64-bit AXIS、DRE=0、BTT=16。TX/RX/M6 的 DT 中断分别为 `<0 29 4>`、`<0 30 4>`、`<0 31 4>`，Linux IRQ 由 resource 取得，不能把 SPI 索引直接当 Linux IRQ。

专用 `platform_driver` 独占绑定现有 `asr,navigator-m6-joint-v1` consumer，资源名严格为 `m6`、`gpio`，DMA 名为 `mm2s`、`s2mm`。设置 `suppress_bind_attrs=true`。不得跨异步线程持有 `device_lock()`；不得同时加载旧 `asr_m6_joint_probe` 或另一 consumer。两个通道必须属于同一 DMA device，且其 DT phandle、地址、compatible、driver 与固定基线一致；coherent allocation 使用该真实 DMA device，并保持设备引用。

模块加载要求 `enable=1 run_id=<唯一标识>`；run_id 为 8～32 个字母、数字或下划线。probe 只完成绑定、只读身份/初态核验和测试设备注册，不在 module_init 同步跑场景。设备 `/dev/asr-m6-async-test` 权限 0600。模块加载或设备节点出现均不是通过证据。

## 2. 精简测试接口

私有测试头使用 `<linux/types.h>`、`<linux/ioctl.h>`。所有字段是固定宽度整数，无指针、用户地址、动态长度或可注入的完成事实。`__aligned_u64` 保证 ARM32 和宿主布局一致。`ASR_M6_ASYNC_VERSION=1`，`ASR_M6_ASYNC_MAGIC=0xB8`。

```c
struct asr_m6_async_start {
    __u32 size, version, scenario, flags;
    __aligned_u64 token;
}; /* 24 bytes */
struct asr_m6_async_token {
    __u32 size, version;
    __aligned_u64 token;
}; /* 16 bytes */
struct asr_m6_async_gate {
    __u32 size, version;
    __aligned_u64 token;
    __u32 mask, reserved;
}; /* 24 bytes */
struct asr_m6_async_status {
    __u32 size, version;
    __aligned_u64 token, epoch, change_seq, tx_cookie, rx_cookie;
    __aligned_u64 late_events, stale_events, duplicate_events, conflicting_events;
    __aligned_u64 job_deadline_ns, recovery_deadline_ns, observed_now_ns;
    __u32 scenario, phase, result, reason;
    __u32 first_trigger, work_seq, host_tag, work_count;
    __u32 completed_works, received_mask, captured_mask, pending_mask;
    __u32 milestones, gate_mask, proof_bits, publication_count;
    __u32 owner_closed, output_valid, output_consumable, release_allowed;
    __u32 device_offline, starts_issued, tx_issued, rx_armed;
    __u32 pl_irqs, buffers_live, buffer_bytes_live, guard_failures;
    __u32 cleanup_done, owner_refs, callback_refs, irq_refs;
    __u32 executor_refs, recovery_refs, timer_refs, envelope_refs;
    __u32 module_pins, callbacks_seen_tx, callbacks_seen_rx, irq_snapshots;
    __u32 auto_gate_opens, reset_count, provider_reacquires, context_refs;
    __u32 buffers_reusable, reserved;
}; /* 288 bytes */

#define ASR_M6_ASYNC_IOC_START \
    _IOWR(0xB8, 0, struct asr_m6_async_start)
#define ASR_M6_ASYNC_IOC_QUERY \
    _IOWR(0xB8, 1, struct asr_m6_async_status)
#define ASR_M6_ASYNC_IOC_CANCEL \
    _IOW(0xB8, 2, struct asr_m6_async_token)
#define ASR_M6_ASYNC_IOC_OPEN_GATE \
    _IOW(0xB8, 3, struct asr_m6_async_gate)
```

每个请求的 size 必须等于上述精确大小，version 必须为 1。START 的 flags/token 输入为 0；返回 token。QUERY 仅 size/version/token 是输入，其余字节须为 0；输出 reserved=0。状态与 reducer 的 `phase/result/reason` 及源/证明位图使用 `asr_completion.h` 已定义数值，不重新编码。内核和用户态构建须静态检查四个结构大小及 ioctl 的方向、编号和 size。

| 调用 | 行为 |
|---|---|
| START | 当前 file 对象最多接受一个 job；原子预留单一槽、身份和引用，返回 token 后异步执行。没有排队或替换正在清理的 job |
| QUERY | 对指定 token 取得同一 job 锁保护的一致快照；只观察，不调用 tick，不完成、取消或解除引用 |
| CANCEL | 指定已接受 job 的显式取消；任意打开此测试设备的 FD 可调用。重复取消或终态取消返回 0，不改历史结果 |
| OPEN_GATE | 仅解除本场景的成功事件投递 gate 或恢复 worker gate；不启动 DMA、不直接提供 proof |

token 是本模块加载周期单调非零的 job_seq；epoch 每次新 job 单调增加，二者均不能回绕或复用。测试不把 token 当跨卸载持久句柄。QUERY 返回的 epoch/token 对应 reducer 的完整 job_id。

START 槽须同时满足前 job 已有终态且 `cleanup_done=1`。新 START 原子替换缓存槽；此前旧 token 可无限期 QUERY，此后返回 ENOENT。旧 owner FD 仍持有自己接受的 job 对象，其迟 `.release` 不能查全局 current job，也不能关闭新任务。OFFLINE 在本次模块加载周期内永久封闭 START，即使后来安全释放也不自动恢复设备。

START 将 token 返回用户之前不 issue DMA。若 copy_to_user 失败，已预留的对象进入自动 close/清理且不孤立运行；不得丢失引用或把失败响应当成功授权。所有结构验证发生在状态变更之前。

| errno | 精确定义 |
|---|---|
| EINVAL | size/version/flags/reserved/scenario 不合法；OPEN_GATE 为 0、未知位、组合位或不是该场景配置的可开 gate |
| ENOENT | token=0、尚无该 token，或其缓存已被后续 START 替换 |
| EBUSY | 同一 file 第二次 START，或前 job 尚未 cleanup_done |
| ENODEV | 设备已 OFFLINE，拒绝新的 START |
| EAGAIN | OPEN_GATE 场景与位合法，但尚未到第 3 节允许的观察阶段 |
| EFAULT / ENOTTY | 用户拷贝失败 / 未定义 ioctl；不掩饰为任务成功 |

QUERY 成功后记录该 FD 观察过的 change_seq。poll 在设备状态序列变化时返回 `EPOLLIN|EPOLLRDNORM`；OFFLINE 另加 `EPOLLERR`。poll 不转移所有权，不消费事实。测试可以仅使用有绝对期限的 QUERY 轮询；查询时间不会推进 reducer 的 last_now。observed_now_ns 是取得快照时的单调时间，change_seq 只因状态/账本变化增加，不能因 QUERY 本身增加。

## 3. 场景、gate 和观察里程碑

| `ASR_M6_ASYNC_SCENARIO_` 后缀 | 值 | 固定 work | 初始受控 gate |
|---|---:|---|---|
| NORMAL | 1 | FULL 后 TAIL，共 2 项 | 无 |
| CLOSE_RX_ARMED | 2 | TAIL，1 项 | 到达 RX_ARM 后保持 |
| CANCEL_AFTER_START | 3 | TAIL，1 项 | 到达 POST_START 后保持 |
| LATE_DELIVERY | 4 | TAIL，1 项 | EVENT_DELIVERY |
| SUPERVISOR_OFFLINE | 5 | TAIL，1 项 | RX_ARM；进入恢复后另保持 RECOVERY |

gate 宏前缀 `ASR_M6_ASYNC_GATE_`：RX_ARM=1、POST_START=2、EVENT_DELIVERY=4、RECOVERY=8。gate_mask 表示当前实际关闭的 gate；未到达 RX_ARM/POST_START 屏障时不得伪报已停在屏障。该屏障的 sticky milestone 与对应关闭 gate 必须在同一锁内发布。

RX_ARM 与 POST_START 不能由用户 OPEN_GATE 放行。cancel/close/到期封闭正常编程并唤醒 executor，使其退出等待；不能恢复到 START/TX 路径。EVENT_DELIVERY 仅在 LATE_DELIVERY 的 owner_closed=1 且已有终态时允许手动打开。RECOVERY 仅在 SUPERVISOR_OFFLINE 的 result=OFFLINE 后允许打开。过早调用为 EAGAIN、无变更；第一次合法打开后重复为 0。

里程碑宏前缀 `ASR_M6_ASYNC_M_`，以下位一旦真实成立即保持至该 job 被替换，不能因下一 work 清零：

| 位 | 值 | 成立事实 |
|---|---:|---|
| ACCEPTED | 1 | 内核接受并预留 job |
| RX_ARMED | 2 | 至少一次真实 S2MM armed 寄存器见证 |
| START_SEEN | 4 | 至少一次 M6 START/tag 接受见证 |
| TX_ISSUED | 8 | 至少一次 MM2S 已 issue |
| CALLBACKS_CAPTURED | 16 | 当前 work 的 TX/RX/PL 三份真实成功事实均已捕获；PL 必须来自实际 IRQ |
| OWNER_RELEASED | 32 | owning file 的最后引用触发 `.release` 并调用 core.close |
| RECOVERY_ENTERED | 64 | core 已进入恢复，正常副作用入口封闭 |
| DMA_STOPPED | 128 | 两方向 terminate/synchronize 及 CR/SR 停止证明成立 |
| LOCAL_RESET | 256 | DMA 停止后的 GPIO assert/release 反馈及 M6 reset 初态均正确 |
| OFFLINE | 512 | 独立监督已发布 OFFLINE |
| RESOURCES_FREED | 1024 | 两个 coherent allocation 已实际释放 |
| PUBLISHED | 2048 | core 的唯一结果已发布 |

starts_issued/tx_issued/rx_armed 是本 job 的累计次数，NORMAL 正常分别为 2。captured_mask/pending_mask/received_mask 和 cookie/work_seq/host_tag 是当前 work 的信息；pending_mask 仅表示仍被软件 gate 保留的 envelope，不能当完成位。pl_irqs、callbacks_seen_tx/rx、irq_snapshots 是实际入口/捕获诊断，允许保留真实重复次数，不把它们当 job 完成次数。

## 4. 所有权、身份和执行上下文

执行 START 的 file 是 owner。dup/fork 引用的是同一 open file description；关闭一个 FD 不等于最后 `.release`。另一个 open 得到 observer，observer 的 close 不取消 job。真实 `.release` 在锁内调用 `asr_completion_close()`、标记 owner_closed 并唤醒恢复，随后归还 file→job 引用；不能在 `.release` 中无限等待 provider，也不能直接 free DMA buffer。

每个 job 使用独立、零初始化 reducer 和 kref 对象。每个 work 的 callback/IRQ context 固定保存 `{job 引用, epoch, job_seq, work_seq, host_tag, source, cookie}`。callback 只访问提交时对象，不能从当前全局槽推断身份。全设备 HOST_TAG 单调非零、不复用；溢出停止接受新 job。内核 job 的 epoch 不由 M6 32-bit tag 推断。

DMA descriptor 的顺序必须拆成 `建立上下文与引用 → prep → submit → 保存有效 cookie → core.bind_cookie → 取得本次 issue 许可 → dma_wmb → issue`。issue 前所有身份和引用必须可见；callback 可能先于 issue 返回。submit 已成功而 bind/许可失败仍是已触及 provider 的恢复路径，不能遗弃 descriptor 或直接释放上下文。因 cancel/deadline 而未获许可属于正常的恢复分流，保留该原因，不应被包装成新的 EXECUTOR 错误；实际 prep/submit 失败才报告相应真实错误。

| actor | 允许动作与引用 |
|---|---|
| normal executor | 唯一正常配置、RX/TX submit/issue、copy/retire/publish 方；每次动作在短 config guard/job 锁内取得一次许可；等待及 provider 调用不持 guard |
| recovery worker | 与 executor 共享短 config guard 封闭新编程，取得唯一 stop ownership；随后在可睡眠上下文执行双向 terminate、读回、IRQ drain、GPIO reset、proof 和释放 |
| DMA callback / M6 ISR | 捕获真实不可变事实、锁内归约或入成功 envelope、唤醒执行方；不等待 gate，不复制，不 terminate，不 free |
| 独立 hrtimer | 每 5 ms 以 job 锁调用 tick、更新监督状态、唤醒工作；不做 MMIO/terminate/copy/free，不依赖可能停住的 worker |
| observer | QUERY、显式 CANCEL 或合法 OPEN_GATE；不能提供真实硬件完成或停止 proof |

锁顺序保持 config → registry → job。每次调用 reducer 的 now 在取得 job 锁后读取同一个 `ktime_get_ns()` 时钟，避免多个 actor 先读时间后抢锁导致人为回拨。callback 事实的真实 capture 时间另存原始日志，不冒充投递时钟。任何可睡眠 provider 操作、synchronize、长轮询和 GPIO reset 都不在 job spinlock 内。

每次 M6 START、RX issue 和 TX issue 分别有一次短副作用许可边沿：持 job 锁读取即时 now、调用 tick、核对当前 work 身份和 ACTIVE 阶段，才记录该一次动作的许可；不能只读取最多落后 5 ms 的缓存 phase。有限配置批次也在开始前校验许可。锁释放后执行该动作，许可不得用于另一动作或下一 work。取消/关闭先取得 job 锁时，后续许可被拒绝；许可先取得锁时，该已许可动作属于尚未退出的 executor，即使实际调用跨过之后的关闭边沿，恢复也必须等待它返回后再停止。由此线性化的是许可，而非无法与中断原子化的每条 MMIO/函数调用指令。身份/cookie 绑定成功本身不代替新的 issue 许可。

close/CANCEL 只归约并封闭后续许可，不能等待可能被 provider 长期占用的 mutex。config guard 只用于短许可/ownership 转移，离开它和 job spinlock 后才调用 provider、等待或轮询。正常最终 stop 和异常恢复共享唯一 stop ownership：正常收尾在短 guard 内声明 ownership 后释放 guard；恢复先等待 executor_done 并 flush executor，再短暂取得/接管 ownership，释放后调用 terminate/reset/reacquire。等价的单 executor 加单 recovery 状态实现可接受，但必须证明两者不会同时操作同一 DMA 核。受控停顿发生在取得 recovery ownership 后、真正调用 provider 前；监督必须独立运行。

任何 core 调用都可能发布 OFFLINE，包括恰到 deadline 的 stop_proof；每次发布 view 时必须将 device_offline 永久 OR 锁存到设备的 START 准入门。不能仅由 timer 设置此门，因为迟停止证明可能发布 OFFLINE 后立即完成清理并取消 timer。

M6 ISR 只写 IRQ_ENABLE=0 屏蔽自身，保存 IRQ_STATUS/STATUS/ACTIVE_TAG/ERROR_CODE/byte counts，不 W1C、不重新 enable。新 work 切换前屏蔽并 synchronize_irq，旧 DMA callback 也同步；然后才退休旧上下文、非 busy W1C、发布新 context、使能 IRQ=7。相同身份和规范化事实的重复幂等；冲突进入错误恢复。未知全局 provider 错误用当前 job.fail，不伪装旧 work 成功。

## 5. 数据、正常路径与真实事实

使用 `m6-control-synthetic-v1` 生成常量：FULL 为 16→8，TAIL 为 21→13；stub 只复制输入前缀。不得使用生产模型 ID。固定工作表、寄存器偏移和 ID 继续来自同一 schema 的生成头，不在新模块另抄常量。

每 job 恰有两个 96-byte coherent allocation，DMA 起点为 allocation+8，按 8 对齐；coherent live 总量为 192 bytes。全部先填 0xA5，仅 TX 输入区按下式填写。FULL RX capacity=40，TAIL=48；硬件实际输出仍分别为 8、13。输出聚合为内嵌 job 的 21-byte 数组，不另建隐含 DMA allocation。

```text
pattern(i, host_tag) = ((i * 37 + 19) XOR (i >> 3) XOR host_tag) AND 255
```

输入、RX prefix、尾部未写区和 capacity 外 guard 都逐字节检查。正常每 work 在三方真实成功后取得 claim_copy、校验并复制到聚合数组的固定区间 FULL `[0,8)`、TAIL `[8,21)`，copy_done 后取得完整正常退役证明才开始下一项。取消/无 TX 情况仅在真实 stop/reset 后检查 RX 全块 poison。LATE_DELIVERY 恢复后检查已真实写入的 TAIL 前缀及所有 guard，但不把取消的输出交给 owner。

每项顺序为：清理并退休旧 context → 写/读回固定配置 → RX prep/submit/bind/issue → armed 读回 → M6 START/tag 见证 → 再检查可推进 → TX prep/submit/bind/issue。RX armed 及 START 最多各等待 100 ms，并受剩余 work deadline 限制。

S2MM armed 要求 CR.RS=1、RESET=0、IOC/ERR enable 存在；SR.HALTED=0、IDLE=0、SGIncld=0、无 error；地址等于本 RX DMA+8；BTT=capacity。START 后 ACTIVE_TAG 必须匹配且 STATUS.BUSY=1；无输入时 stub 不应 DONE。所有 DMA 寄存器仅只读，不能通过直接 MMIO 或 `/dev/mem` 编程 DMA。

TX/RX callback_result 必须非空且为 DMA_TRANS_NOERROR，绑定 cookie 对应 DMA_COMPLETE。RX 实际长度取该固定 Simple provider 的 S2MM_LENGTH，而非固定为零的 residue；长度必须在任何 terminate/reset/下一次 BTT 之前捕获。PL 成功必须来自真实 IRQ，其 tag、DONE、无 ERROR/ABORTED、ERROR_CODE=0、输入/输出计数全部正确。三源成功的规范化及重复/冲突规则完全使用异步核心合同。

捕获源事实可以分为短 IRQ/callback 原始快照与 executor 的规范化校验，但在置 captured_mask 或创建可投递 envelope 前必须完成该源真实性和长度校验；不能先保留一个假设成功再重读已被 reset 的寄存器。非 LATE 场景尽快归约；LATE 只延迟真实成功事实。三源全部成立仍不自动 SUCCESS：copy、每 work ALL proof、最终 publication 仍各有边界。

NORMAL 两项退休后，在 publish_success 前完成最终双向 stop、IRQ drain、local reset、正常通道恢复及 guard 校验。成功最终边沿再次裁决 job deadline。随后实际 free coherent 内存并收敛 operational refs。最终停止失败不能先发布 SUCCESS 再企图改写结果，应进入恢复/隔离路径。

## 6. 期限、受控 gate 与五项验收

所有场景使用 job_budget=10000 ms、work_budget=5000 ms、recovery_budget=1000 ms。deadline 由 reducer 在接受/开始 work/首次恢复时计算，`now >= deadline` 到期；工作、恢复与用户态等待期限独立。这些值只用于实验，不冻结生产期限。

hrtimer 不与 executor/recovery 共用可能被 gate 卡住的唯一执行上下文。gate 等待释放 job/config 锁，不能在 IRQ/tasklet 中等待。首次恢复后，若 EVENT_DELIVERY 或 RECOVERY 到 `recovery_deadline+2000 ms` 仍未打开，独立监督解除软件 gate 并排队后续工作，同时增加 auto_gate_opens；任何自动解除都使本 run 失败。这是丢失观察进程时的有界测试收尾，不能当成功测试。未关闭 owner 的失联任务仍由自身 job/work deadline 进入恢复，继而启用上述收尾。

### 6.1 NORMAL 与恢复首包

owner START NORMAL，observer 等待 cleanup_done=1。要求 result=SUCCESS(1)、reason=NONE(0)、completed_works=2、最后 received_mask=7、publication_count=1、guard_failures=0、auto_gate_opens=0；FULL/TAIL 的独立原始事实和聚合校验均有 trace。owner 尚打开时允许且要求 coherent 已 free、operational refs=0，owner_refs=1。记录成功后关闭 owner，只撤销消费资格，历史 SUCCESS 保持。

在 CLOSE_RX_ARMED 及 CANCEL_AFTER_START 清理后，各用新 owner、token、epoch、HOST_TAG 再执行一次 NORMAL，分别作为 RETRY_AFTER_CLOSE/RETRY_AFTER_CANCEL。输入随 tag 改变，验证新首包不含旧数据。

### 6.2 CLOSE_RX_ARMED：最后文件引用关闭

owner START；observer 看到 RX_ARMED 且 gate_mask.RX_ARM=1。此窗口 rx_armed=1、starts_issued=0、tx_issued=0、result=PENDING。新增并关闭 observer FD 不得改变 owner_closed。dup owner 后先关闭原 FD；剩余 dup 保持 file，owner_closed 仍须 0。关闭最后 dup 才触发真实 `.release`。

`.release` 调用 core.close 后正常 executor 退出 RX gate，不能继续 START。恢复成功要求 CANCELLED(3)/CLOSE(10)、OWNER_RELEASED、RECOVERY_ENTERED、DMA_STOPPED、LOCAL_RESET、PUBLISHED、RESOURCES_FREED，publication_count=1、starts=tx=0、无成功输出、RX 全块 poison。observer 保持打开，直至看到 cleanup_done=1 与账本归零。

### 6.3 CANCEL_AFTER_START：有 START、无 TX

START 后保持 POST_START gate，窗口 rx_armed=1、starts_issued=1、tx_issued=0、当前 ACTIVE_TAG 匹配。observer 调用 CANCEL，不关闭 owner。要求 CANCELLED(3)/CANCEL(9)、publication_count=1，保存 soft ABORT 后 M6 ABORTED、ERROR_CODE=0、输入/输出计数 0，再按真实停止/reset 门清理。复制未发生、RX 全块 poison。结果记录后关闭 owner，不能改变历史取消原因。

### 6.4 LATE_DELIVERY：真实事实的延迟软件投递

正常发出 TAIL，EVENT_DELIVERY gate 保留最多三份成功 envelope，每源一槽。envelope 是不可变值对象，只含完整身份、规范化 event、捕获时刻和必要原始标量，不含 buffer、descriptor 或已退休 callback context 指针。重复成功不增加 envelope 引用；冲突/真实 ERROR 不受 gate 阻挡，立即进入错误归约。

observer 必须先看到 captured_mask=7、pending_mask=7、received_mask=0、envelope_refs=3，再关闭 owner。物理 DMA callback 和 ISR 返回，实际 synchronize 完成后，CALLBACKS_DRAINED 可以成立；保留的标量 envelope 不再访问旧 RX/context，因此可在真 stop/reset 后释放 coherent 内存。此时要求 CANCELLED/CLOSE、publication_count=1、buffers_live=0，但 pending_mask=7、envelope_refs=3、module_pins=1、cleanup_done=0。

observer OPEN_GATE(EVENT_DELIVERY)，worker 将三份原事件投递给它们原有的已终态 job，late_events 从 0 到 3，pending_mask/envelope_refs 降为 0；received_mask、result、reason、publication_count、输出消费资格不能改变。随后才可 cleanup_done=1、module_pins=0。

此项证明“真实源事实先捕获，软件投递晚于 close/终态”。它不声称实际 provider callback 在 `dmaengine_synchronize()` 之后才开始执行，也不违反 provider 的同步保证来制造迟回调。

### 6.5 SUPERVISOR_OFFLINE：独立于 recovery worker

RX_ARM gate 的初态与 CLOSE_RX_ARMED 相同。owner 最后 close 后，normal executor 退出，recovery worker 到达 RECOVERY gate，尚未调用任何 terminate。这里不 issue TX，不制造真实 provider 的永久阻塞。

在 gate 未打开时，独立 hrtimer 到 recovery_deadline 发布 OFFLINE(5)/STOP_TIMEOUT(12)，first_trigger=CLOSE(10)。observer 必须实际看到该中间快照：owner_closed=1、RECOVERY gate 保持、OFFLINE/PUBLISHED 位成立、publication_count=1、release_allowed=0、buffers_reusable=0、buffer live=2/192 bytes；DMA_STOPPED/LOCAL_RESET/RESOURCES_FREED 尚未成立，模块与相关 actor 引用仍保留。

observer 然后 OPEN_GATE(RECOVERY)。真正调用 provider、双向停止读回、同步 callback/IRQ、local reset 后提交迟 ALL proof。最终 release_allowed=1，实际 free，cleanup_done=1；result/reason/publication_count 保持 OFFLINE/STOP_TIMEOUT/1，buffers_reusable=0、device_offline=1。用新 owner 再 START 须 ENODEV。本场景最后执行，不把迟安全证明等同恢复上线。

## 7. 停止、局部复位和隔离

恢复先在 config guard 内封闭新编程并取得 stop ownership，随后锁外屏蔽 M6、发 ABORT；不得无限等待 quiescent 才停止 DMA。依次对已取得的 TX/RX 都调用 `dmaengine_terminate_sync()`，记录返回值，并要求两方向 CR.RS=0、RESET=0、SR.HALTED=1。HALTED 不要求 IDLE=1。实际 callback 同步和停止读回必须成立，返回 0 本身不构成 proof。

之后 disable Linux M6 IRQ 并同步，屏蔽控制器；使用 GPIO channel 1 bit0 复位 M6+stub。先写 1，读 channel 2 offset 0x08 必须为 `0xF6000401`；再写 0，读反馈必须为 `0xF6000400`，然后才读 M6 CSR。M6 local reset 有效时严禁 M6 MMIO，包含 ISR、timer、QUERY、debug 和错误路径。GPIO 输出 DATA 读零，不能当反馈；采用第二输入通道的依据见 [PG144 GPIO_DATA](https://docs.amd.com/r/en-US/pg144-axi-gpio/AXI-GPIO-Data-Register-GPIOx_DATA)。

复位释放后核对生成头中的四个 ID 和所有 reset 状态：STATUS、IRQ_STATUS、IRQ_ENABLE、ERROR_CODE、ACTIVE_TAG、配置、byte counts、cycles 均为零。仅 GPIO feedback、仅 BUSY=0 或仅一个通道停止均不足。复位失败保持 Linux IRQ disabled，并隔离保留资源。

该 provider 的任一方向 reset 影响共享 DMA 核。每个安全非 OFFLINE job 最终停止后释放并重新取得两通道，确认仍为原 DMA device、初始双 HALTED 且 IOC/ERR enable 复原，provider_reacquires=1；才能为下一 job 开放入口。OFFLINE 迟清理不恢复任务入口，provider_reacquires=0，可保留已停的 channel 对象到安全模块退出。

core 的 ALL proof 只能由事实映射得到：双向停止、流隔离、本地状态清除、callback/IRQ drain、executor/copy 退出。存在 copy_inflight 时不能提交 EXECUTOR_QUIET。首次停止 deadline 不被后续事件延长；ALL 恰好在 deadline 到达也先 OFFLINE，不能以晚 proof 改写历史结果。

若真实 provider 或 GPIO/reset/IRQ 同步不能证明安全，进入隔离：不 free coherent，不 release channel，不解除 callback/job/module/设备/MMIO 引用，禁止新 START。保留量要由 QUERY/trace 体现；不能为了通过 FINAL_LEDGER 把未知资源记成零。独立 timer 可发布 OFFLINE，但不能替代停止证据。实际永久阻塞不在本次注入范围。

## 8. 引用账本和清理终点

job 锁保护快照和账本。引用在排队/发布 descriptor/context/timer 前建立，在真实取消、同步或 actor 归还之后减少；不能按“已请求停止”提前归零。分配数只在实际 allocation 成功后增加，释放数只在 dma_free_coherent 完成后减少。重复事件和重复 CANCEL/OPEN_GATE 不重复 put 或 free。

| 字段 | 精确定义 / cleanup_done=1 时 |
|---|---|
| owner_refs | file→job 的持有，0 或 1；dup 不增加此账本。正常 owner 尚打开时可为 1，其它 operational 项仍应归零 |
| callback_refs / irq_refs | per-work DMA callback / PL IRQ context 保持的 job 引用，不是瞬时 CPU 执行数；真实 drain/退休后为 0 |
| executor_refs / recovery_refs / timer_refs | 已排队、正在执行或已启动的 actor 所持 job 引用；不只统计当前 runnable 的线程；最终为 0 |
| envelope_refs | 未投递的不可变成功 envelope 引用；最多 3，最终为 0 |
| context_refs | 活的 per-work DMA/IRQ context 对象数；最终为 0；缓存 job metadata 不计入 |
| module_pins | job 的 operational self-pin；有 DMA/IRQ、actor 或 envelope 可执行模块代码时保持，最终为 0；file_operations.owner 的 open-file 模块引用单独由内核管理 |
| buffers_live / buffer_bytes_live | 本 job 尚持有的 coherent allocation 数/字节；固定峰值 2/192，最终 0/0 |
| guard_failures / auto_gate_opens | 累计失败诊断；成功 run 均为 0 |

observer 的 open-file 引用、单次 QUERY 临时 kref 和设备缓存槽的基准 kref 不计入 operational 字段。它们保持 metadata 可观察，不授予访问已释放 DMA 内存的资格。cleanup_done 只在 coherent 已实际 free、operational refs/context 均归零后置 1，不能用 core.release_allowed 直接代替。RESOURCES_FREED 可能先于 cleanup_done，LATE_DELIVERY 明确验证此区别。

安全终态可以释放缓冲而保留内嵌聚合输出和结果 metadata；output_valid/output_consumable/buffers_reusable 仍原样反映 core 的语义，不等于 coherent buffer 仍存在。close 后 output_consumable=0；OFFLINE 即使已安全 free 也保持 buffers_reusable=0。

模块 self-pin 在硬件副作用开始前建立。最后 owner/observer 都退出不能让 pending callback、timer 或 recovery 的代码被卸载。安全 module exit 仍须 cancel/drain timer、flush 两类 worker、同步并释放 IRQ、释放 channels/MMIO/设备及缓存 metadata；不能利用最后 module_put 到 worker 函数 return 的短窗口卸载仍执行的代码。保留资源或 proof 未成立时不允许自动卸载。外部强制 unbind、overlay 移除、重编程 FPGA 和强制 unload 不属于本次验收路径。

## 9. 独立 runner、结果协议与证据

smoke 全程持有 observer FD，每次 START 新开 owner；依次执行 NORMAL、CLOSE_RX_ARMED、NORMAL、CANCEL_AFTER_START、NORMAL、LATE_DELIVERY、SUPERVISOR_OFFLINE。NORMAL 的两次复跑分别标记恢复首包。测试额外核验过早 OPEN_GATE 返回 EAGAIN、错误 gate 返回 EINVAL、重复合法打开幂等、活动槽 START 为 EBUSY、OFFLINE 后 START 为 ENODEV；这些调用不能提供虚构完成事实。

每次 QUERY 等待使用 CLOCK_MONOTONIC 的 15 s 绝对外部界限；超时只报告失败，不替代 core 的 job/recovery deadline。OFFLINE 观察和手动 OPEN_GATE 应位于恢复 1 s 到期之后、3 s 自动解除之前。某次查询没有捕获必需的稳定 gate 窗口，不能仅从最终状态倒推该用例通过。

用户态 smoke 根据快照独立核验后输出结果；内核只输出原始 `ASR_P3004_M6_ASYNC_TRACE <run_id> ...`。一次通过恰有下面九条结果、各一次、严格顺序；T 为对应实际十进制 token，七个 token 严格递增：

```text
ASR_P3004_M6_ASYNC <run_id> NORMAL token=T works=2 result=1 guards=1 cleanup=1 pass=1
ASR_P3004_M6_ASYNC <run_id> CLOSE_RX_ARMED token=T released=1 start=0 tx=0 result=3 reason=10 cleanup=1 pass=1
ASR_P3004_M6_ASYNC <run_id> RETRY_AFTER_CLOSE token=T works=2 result=1 guards=1 cleanup=1 pass=1
ASR_P3004_M6_ASYNC <run_id> CANCEL_AFTER_START token=T start=1 tx=0 result=3 reason=9 cleanup=1 pass=1
ASR_P3004_M6_ASYNC <run_id> RETRY_AFTER_CANCEL token=T works=2 result=1 guards=1 cleanup=1 pass=1
ASR_P3004_M6_ASYNC <run_id> LATE_DELIVERY token=T captured=7 pending_before=7 late=3 publications=1 cleanup=1 pass=1
ASR_P3004_M6_ASYNC <run_id> SUPERVISOR_OFFLINE token=T offline_before_gate=1 retained_bytes=192 release_after=1 reusable=0 publications=1 cleanup=1 pass=1
ASR_P3004_M6_ASYNC <run_id> FINAL_LEDGER coherent_live=0 coherent_bytes=0 callbacks=0 irq=0 executor=0 recovery=0 timer=0 envelopes=0 contexts=0 pins=0 pass=1
ASR_P3004_M6_ASYNC <run_id> PASS
```

每项成功还要求 publication_count=1、guard_failures=0、auto_gate_opens=0；最终账本必须来自真实 QUERY，不用硬编码“已经清理”。失败输出 `ASR_P3004_M6_ASYNC <run_id> FAIL stage=<稳定阶段名> errno=<数字>` 并非零退出，不输出 PASS。runner 拒绝缺行、重复、乱序、字段错误、异 run_id 或 FAIL/隔离混杂。smoke 的 0 退出与完整有序结果须同时成立。

raw trace 至少保存：epoch/token/work_seq/tag/cookie 和捕获/投递时刻；RX armed 的 CR/SR/address/BTT；START readback 与随后 TX issue；真实 callback_result、cookie 状态、S2MM_LENGTH 和 M6 IRQ 六项快照；副作用 stop ownership；双向 terminate 返回值及 CR/SR；GPIO assert/release 和 M6 reset 核验；reacquire 的同设备/IRQ enable；实际 allocation/free 与 actor ref 变化。QUERY 不能替代这些来源真实性证据。

原始日志的最小机器检查协议如下。每行均带上述 TRACE/run_id 前缀；表中省略前缀。整数身份与计数用十进制，原始寄存器用 8 位十六进制。可增加诊断字段，但不能省略表内字段。

| 记录 | 必需字段及边界 |
|---|---|
| JOB | `token epoch scenario works`；每 job 一次，在首次硬件动作前 |
| WORK | `token seq tag in out cap`；每 work 一次，FULL=16/8/40，TAIL=21/13/48 |
| ARM | `cr sr addr btt expected_addr expected_btt`；每 work 的成功 armed 见证一次，真实值满足第 5 节；尚未 armed 的合法轮询尝试另用 ARM_POLL，不计作成功见证 |
| START | `epoch tag active status ns`；匹配本 work 的 tag、active 和 BUSY |
| ISSUE | `token seq source cookie ns return_ns`；source=1 为 TX，2 为 RX；ns 在调用 issue 前取值，return_ns 在返回后取值，cookie 已绑定 |
| CALLBACK | `token source cookie ok count valid result cookie_status capture_ns` 加 DMA 原始状态；可用 source 方向的 `cr sr`，或完整 `tx_cr tx_sr rx_cr rx_sr` 并按 source 选择本方向校验；两种格式均不得缺少所用字段。如同时提供 alias，必须一致。RX count 为 reset 前实际长度；不要求 TX callback 到达时 RX 已完成 |
| IRQ | `token tag event status error in out`；保留同步探针六项原始快照，成功为匹配 DONE/无错/正确计数 |
| RELEASE | `token epoch ns`；真实 owning file 最后 `.release`，observer close 不产生此行 |
| OFFLINE | `token deadline now gate buffers bytes pins proof`；由独立 timer 首次发布时记录，不读 MMIO；受控窗口为 gate=8、buffers=2、bytes=192、pins=1、now>=deadline |
| STOP | `tx_cr tx_sr rx_cr rx_sr terminate_tx terminate_rx`；每 job 最终停止一次，两返回 0、双 RS/RESET=0/HALTED=1 |
| RESET | `before asserted released`；分别为 F6000400/F6000401/F6000400 |
| RESET_STATE | `ip abi build config status irq enable block shape work host expect_in expect_out active in out error hi_before lo hi_after`；ID 匹配生成头，其余 reset 值为零 |
| FREE | `token count bytes guards`；实际 dma_free_coherent 后，count=2、bytes=192、guards=1 |
| CLEANUP | `token callbacks irq executor recovery timer envelopes contexts pins`；每 job 一次，所有 operational 字段为零 |

JOB 到 CLEANUP 的硬件区间不能交叠，因此原有不带 token 的 ARM/STOP/RESET 行可由此区间关联；异步 RELEASE 可在正常 CLEANUP 后发生，按它自己的 token 归属。ISSUE 在返回后打印时，callback 日志可能已先打印，runner 必须以记录的 issue 时刻和身份判断，不错误要求 printk 的文本顺序等于中断顺序。

固定七 job run 应有 7 JOB、10 WORK/ARM、8 START、7 TX ISSUE 和 10 RX ISSUE、7 个 job 内的 STOP/RESET/RESET_STATE/FREE/CLEANUP。probe 时可在首个 JOB 之前另输出 RESET_STATE 初态核验，必须同样核对 ID/零值，但不计入 job 数。唯一正常 DMA 成功事实共 14 份、PL 成功事实共 7 份；真实完全相同的重复或恢复噪声另计，不能补足缺失的唯一事实。SUPERVISOR 的 OFFLINE 行必须先于该 job 的真实 STOP/RESET；close/cancel 的 TX ISSUE 为零。每个非 OFFLINE job 的通道重新申请与双 IOC/ERR enable 恢复也必须有原始 trace。

完整证据保存到新的 `reports/P3-004/<run_id>/`：profile/生成头/模块/用户程序/runner/hash、构建命令和退出码、目标 kernel/provider 身份、实际 IRQ 与 `/proc/interrupts` 前后、原始内核日志、用户态窗口快照及严格结果、最终引用和正常卸载记录。runner 失败、未知或隔离时保留模块/overlay/FPGA 状态，不能因用户态进程退出或超时自动 rmmod、撤销 overlay 或重编程。只有 smoke 退出 0、完整九行、原始 stop/reset 证据和 FINAL_LEDGER 均通过后，runner 才设置 unload_allowed 并正常 rmmod，随后确认 `/sys/module/asr_m6_async_probe` 和 `/dev/asr-m6-async-test` 消失；卸载失败仍为本 run 失败。

## 10. 需求映射与保留边界

| 本增量 | 关联需求 / S ID | 证明范围 |
|---|---|---|
| 独立 TX/RX/PL 与两 work 组装 | M00-TM-003/008、M05-TM-007/008/201；M5.S05/S06 | 同一 reducer 的真实源事实、身份、cookie、copy/retire/publication，不替代宿主全排列/同边沿测试 |
| RX armed 后真实 close、START 后 cancel、恢复首包 | M00-IF-015、M00-ERR-001、M05-TM-009、M05-ERR-002；M5.S06/S07 | file ownership、真实停止/reset、及时释放与新身份首包；无 TX 的受控介入点 |
| 真实事实迟投递 | M00-TM-008、M05-TM-007/008；M5.S06 | 原 job 引用、软件 envelope gate、终态不回写；不证明 provider 在同步之后违规执行 callback |
| 独立监督、OFFLINE 后迟 proof | M00-TM-201、M05-TM-201、M05-ERR-201；M5.S06/S07 | recovery worker 被软件 gate 停住时仍按期发布 OFFLINE、保留资源、真实迟证明后释放；不注入 provider 实际永久挂死 |

生产 staging ioctl 没有连接到此测试设备，模型/量化/真实 M7/M8、生产固定工作表及用户输出接口不在本增量。强制 remove/overlay、任意时刻的在途 TX/输出背压 close、全量多 job 并发、物理 callback 违背同步保证、provider 永久失效、ADC 并行及长期压力仍需独立证据。本测试通过只补充 T-DMA-04 / P3-004 的上述子项，不自动关闭整个任务或 G2。
