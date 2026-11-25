# M5 子模块实现设计

> v0.2 · 2026-11-15 · 8 个子模块 · 真实 BSP/provider 能力、资源与期限 TBD

导航：[实现入口](00_IMPLEMENTATION_INDEX.md) · [M5 行为规格](../05_SHARED_MEMORY_DMA.md) · [M3 实现](03_MODEL_PREPARATION_IMPL.md) · [M6 实现](06_ACCELERATOR_CONTROL_IMPL.md) · [测试计划](../../verification/TEST_PLAN.md)

> **适用状态：Proposed 实现参考。** 公共合同/父规格定义可观察行为；本文的内部结构和空载周期只约束选择该 reference profile 的实现，不是已测性能或生产冻结。不同内部代码须通过相同接口、数值、ownership 和异常测试。参数证据及状态以父规格配置表和公共合同为准。

## 1. 执行权与数据路径

```text
M4 → HAL JobPlanner → UAPI Validator → BufferRegistry
                                  → JobExecutor → ProviderAdapter → DMAEngine
                                         ├→ M6 register access
IRQ/callback → CompletionReducer ────────┤
cancel/error/deadline → RecoveryWorker ──┘
Audio → AudioPeriodService → independent provider channel / period leases
```

**Proposed 首版参考选择：** HAL 在 submit 前形成本 job 的所有输入 packets、完整工作描述和输出 copy plan；驱动校验/复制元数据并 pin 全部 Buffer 后，单 executor 顺序运行 work。每 work 的 RX Tile 缓冲复用，驱动把成功 Tile 的有效行复制到完整私有结果区。最终 job SUCCESS 由驱动在全部组装完成后发布，HAL 只把有效完整结果复制到 ORT。驱动不解析 ONNX，不运行浮点/量化 pack 算法。

输入 packets 必须容量可承受；M3 在构建时与 HAL 在 submit 前都校验，不足在启动硬件前失败。该基线明确了工作表 executor 所在位置，避免 HAL/驱动都认为对方完成了所有 work 或输出组装。后续按 work 动态打包/常量复用属于可评估优化，须保留同一 job 原子性。

| ID | 源码目标 | 所有权 / 入口 | 任务 / 测试 |
|---|---|---|---|
| M5.S01 | `ps/driver/asr_dma_provider.c` | 唯一 DMAEngine client；caps、prepare/issue/status/terminate | P3-001/004；T-DMA-01/04 |
| M5.S02 | `ps/driver/asr_uapi.c`、`ps/include/asr_uapi.h` | 用户结构解析、版本/范围/权限；不直接编程设备 | P3-002；T-DMA-01/02 |
| M5.S03 | `ps/driver/asr_buffer.c` | coherent 分配、handle/generation、map/lease/ref | P3-002；T-DMA-02/04 |
| M5.S04 | `ps/pl_hal/job_planner.cc` | M3 pack、不可变描述、容量/身份预检 | P3-002，P5-001；T-DMA-02、T-RUNTIME-03 |
| M5.S05 | `ps/driver/asr_job_executor.c` | 单 job/work 序列、M6 编程、接收先行、结果组装 | P3-004/006；T-DMA-01/04、T-INTEG-01 |
| M5.S06 | `ps/driver/asr_completion.c` | 事件归并、唯一终态与 wait/poll 唤醒 | P3-004；T-DMA-04 |
| M5.S07 | `ps/driver/asr_recovery.c` | 封闭编程、停 DMA/同步回调/reset/隔离 | P3-004/006；T-DMA-04、T-INTEG-01 |
| M5.S08 | `ps/driver/asr_audio_period.c` | 独立音频 SG 队列与 period lease | P3-005；T-DMA-03/04、T-AUDIO-04 |

## 2. 子模块操作规则

<a id="m5-s01"></a>
### M5.S01 — ProviderAdapter

probe 绑定固定 device tree/BSP 通道，记录 DMA device、方向、mask、模式、alignment、最大长度、residue 能力、终止语义和 reset 影响域。所有 DMA descriptor API 在此封装，其他模块不能直接写 DMA 寄存器。GP 访问 M6 与 DMAEngine 访问 DMA 是不同控制对象。

