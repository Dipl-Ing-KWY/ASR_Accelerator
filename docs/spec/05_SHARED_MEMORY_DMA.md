# M5 — Shared Memory & DMA Specification

> v0.4 · 2026-11-15 · Linux Driver / HAL / AXI DMA · 分配与传输方案已定义，目标内核/IP 兼容性待 PoC

导航：[总体设计](../OVERALL_DESIGN.md) · [接口契约](00_INTERFACE_CONTRACT.md) · [M1](01_AUDIO_CAPTURE.md) · [M4](04_ASR_RUNTIME.md) · [M6](06_ACCELERATOR_CONTROL.md) · [M7](07_DATAFLOW_BUFFER.md) · [测试计划](../verification/TEST_PLAN.md)

## 工程阅读入口（统一质量结构）

| 质量项 | 本模块的明确答案 / 权威位置 |
|---|---|
| Overview & Scope | 唯一DMA/内存/job服务；不解析ONNX/自建PL数学；原第1节保留 |
| Dependencies & Architecture | M4/M1音频控制→M5→DMA/M6；M3生成表；内部 8项：provider、UAPI、buffer、HAL planner、executor、completion、recovery、audio |
| Interface Specification | [公共类型/端口/API](00_INTERFACE_CONTRACT.md)是权威，本文既有接口/格式章节细化本模块 |
| Functional Requirements | 正文M05-FR/IF/TM/NUM/ERR编号；旧编号只作兼容别名 |
| Timing & Concurrency | 正文v0.2行为章节的FSM/事件；本次补充关闭边界分歧 |
| Memory & Dataflow | 正文布局/生命周期及[子模块实现](implementation/05_SHARED_MEMORY_DMA_IMPL.md)的角色/容量表 |
| Configuration & Parameters | 本文末配置状态表；状态与运行时可变性分开 |
| Performance & Resource | 原预算章节及实现指标；F为期望、D为公式、M为待测，不填假结果 |
| Verification & Acceptance | [逐项追踪](../verification/REQUIREMENTS_TRACEABILITY.md)与[测试执行合同](../verification/TEST_PLAN.md)；NOT_RUN |
| Open Issues & Risks | P3-001～006；provider审查、loopback/停止与压力；影响全部数据通路；[TBD登记](../decisions/ARCHITECTURE_DECISIONS.md)不因本次修订关闭 |

## 1. 所有权与硬件拓扑

<a id="m05-fr-001"></a>
**M05-FR-001**（兼容别名 `M5-001`）：M5 是 DMA 设备、DMA-capable memory、设备地址及作业生命周期的唯一拥有者。M4 使用 handle API，M6 只配置本地工作流；不得同时由 DMAEngine 驱动和自定义代码直接写同一 DMA IP 寄存器。

```text
M4 Custom Op → HAL → 项目内核驱动 → DMAEngine provider → 加速 AXI DMA
                       ├─ GP AXI4-Lite → M6
                       └─ coherent allocations / mmap
音频控制/消费 → 同一内存管理原则 → 独立 Audio AXI DMA S2MM
两条数据通路 → HP / DDR（共享带宽，具体端口分配 TBD-04）
```

V1 优先 Linux DMAEngine client + 固定 BSP 的 Xilinx/AMD provider。加速器初始每 work 单次双向传输，优先评估 Simple DMA；具体 provider 是否支持所需模式必须以 TBD-04 验证，不能仅因 API 存在即宣告可用。

音频采用 **SG 描述符队列、完成后由软件显式归还/重挂 period** 的 V1 设计，防止未消费内存被硬件无条件覆盖。纯 cyclic ring 不具有自动 CPU 独占保障，暂不作为已确认方案；若后续选用，必须另行证明消费期限和覆盖检测。音频不与计算交替争抢同一通道。

## 2. 内存分配与映射

<a id="m05-if-001"></a>
**M05-IF-001**（兼容别名 `M5-002`）：使用 `dma_alloc_coherent()` / 对应 `dma_mmap_coherent()` 建立用户映射，正确匹配 allocation 的实际 DMA device、长度与生命周期。内核保留 CPU 地址和 `dma_addr_t`，仅向应用暴露 handle/映射偏移。跨设备共享必须有有效映射，不能假设同一个 CPU 物理地址就是每个设备都能用的 DMA 地址。