实现 `prepare_rx/tx, submit_desc, issue, snapshot_status, terminate, synchronize` 包装；submit 不等于运行。[DMAEngine client API](https://docs.kernel.org/driver-api/dmaengine/client.html) 区分 descriptor 提交、issue 和完成回调，实际能力需对固定 provider 验证。**RX armed** 必须有该 provider/硬件的可复现保证，不能以 `issue_pending()` 返回自动推导；缺此证据阻塞真实启动门槛。

领航者的 Simple AXI DMA 回环已验证 RX armed、实际接收长度、无发送源时的超时停机和恢复后首包。探针采用固定版本的 provider 与只读寄存器核验，正式 executor 的 M6 三方联合完成沿用本规格。[回环探针规格](M5_P3_004_DMA_LOOPBACK.md) · [实板报告](../../../reports/P3-004/20261124-navigator-dma-loopback/summary.md)

<a id="m5-s02"></a>
### M5.S02 — UapiValidator

每请求先复制固定 size/version 头，再按有界结构大小复制；未知必填版本/保留位/非法 count 拒绝。所有用户数组复制到内核拥有的 bounded memory 后再检查，不在运行期间反复读取可被用户修改的描述。句柄必须属于该 file context；输出复制目的地也是受管理 buffer slice。

生成显式定宽 UAPI，64-bit alignment、offset、endianness、最大 work 数和 ioctl 编码由 TBD-07 冻结；不导出内核指针。长度校验用减法或 checked add/multiply。用户提供的 work/block/hash 必须匹配已加载固定表的允许条目；copy plan 也须匹配合法输出覆盖，不能凭“在分配范围内”允许任意重叠输出。

<a id="m5-s03"></a>
### M5.S03 — BufferRegistry

对象字段为 owner、handle、generation、allocation DMA device、CPU/DMA 地址（仅内核）、size、mmap refs、job refs、CPU/device lease 状态、isolated 标记。分配/map 使用匹配设备的 coherent API；跨通道使用同一 allocation 前证明 DMA mapping 兼容，不能混淆 CPU physical 与 DMA address。

register/ref/lease 修改受 registry lock；回调只持已 pin 的对象不再查可能重用的 handle。显式release仍被映射/任务持有时BUSY且保留handle，fd close后延迟销毁；close/remove 先禁止新工作再安全回收。mmap 存在不授予 CPU 访问正在 DMA 的输出的权利；用户 wrapper 必须遵守 lease，驱动安全性仍依赖只编程已验证范围。旧capture_epoch的合法lease允许归还；allocation_generation错误或重复归还才拒绝，不能按当前epoch简单拒绝全部旧lease。

<a id="m5-s04"></a>
### M5.S04 — JobPlanner

完整流程为准备固定 job、提交并取得运行 JobToken、等待终态或取消并排空。当前 HAL 由 `PreparedJob` 持有 host TX 快照及固定表描述，由 `LinuxStagedJob` 管理原始分配及固定提交 token。该草案 token 只代表 staging 快照被保留。输入编码来自 M3，所有动态参数每次调用更新。[HAL 合同](M5_P3_002_HAL_STAGING.md) · [固定提交合同](M5_P3_002_FIXED_SUBMIT.md)

先计算峰值需求并分配，失败无 DMA。填充完毕后一次 submit；成功接受后 HAL 不再改输入，不读未完成输出；驱动按父规格 RX/KERNEL_ASSEMBLING/aggregate ownership 转移读取已完成 RX 并组装。完整输出内部格式与 M3 的 canonical tensor byte order 一致，ORT 输出转换在 M4 做。HAL 的 wait 不是另一套独立成功判定 FSM。

<a id="m5-s05"></a>
### M5.S05 — JobExecutor

使用有序 workqueue/可睡眠 worker，单设备只保留一个接受的逻辑 job。submit 在 submit/config→registry→job 顺序内完成校验、唯一槽预留、全 slice pin；之后存在可追踪 token。向用户返回 token 的拷贝失败时，内核仍保留 job 引用并触发安全取消，不能遗留无法回收的运行任务。

逐 work：清前次终态/诊断 → 安装 callback context/事件位/refs → 配置 M6 → RX prepare/submit/issue 并证明 armed → START → TX prepare/submit/issue → 阻塞等事件。每次编程前在 submit/config 保护下重查未 RECOVERING。回调可能早于 issue 返回，事件初始化不可后移。

三方完成后先校验长度/tag/epoch，再在驱动 worker 中按 M3 copy plan 将 RX Tile 组装到完整输出；此时仍未发布 job SUCCESS。复制不持 spinlock；复制前后检查取消，后检查决定能否发下一 work/最终发布。恢复必须等待 executor 退出复制/编程临界阶段后才能回收相关内存；executor 见 RECOVERING 后让出并结束当前工作，不反向等待 recovery worker。

<a id="m5-s06"></a>
### M5.S06 — CompletionReducer

[P3-004 异步事件归约合同](M5_P3_004_ASYNC_EVENTS.md) 给出可由内核和宿主复用的内部 API、事件身份、独立期限、发布边沿及停止证明。覆盖范围和平台结果见[归约验收](../../../reports/P3-004/20261124-m5-async-events/summary.md)。

[异步联合板测合同](M5_P3_004_M6_ASYNC_BOARD.md) 将同一个核心接入真实 DMA、M6 IRQ 和测试文件对象。[板测结果](../../../reports/P3-004/20261124-navigator-m6-async/summary.md) 记录真实 close、显式取消、迟投递和独立恢复监督的有界场景。

事件输入包含真实旧 job 对象引用、device_epoch/job_seq/work_seq、来源、状态和长度。IRQ/callback 只在 job lock 下置位/锁首错、唤醒 executor；不分配大内存、不组装、不同步终止。重复同一事件幂等；晚到旧 work 事件不进入当前 work 位图。

成功条件为当前 work 的 TX+RX+PL、全部状态/计数正确；逻辑 job 还需全部 work 组装完毕。终态发布锁内按 `error > cancel > now >= deadline > success` 重裁决。调用 wait 超期只返回 WAIT_EXPIRED；job deadline 从接受时计时，不能重试延长。终态一经发布即不可变，wait/poll 多个观察者读同一状态。

<a id="m5-s07"></a>
### M5.S07 — RecoveryWorker

先在 submit/config guard 下设置 RECOVERING，封闭新编程并快照已触及 descriptor/channel，随后释放锁。请求 M6 cancel、终止 DMA、在允许睡眠上下文同步 callback；等待 executor 不再读写 staging；隔离流并协调本地 reset。只在外部写停止/内部状态清理证据完整后发布可复用错误终态、递增 epoch。

无法停止则 DEVICE_OFFLINE、buffers_reusable=false，pin 隔离对象；不以超时结束了 wait 来推断 DMA 停止。callback 不等待自身；remove/close 复用同一恢复路径。HOST_TAG 在同 epoch 不重用，wrap 必须先完全静止并换 epoch。独立 Audio DMA 不因加速器故障被无条件 reset，共享复位影响需上报 discontinuity。

<a id="m5-s08"></a>
### M5.S08 — AudioPeriodService

[音频 period 所有权合同](M5_P3_005_AUDIO_SG_PERIOD.md) 定义可在 Linux 和宿主复用的状态、身份和停止证明接口。[核心验收](../../../reports/P3-005/20261124-audio-period-core/summary.md) 已覆盖乱序、归还、失效和迟证明。[HP1 拓扑校验](../../../reports/P3-005/20261124-audio-sg-hp1-topology/summary.md) 记录独立 S2MM SG 板级接入候选。

[合成 PCM 板级探针合同](M5_P3_005_AUDIO_SG_BOARD.md) 定义独立 S2MM SG 的三批描述符、跨 epoch 的 CPU lease、真实硬件停止证明和独立验收记录。相关子项已在领航者通过两轮验证。[Audio SG 实板验收](../../../reports/P3-005/20261124-navigator-audio-sg/summary.md) · [真实 MIC 有限录音合同](M1_M5_P2_004_MIC_BOARD.md)

每 slot 保存 epoch、预分配 sequence、descriptor 引用、lease 状态；状态包括 AVAILABLE/QUEUED_FOR_DMA/DEVICE_OWNED/COMPLETE/CPU_OWNED。显式归还才可重挂，不使用未证明独占的自动 cyclic overwrite。

callback 按 descriptor 序号登记完成，乱序到达先暂存，只有 expected sequence 可发布。acquire 返回 PcmPeriod+唯一 lease；release 校验 epoch/generation 并归还一次。旧 CPU lease 可跨恢复存在，但该 slot 不得进入新 epoch 队列；空闲 slots 不足时不启动。overflow 事件使所有未消费旧 epoch 无效，不能靠推算 seq*P 掩盖实际缺口。

## 3. 指标与精确验收

| 子模块 | F：硬判据 | D / M：容量/时延 |
|---|---|---|
| M5.S01 | DMA 寄存器控制者=1；非法 provider 能力不假支持 | 对齐/长度/armed/stop 条件由 TBD-04 证据决定 |
| M5.S02 | 越界、整数溢出、跨 owner、变更中描述均拒绝 | 最大 work/表长度 TBD-05/07；解析成本随有界描述长度记录 |
| M5.S03 | use-after-free/重复回收/非法地址发布=0 | pool 峰值与碎片/失败数；内存上界在 submit 前检查 |
| M5.S04 | 缺容量/格式失败硬件启动次数=0；输入接受后不变 | `input_bytes=sum(packet allocations)`；full pack bytes/time 实测 |
| M5.S05 | 在途 job≤1、在途 work≤1；RX 先于 START、TX；完整组装才成功 | 一份最大 RX Tile + 完整输出；每 work row copy 总计为输出 bytes |
| M5.S06 | 双完成=0；旧 callback 对新作业影响=0；WAIT_EXPIRED 不解 pin | IRQ/callback→唤醒/发布延迟 p50/p99，TBD-09 |
| M5.S07 | 外部未停不回收；停机失败必隔离 | stop/recovery deadline TBD-09；隔离内存单列，不能统计成已释放 |
| M5.S08 | CPU_OWNED 覆盖=0；lease 归还恰一次；新旧 epoch 不混合 | ring bytes=`N_period*4P` 加描述符；free-period 高水位/低水位与持有时长 |

coherent CPU 复制性能、音频并发下传输带宽、全 job 开销必须板测；DMA payload 不等于 DDR 总线实际流量。所有无法证明 armed/终止能力的 provider 保持 BLOCKED，mock PASS 不能关闭这些门槛。

## 4. 实施顺序

S01 能力审查 → S02/S03 单元负例 → S04/S06/S07 可控 mock → S05 loopback + M6 → S08 Audio SG → 联合压力 → 固定真实子图。mock 必须可注入 prepare/submit/issue 各阶段失败、回调先到、取消与最终组装竞争、终止失败和进程退出。

## 规范需求与验收入口

本模块实现受以下父规格规范性需求约束；内部参考结构不能替代它们：

[M05-ERR-001](../05_SHARED_MEMORY_DMA.md#m05-err-001)、[M05-ERR-002](../05_SHARED_MEMORY_DMA.md#m05-err-002)、[M05-ERR-201](../05_SHARED_MEMORY_DMA.md#m05-err-201)、[M05-FR-001](../05_SHARED_MEMORY_DMA.md#m05-fr-001)、[M05-FR-002](../05_SHARED_MEMORY_DMA.md#m05-fr-002)、[M05-FR-003](../05_SHARED_MEMORY_DMA.md#m05-fr-003)、[M05-IF-001](../05_SHARED_MEMORY_DMA.md#m05-if-001)、[M05-IF-002](../05_SHARED_MEMORY_DMA.md#m05-if-002)、[M05-IF-201](../05_SHARED_MEMORY_DMA.md#m05-if-201)、[M05-TM-001](../05_SHARED_MEMORY_DMA.md#m05-tm-001)、[M05-TM-002](../05_SHARED_MEMORY_DMA.md#m05-tm-002)、[M05-TM-003](../05_SHARED_MEMORY_DMA.md#m05-tm-003)、[M05-TM-004](../05_SHARED_MEMORY_DMA.md#m05-tm-004)、[M05-TM-005](../05_SHARED_MEMORY_DMA.md#m05-tm-005)、[M05-TM-006](../05_SHARED_MEMORY_DMA.md#m05-tm-006)、[M05-TM-007](../05_SHARED_MEMORY_DMA.md#m05-tm-007)、[M05-TM-008](../05_SHARED_MEMORY_DMA.md#m05-tm-008)、[M05-TM-009](../05_SHARED_MEMORY_DMA.md#m05-tm-009)、[M05-TM-201](../05_SHARED_MEMORY_DMA.md#m05-tm-201)。

每个 S ID 到 Requirement/Test 的逐项关系见[需求追踪](../../verification/REQUIREMENTS_TRACEABILITY.md)，上下游类型和所有权以[公共合同](../00_INTERFACE_CONTRACT.md)为准。P3-002 的主机参考覆盖 S02/S03 和 S04 的提交交接面。Linux staging 草案已实现 coherent 分配、TX 映射及部分 UAPI，板上与正式 job 路径继续按本规格验收。[主机参考合同](M5_P3_002_SUBMIT_MOCK.md) · [Linux staging 合同](M5_P3_002_LINUX_STAGING.md)

### 监督与回收补充

S06配置独立deadline唤醒源，S07的恢复监督不与可能阻塞的provider操作共用唯一worker。当前work截止时间包括输出row copy，成功发布前重新裁决；RX Tile只在copy完成后复用，CPU aggregate由内核写、用户SUCCESS后读。停止等待可超时为OFFLINE但不能解pin；module/device对象也须保持回调可调用的生存期，未退出引用不能卸载相关回调代码。

RX armed与START读回的等待在submit/config guard外进行，下一次编程先重新获得guard并检查RECOVERING/期限。不能持该锁等需要恢复路径才能解除的硬件条件。