<a id="m05-fr-002"></a>
**M05-FR-002**（兼容别名 `M5-003`）：V1 池为按实际工作集确定的有界容量，可由多个受管理分配组成；不要求一次分配一块巨大连续内存。池大小、CMA/保留内存配置、对齐、单 buffer 上限 TBD-05。原总体设计中的 32–64 MiB 仅是历史探索建议，不能直接据此预留或当作容量需求。

普通 ORT Tensor/权重保留在常规内存；V1 复制进出 coherent staging。HP 路径不提供本方案依赖的硬件缓存一致性；coherent API 的映射属性由平台实现，CPU 访问带宽需测。V2 cached streaming mapping 必须另设 ownership 和 sync 协议，不能将其 API 混入 V1 映射。

<a id="m05-tm-001"></a>
**M05-TM-001**（兼容别名 `M5-004`）：未到 DMA completion 时不能读取结果；即使 coherent，也必须以锁、完成量、必要的内存屏障/MMIO ordering 保证发布顺序。禁止用户态以 `/dev/mem` 操作普通 DDR 或对任意 malloc 使用裸缓存维护。

依据：[Linux DMA API](https://docs.kernel.org/core-api/dma-api-howto.html)、[DMAEngine client API](https://docs.kernel.org/driver-api/dmaengine/client.html)。具体设备与映射关系必须在驱动审查中证明。

## 3. HAL / UAPI 语义

遵循 [M00-IF-010、M00-IF-011、M00-TM-001、M00-IF-012、M00-IF-013](00_INTERFACE_CONTRACT.md)。下面是语义要求，**不是已冻结函数签名或 ioctl 编号**。

| 操作 | 必须行为 |
|---|---|
| open/query_caps | 返回 ABI/build/config ID、传输上限、对齐、可用池、支持 block/shape、设备健康状态 |
| allocate/map | 返回有效范围内 handle 和 generation；mmap 只映射所属分配，不接受原始 DMA 地址 |
| submit | 验证所有 slice、shape/table 身份；保留引用，返回 epoch+job token；拒绝重叠写及第二个在途逻辑任务 |
| wait | 等待逻辑任务所有 work 成功并完成输出组装；超时不自动释放 Buffer |
| cancel_and_drain | 停止传输和本地工作，等待旧回调结束；返回可安全回收或 OFFLINE 隔离状态 |
| release/close | 持有 mmap、异步任务或回调引用时延迟释放；关闭 fd 不允许触发 DMA use-after-free |

<a id="m05-if-002"></a>
**M05-IF-002**（兼容别名 `M5-005`）：UAPI 使用显式定宽整数、结构 size/version、保留位、明确 byte order；ARM32 下 64-bit 字段对齐需固定。检查权限/句柄归属、allocation generation、长度加法溢出、shape 乘积溢出、DMA mask、DRE/对齐约束和传输上限。错误数值、ioctl 编号、布局为 TBD-07，冻结时生成公共头文件。

## 4. 一个逻辑任务的执行

1. M4 提供已验证输入，M5 按不可变 manifest 检查 work 表；所有输出位置/长度互不非法重叠。
2. HAL 在 submit 前按 M3 规则准备全部 `参数段 → A/B K 分片` packets，驱动 pin 并顺序选择各 packet；复用 RX Tile、逐行组装 CPU aggregate。具体容量必须先校验，驱动只执行固定 byte copy plan，不解析 ONNX。
3. 配置 M6 的 block/shape/work/tag/字节数，清旧终态；先启动接收，再启动 M6，最后启动发送，遵循 M00-TM-002。
4. 等待 MM2S、S2MM、M6 三方完成，校验长度、状态和 epoch；单个 IRQ 不代表逻辑作业完成。
5. 将该输出 Tile 放到逻辑输出对应位置；全部 work 成功后才能发布完整输出。任一 work 失败使整个逻辑输出无效。

<a id="m05-tm-002"></a>
**M05-TM-002**（兼容别名 `M5-006`）：长度正确性由 DMA status/residue（若 provider 可靠支持）和 M6/M7 有效字节计数共同确认。若 provider 无法提供可靠实际长度，必须保留 M7 计数及 packet/TLAST 检查并验证 DMA completion 条件，不能把“没有报错”当作接收长度证明。

<a id="m05-tm-003"></a>
**M05-TM-003**（兼容别名 `M5-007`）：job 执行期限从 submit 接受时开始，每个 work 另有受 job 总期限约束的期限；具体定义见第 9 节。超时值依据实测正常上界及余量制定，当前 TBD-09，不使用任意固定毫秒数。wait_deadline 仅限制调用等待，不等于 job 超时或 Buffer 释放许可。等待使用 IRQ/阻塞同步。

## 5. Audio DMA 与 ring

<a id="m05-tm-004"></a>
**M05-TM-004**（兼容别名 `M5-008`）：每个 period 状态为 AVAILABLE → DEVICE_OWNED → COMPLETE → CPU_OWNED → AVAILABLE。只有软件归还后才重挂对应 SG 描述符。DMA descriptor 和 payload 分别满足 provider 的分配、对齐及可见性要求；环内同一 slot 不可重复入队。

M1 每 P 个样本 TLAST，descriptor 长度为 `4*P`，period sequence/epoch 与硬件采样计数关联。M5 完成回调只做最小登记与唤醒；M2 在允许的消费期复制后归还。若无空 period，可让数据通路背压直到触发 M1 可观测 overflow，不能覆盖 CPU_OWNED 数据。稳定连续性依赖预挂描述符深度、FIFO 和处理能力，须联合压力测试。

<a id="m05-err-001"></a>
**M05-ERR-001**（兼容别名 `M5-009`）：音频停止、错误恢复或参数修改时，先停止新 period，终止相关 DMA 并同步回调，再清 FIFO/半 period；旧 epoch 的回调不能发布为新 period。加速器故障不应复位独立音频 DMA，除非共享 reset domain 使其不可避免；该情况必须作为音频 discontinuity 处理。

## 6. 异常恢复与并发

遵循 M00-ERR-001：拒绝新提交 → 标记所有相关 buffer RECOVERING → 终止 DMA 通道并等待真正停止/回调退出 → 清理/复位本地 M6/M7/M8 → 清旧 IRQ/队列 → 增加 epoch → 恢复服务或 OFFLINE。

<a id="m05-err-002"></a>
**M05-ERR-002**（兼容别名 `M5-010`）：DMAEngine terminate/synchronize 的使用依目标内核上下文规则；不可在不允许睡眠的回调中同步等待自身退出。异步终止必须在可睡眠上下文同步完成后才能 free。设备复位失败时保留隔离 buffer 并报 OFFLINE，不能因用户 wait 返回 TIMEOUT 即释放内存。

回调引用 job token 和 epoch，不依赖可被复用的裸数组索引。重复 IRQ、取消后晚到 IRQ、设备 remove、进程退出、映射仍存活等都要覆盖。对所有逻辑任务设置单一终态，防止完成/取消同时发布两次。

## 7. 预算与可观测项

内存账本包括：CPU 权重/激活、ORT arena、状态、staging 输入/输出、audio periods、DMA descriptors、线程栈、内核及 CMA 可用空间。映射到用户 RSS 的 coherent 内存不得再重复加总；板级 DDR 1 GB 与 `/proc/meminfo` 实际可用量分开报告。

记录分配峰值、分配失败、复制字节、每通道传输字节/时延、提交开销、IRQ 等待、故障/恢复次数。DMA 峰值带宽、并发音频影响、池大小、对齐/DRE 参数和最长传输全部 TBD-04/05/09。

## 8. 验收与未决事项

[T-DMA-01/02/03](../verification/TEST_PLAN.md) 覆盖 loopback、多长度/边界/非法句柄、长时重用、音频与推理并发、未消费 period、不规则 TLAST、超时/取消/关闭后回调、复位后首任务。正确性要求逐字节相同、无未解释旧数据、无越界/泄漏/双完成。

驱动选择/IP 模式与 device tree TBD-04；内存预算 TBD-05；UAPI TBD-07；性能及超时 TBD-09。关闭证据登记在 [ADR](../decisions/ARCHITECTURE_DECISIONS.md)。DMA IP 行为参考 [PG021](https://docs.amd.com/r/en-US/pg021_axi_dma)，不能把手册示例当本板已验证配置。

## 9. v0.2 并发、提交与回收的完整协议

### 9.1 锁与线性化点

<a id="m05-tm-005"></a>
**M05-TM-005**（兼容别名 `M5-101`）：V1 使用以下逻辑保护域，具体内核原语按上下文选定：

| 保护域 | 负责内容 | 不允许的操作 |
|---|---|---|
| submit/config mutex | 单在途逻辑 job 预留、profile/配置更换、提交编程串行化 | 持锁等待 job/回调退出；与恢复互相等待 |
| per-job state lock | 事件位图、首错、终态、取消/期限裁决 | 分配、用户拷贝、DMA terminate_sync 或其他睡眠调用 |
| buffer registry lock | handle/generation、lease/refcount、映射范围 | 用同名新 handle 替代尚有旧引用对象 |
| recovery worker | 慢速 DMA 停止、回调同步、隔离/reset、引用回收 | ISR/回调中同步等待自身结束 |

submit 的线性化点是在串行化保护下验证通过、原子预留唯一设备槽并 pin 全部 slice。此点之前失败，无 DMA/MMIO启动、无 token、撤销临时引用；此点之后返回 token，并通过该 token 报后续成功/失败，不能“已经启动设备但返回无 token 的普通参数错误”。busy 不能隐藏排队。

回调进入只取得 job 引用，短暂更新 state lock 下的事件并唤醒 executor。嵌套锁顺序固定为 submit/config → buffer registry → per-job；回调不反向获取前两者。取消先记状态/取引用，释放锁后排队 recovery。recovery 首先短暂取得 submit/config 锁，封闭新编程并快照所有已触及通道/描述符，释放后才 terminate/synchronize。executor 每次编程前在同一保护域检查非 RECOVERING：因此取消前最后一次 issue 也被恢复快照覆盖，禁止 terminate 后 executor 又启动 DMA。本版唯一工作表 executor 位于内核；HAL 只准备 immutable packets/描述并调用 UAPI，不另起逐 work 执行循环。

### 9.2 每个 work 的精确启动顺序

<a id="m05-tm-006"></a>
**M05-TM-006**（兼容别名 `M5-102`）：同一 executor 执行：

1. 确认前 work 完全结束且无未清 IRQ；保存前次诊断，清终态，核对 M6 IDLE。
2. 固定本 work 输入/RX slice；packet 已在整个 job 被接受前填完，此处不得再次由 HAL 修改。输入保持设备只读 lease，RX Tile 进入设备写 lease。清本 work 的 `tx_done/rx_done/pl_done/error`，安装所有回调及完整 token，不能在 issue 后才初始化事件位。
3. 向 M6 写配置，使用平台正确 MMIO ordering/readback 确认写已到达；仅凭 CPU 普通 store 顺序不够。
4. 准备、提交并 issue S2MM；确认目标 provider 定义的 receive-armed 条件成立。`prep` 只创建描述符，`submit` 只入队，均不能单独当作已经接收就绪。provider 若不能给出可证明的启动保证，需要适配/测试关闭 TBD-04，不能固定 sleep 猜测。
5. 提交 START，按 M6 的 ACTIVE_TAG/STATUS 读回见证确认接受，不将普通CPU写返回当BRESP；若硬件配置校验立即报错，转恢复，不继续正常路径。
6. 准备/提交并 issue MM2S，随后释放提交锁，阻塞等待事件。任何中间步骤失败都进入同一恢复路径，已 arm 的 S2MM 也必须终止。

DMA callback 可能在 issue 函数返回前到达，因此所有对象/事件/引用必须预先就绪。M6 DONE、MM2S completion 和 S2MM completion 不存在软件可依赖的固定到达顺序。Linux DMAEngine 的准备、入队、启动和终止语义以固定内核接口验证：[DMAEngine API](https://docs.kernel.org/driver-api/dmaengine/client.html)。

### 9.3 联合完成的事件归约

<a id="m05-tm-007"></a>
**M05-TM-007**（兼容别名 `M5-103`）：同一 work 的每个事件更新保存在已 pin 的对象中。重复事件幂等，不重复完成；错 epoch/tag/cookie 事件不能置当前 work 的完成位，并记录 stale_event。旧事件仍可能释放自己持有的引用，但不能释放新对象。

```text
# callback/ISR only latch events and wake this executor; they do not copy output
assembly_claimed_here = false
under job_state_lock:
  if already_terminal: record_duplicate_only; return
  inspect_matching_event_bits_and_raw_errors()
  if known_error: choose_recovery(error)
  elif cancel_requested: choose_recovery(CANCELLED)
  elif now >= min(job_deadline, active_work_deadline): choose_recovery(TIMEOUT)
  elif tx_done and rx_done and pl_done and not assembly_already_claimed:
      if status_counts_identity_invalid: choose_recovery(ERROR)
      else:
          claim_assembly_once_for_this_work()
          assembly_claimed_here = true
outside locks:
  if assembly_claimed_here:
      copy_result = copy_tile_rows_into_private_aggregate()
      next_work = false
      under job_state_lock:
          if copy_result_failed: latch_first_output_assembly_error()
          recheck_error_cancel_job_and_active_work_deadline()
          if no_recovery:
              mark_work_assembled()
              if last_work: publish_job_success_once()
              else: next_work = true
      if next_work:
          recheck_not_recovering_under_config_guard_before_next_programming()
# otherwise remain waiting or let recovery run; no assembly/publication on partial events
```

tile 组装仅写 job 私有逻辑输出，未发布 job 成功前调用者不得消费。若最后 work 已完成但 cancel 先于最终发布取得状态锁，job 仍取消。成功发布后 cancel 返回既有成功状态、不重置设备或改写该结果。原始错误状态须在 IRQ ack/W1C 清除前保存；不得只依 completion callback 没报错就省略长度/计数验证。

### 9.4 超时、取消与恢复 FSM

<a id="m05-tm-008"></a>
**M05-TM-008**（兼容别名 `M5-104`）：`job_deadline=accepted_time+job_budget`；`work_deadline=min(job_deadline, work_start_time+work_budget(profile))`。预算单位和来源固定，数值 TBD-09；重试/WAIT_EXPIRED 不延长 job 期限。wait 返回 WAIT_EXPIRED 时 buffer 仍被持有；应用可以再 wait 或 cancel_and_drain。

| 状态 | 事件/动作 | 后继 |
|---|---|---|
| RESERVED/PREPARING | 预留成功、准备/编程 | RUNNING；任何失败 → RECOVERING |
| RUNNING | 三方成功，当前 tile 组装 | 下一 work 的 PREPARING，或发布 SUCCESS |
| RUNNING/PREPARING | 错误/取消/期限到 | RECOVERING；禁止新 work，记录首次恢复触发原因 |
| RECOVERING | 标记 buffer 不可复用；屏蔽/记录错误 IRQ；请求 M6 cancel；终止已触及 DMA 通道 | 保持，直到 callback 同步/外部写停止 |
| RECOVERING | DMA 已停止；隔离流，协调本地 reset；旧回调引用安全退出 | 锁内按已知错误、取消、执行超时的优先级确定最终 ERROR/CANCELLED/TIMEOUT，保留首次触发原因；输出无效，设备回空闲并递增 epoch |
| RECOVERING | 无法证明旧写已停止 | 发布 DEVICE_OFFLINE + buffers_reusable=false；保留隔离/pin；不能伪报已回收 |

M5 不能先无限等 M6 quiescent 再停 S2MM，因为外部 stalled beat 可能正等 DMA。正确性要求是 DMA 终止与本地取消协调，最后必须同时证明“旧 DDR 写不再发生”及“旧流/计算不会重现”。若 reset 影响其他通道，必须同时结束相应 epoch。

### 9.5 Buffer 与音频 period 状态细化

<a id="m05-tm-009"></a>
**M05-TM-009**（兼容别名 `M5-105`）：TX packet 在 submit 前由 HAL 独占准备，接受后 immutable，设备只读。RX Tile 在 DMA_IN_FLIGHT 只允许设备写；当前 work 三方完成及状态/长度核验后进入 KERNEL_ASSEMBLING，内核可读 RX 并写 CPU aggregate。aggregate 从未作为 S2MM 目标，仅内核可写；用户在 job SUCCESS 发布后才可读。读/写 lease 不是“指针可见就可用”；mmap 长期存在也不能绕过所有权。显式release在仍有mmap/lease/in-flight引用时返回BUSY并保留handle；fd close则延迟销毁对象，不能立即回收地址。

音频 slot 采用 `AVAILABLE → QUEUED_FOR_DMA → DEVICE_OWNED → COMPLETE → CPU_OWNED → AVAILABLE`。描述符只在 AVAILABLE 出队一次；DMAEngine 尚未 issue 的 QUEUED slot 也不允许 CPU 修改。回调校验 epoch/cookie/长度后发布 COMPLETE，acquire 原子转 CPU_OWNED，release 原子归还；双 acquire/release、错误allocation generation或不匹配lease identity均拒绝。有效旧capture_epoch的已授予lease仍可归还，只禁止重新发布旧音频；不能以当前epoch不同拒绝合法归还导致泄漏。

period sequence 按采集描述符顺序分配，不按 IRQ 到达顺序分配。若回调乱序，先存 COMPLETE 元数据，只按 expected sequence 向 M2 交付；前序错误/超时使整个 epoch 失效，不跳过缺口。重挂 slot 必须取得新的 sequence/cookie，停止时队列内和设备持有的描述符一并取消。consumer 已获得的旧 lease 在 reset 后仍有效到其归还，但只能完成本地清理并释放，不再发布旧音频。旧 CPU lease 未归还的 slot 不得重新挂入新 epoch；只有足够无 lease 的 period 已准备好才允许重启，不能 reset 后强制复用原地址。

每个健康 epoch 的首个完整样本 index=0，固定 P 下 period 的 first_sample_index=sequence*P，乘法必须检查溢出；这个推导依赖 M1 的连续采集约束，不能反过来当作没有丢样的证据。M1 报 overflow/FRAME_ERROR 后即使之前已按该公式生成 metadata，仍按 epoch invalidation 作废未消费数据。

### 9.6 对抗性时序用例

<a id="m05-fr-003"></a>
**M05-FR-003**（兼容别名 `M5-106`）：T-DMA-04 至少列举以下事件顺序，并验证唯一终态/引用归零条件：

- S2MM callback 先于 issue 返回；M6 DONE 早于 S2MM；三事件的所有排列和重复事件。
- wait 超时但 job 未超时；job_deadline 与三方完成同判定点；最后输出组装与 cancel 竞争。
- ARM32 长度相加溢出、submit 预留前失败、S2MM 已 arm 后 START/MM2S 失败。
- fd close 但 mmap/回调仍有引用、旧回调晚到、handle 重用、无法终止导致 OFFLINE。
- Audio period 回调乱序、CPU 持有 slot 时暂停消费、stop 与 completion 同时到达、新 epoch 第一个 period。

这些用例首先使用可控 mock/仿真形成精确事件日志，再补目标 provider/板测，不因 mock 通过而关闭真实停机能力的 TBD。

## 10. v0.3 子模块实现与指标

[M5 子模块实现设计](implementation/05_SHARED_MEMORY_DMA_IMPL.md) 将本模块拆为 8 个可交接单元（M5.S01～M5.S08），给出源码目标、API/端口、状态与存储所有者、具体算法、实施顺序和逐项验收指标。它收敛首版内部实现选择，不改变本文已定义的边沿、数值和异常合同。

实现时同时读取[联合参数与指标入口](implementation/00_IMPLEMENTATION_INDEX.md)，按同一 profile 生成常量/接口和测试配置。功能硬约束、参数推导值与待实测门槛分别记录；未完成模型/硬件证据的数值仍为 TBD。所有子模块当前尚未实现，文档拆分不代表测试通过。

## 11. 审查补充与配置状态

| 分类 | 状态 / 可变性 | 依据、前置与影响 |
|---|---|---|
| 用户架构与职责 | Fixed；不允许内部实现改变边界 | 公共合同第12节；唯一DMA/内存/job服务；不解析ONNX/自建PL数学 |
| 逻辑API/协议、本文行为 | Proposed Contract；同版本profile内必须兼容 | 先生成共同header/package与负例，TBD-07冻结；不等同于实测通过 |
| 本模块参数 | provider/mask/DRE/地址/IRQ为TBD-04；内存/期限TBD-05/09；executor/staging为Proposed参考 | P3-001～006；provider审查、loopback/停止与压力；影响全部数据通路 |
| 内部结构/周期 | Proposed参考；选择后绑定profile；不得随运行任意改 | 53个S ID保留；替代代码必须通过同一接口/数值/异常测试 |

### Buffer 角色、执行期限与恢复监督

<a id="m05-if-201"></a>
**M05-IF-201**：每个job的角色迁移如下。lease是合法访问权，ref/pin是生存期，两者不得混同。所有相关allocation在submit接受时pin至安全结束；用户映射存在不允许绕过角色访问。

| 区域 | 准备期 | 执行/组装期 | 发布/复用条件 |
|---|---|---|---|
| TX packets | HAL独占写并封存 | DMA只读，HAL不可改；固定输入不与其他可写区重叠 | job安全终态后解除lease |
| RX Tile | 内核预留，用户不可读 | S2MM设备写 → 三方完成/长度校验 → KERNEL_ASSEMBLING内核读 | 本work copy全部完成且无取消/期限错误后才可重用于下一RX |
| CPU aggregate | 内核预留，用户不可读 | 内核按已校验copy plan独占写；从不作为S2MM目标 | 全work组装后SUCCESS release-publish，wait acquire后用户可读 |
| Audio period | AVAILABLE/QUEUED | DEVICE_OWNED → COMPLETE → CPU_OWNED | 唯一lease释放且旧DMA不再访问后才重挂 |

<a id="m05-tm-201"></a>
**M05-TM-201**：执行期限由独立单调timer/delayed-work/等价deadline唤醒源监控，不依赖IRQ或用户wait。job_deadline自接受起生效；work_deadline自开始准备该work起，直到该work输出copy完成才停止；包括programming、DMA、PL、等待与组装。更新状态和最终发布时都检查 `now>=min(active_work_deadline,job_deadline)`；时间加法溢出拒绝。timer只锁存到期/唤醒，不在timer/IRQ中阻塞terminate。收尾取消timer并同步其引用，避免旧timer触发新job。

submit/config guard只包围一次有界编程操作和RECOVERING检查。等待RX armed、START读回进展或其他硬件条件时释放该guard并保留对象引用；取得进展后重新加guard并检查未取消/未超期才启动下一动作。不得持guard阻塞等待一个需要recovery取得同guard才能解除的条件。provider调用本身阻塞时由独立监督隔离对象，不能承诺通过强杀工作线程安全解除DMA。

<a id="m05-err-201"></a>
**M05-ERR-201**：恢复超期的监督与可能阻塞的provider停止调用不能占同一唯一工作线程。监督者可将设备/作业标DEVICE_OFFLINE且buffers_reusable=false，并保持所有DMA/executor/callback/timer引用；阻塞停止操作仍持引用，其未来返回不得改写已发布终态。只有独立证据确认停写、executor不再copy及全部回调退出才回收。重新启用设备需要显式重新探测/协调reset和新epoch，不能自动把OFFLINE改成正常SUCCESS。

验证：T-DMA-04 关闭全部callback后仅推进虚拟单调时钟，必须进入RECOVERING；在最后row copy中使deadline到达则不发布SUCCESS。provider永久不返回时监督仍发布OFFLINE且pin不为0；最终停机证据到达前任何release均不得使该内存可重用。

## 中文 TTS 播放扩展的衔接（2026-11-27）

[M11 播放](11_AUDIO_PLAYBACK.md) 增加音频 TX 消费者，M5 仍是 DMA 唯一 owner。新 TX 通道、coherent period、lease、用户映射/UAPI、提交/完成与取消证据由 P9-T03/04 冻结；旧 Audio RX、固定加速器 work 和任意在途区域不得被播放复用覆盖。模型权重和普通 ORT 中间结果不因此迁入 DMA pool。

通道绑定、provider、末 period 有效帧/对齐、复位影响与回调同步必须有明确证据。TX descriptor 完成可证明该 period 设备读结束的条件须由 provider 核验；它不证明 FIFO/移位器/DAC 已播完。M11 与 M9B 使用分别可观测的停止/输出静默证明，再允许复用内存与恢复采集。参见 [M00-IF-302](00_INTERFACE_CONTRACT.md#m00-if-302)、[M00-TM-302](00_INTERFACE_CONTRACT.md#m00-tm-302)。既有 CMA 和故障恢复 Issues 继续跟踪，不以新文档关闭。

### V06-01 独立 matrix profile（v1 开发接口冻结）

M5 独占 DMA 映射、job lease、提交与回收；停写不明则隔离资源。[合同与开放项](implementation/M5_M6_M7_MATRIX_JOB_V1.md)
