# M6 — Accelerator Control Specification

> v0.4 · 2026-11-15 · PL / AXI4-Lite / 固定工作流  
> 以下寄存器偏移是本轮提出的设计布局，非现有 IP 或实测地址；待 TBD-07 联合冻结。

导航：[总体设计](../OVERALL_DESIGN.md) · [接口契约](00_INTERFACE_CONTRACT.md) · [M5](05_SHARED_MEMORY_DMA.md) · [M7](07_DATAFLOW_BUFFER.md) · [M8](08_COMPUTE_ENGINE.md) · [测试计划](../verification/TEST_PLAN.md)

## 工程阅读入口（统一质量结构）

| 质量项 | 本模块的明确答案 / 权威位置 |
|---|---|
| Overview & Scope | 本地work控制与寄存器；无DDR地址/DMA编程；原第1节保留 |
| Dependencies & Architecture | M5 GP→M6→M7；M3固定ROM；内部 6项：AXIL、regs、validator、sequencer、IRQ、counters |
| Interface Specification | [公共类型/端口/API](00_INTERFACE_CONTRACT.md)是权威，本文既有接口/格式章节细化本模块 |
| Functional Requirements | 正文M06-FR/IF/TM/NUM/ERR编号；旧编号只作兼容别名 |
| Timing & Concurrency | 正文v0.2行为章节的FSM/事件；本次补充关闭边界分歧 |
| Memory & Dataflow | 正文布局/生命周期及[子模块实现](implementation/06_ACCELERATOR_CONTROL_IMPL.md)的角色/容量表 |
| Configuration & Parameters | 本文末配置状态表；状态与运行时可变性分开 |
| Performance & Resource | 原预算章节及实现指标；F为期望、D为公式、M为待测，不填假结果 |
| Verification & Acceptance | [逐项追踪](../verification/REQUIREMENTS_TRACEABILITY.md)与[测试执行合同](../verification/TEST_PLAN.md)；NOT_RUN |
| Open Issues & Risks | P3-003/P4-004；AXIL BFM、ROM与三方完成；影响M5/M7；[TBD登记](../decisions/ARCHITECTURE_DECISIONS.md)不因本次修订关闭 |

## 1. 范围

<a id="m06-fr-001"></a>
**M06-FR-001**（兼容别名 `M6-001`）：M6 管理一个硬件 work：接收配置、验证固定表项、锁存任务、驱动 M7/M8、报告本地完成/错误。M5 顺序提交 work 并负责 DMA。M6 不掌握 DDR 地址，不编程 AXI DMA，不解析 ONNX，不执行任意指令流。

GP 控制基地址、IRQ 接线和实际 AXI 时钟为 TBD-04；32-bit 寄存器数据宽度是本设计选择。完整工作身份由 build/config ID、block_id、shape_id、work_id 和 host tag 确定。

## 2. AXI4-Lite 访问规则

<a id="m06-if-001"></a>
**M06-IF-001**（兼容别名 `M6-002`）：AW 与 W 可在不同周期到达，必须分别正确接收并配对；读写响应遵守背压。寄存器按 word 对齐，RO 写、未定义地址、非法 command、busy 时修改配置返回 SLVERR；不因控制访问错误破坏当前计算。配置字节写按 WSTRB 更新，COMMAND 仅接受全 word 写；W1C 位仅对被 strobe 覆盖的置 1 位生效。

以下偏移从控制 IP 基址算起，不是 PS 系统地址，也不是 AXI DMA 的 PG021 寄存器表。

| 偏移（草案） | 名称 | 访问 | 语义 |
|---|---|---|---|
| 0x00 | IP_ID | RO | 固定 IP 标识，值 TBD-07 |
| 0x04 | ABI_VERSION | RO | 版本编码 TBD-07 |
| 0x08 | BUILD_ID | RO | 唯一 build 记录索引，映射完整 bitstream/表 hash |
| 0x0C | CONFIG_ID | RO | 固定工作表身份，值 TBD-07 |
| 0x10 | COMMAND | WO | bit0 START、bit1 ABORT；同写两位非法，写 0 无操作 |
| 0x14 | STATUS | RO | bit0 BUSY、bit1 DONE、bit2 ERROR、bit3 ABORTED；其余保留 |
| 0x18 | IRQ_STATUS | RW1C | bit0 DONE、bit1 ERROR、bit2 ABORTED 事件 sticky；ERROR 可先于停机终态出现 |
| 0x1C | IRQ_ENABLE | RW | 同三位中断 mask，复位为 0；不影响事件锁存 |
| 0x20 | BLOCK_ID | RW | 选择固定 block，idle 才可写 |
| 0x24 | SHAPE_ID | RW | 选择固定合法 shape，idle 才可写 |
| 0x28 | WORK_ID | RW | 选择固定输出 Tile / K 归约表项，idle 才可写 |
| 0x2C | HOST_TAG | RW | 本次 work tag，idle 才可写 |
| 0x30 | EXPECT_IN_BYTES | RW | 必须与静态表相符，不允许用它自定义工作流 |
| 0x34 | EXPECT_OUT_BYTES | RW | 必须与静态表相符 |
| 0x38 | ACTIVE_TAG | RO | START 时锁存的 tag，保持到下一次 START/reset |
| 0x3C | IN_BYTES_ACCEPTED | RO | 当前 work 真实握手输入有效字节计数 |
| 0x40 | OUT_BYTES_ACCEPTED | RO | 当前 work 真实握手输出有效字节计数 |
| 0x44 | ERROR_CODE | RO | 第一项本地错误，数值 TBD-07，START/reset 清零 |
| 0x48 | ELAPSED_CYCLES_LO | RO | START 接受到本地终态的周期数低 word |
| 0x4C | ELAPSED_CYCLES_HI | RO | 周期数高 word；读 LO 锁存对应 HI 快照 |

<a id="m06-if-002"></a>
**M06-IF-002**（兼容别名 `M6-003`）：复位后配置、计数、tag、sticky 状态和 IRQ_ENABLE 为 0；ID/version 为构建常量。保留位读 0、写必须为 0；busy 时 IRQ_ENABLE 可更新，配置寄存器不可更新。sticky 事件只能在非 busy 时 W1C 清除；STATUS 事件位反映同一锁存值，其中 ERROR 可在仍 busy 时置位。START 还须满足第 7 节的 IDLE/quiescent/无 fault 条件。

本草案使用 32-bit 字节计数；manifest 验证不得超过其可表达范围和 DMA 更小的实际上限。不可因此假设硬件支持接近该范围的 packet。

## 3. 状态机与握手

```text
IDLE → VALIDATE → RUN(M7 接收/分片/M8 运算/输出) → DONE → IDLE
                     └─ error → ERROR → IDLE
非空闲收到 ABORT → ABORTING → ABORTED → IDLE
```

上图仅为阶段概览，精确 FSM 以第 7 节为准：终态保持在 TERMINAL 直至软件清除；故障或取消先等待本地 quiescent，不能直接回到可接受 START 的 IDLE。

<a id="m06-tm-001"></a>
**M06-TM-001**（兼容别名 `M6-004`）：START 被接受时锁存所有配置/tag并置 BUSY；非法静态表/长度在 VALIDATE 阶段报错，不能消费输入。重复 START/busy 配置写返回 SLVERR，不重置在途计数，也不把当前 work 标为另一个任务。

M6→M7 使用公共 `work_req.valid/ready` 及固定表选择；配置保持至握手。M7→M6 的 `work_rsp` 只返回成功的 tag 和输入/输出计数，错误走独立 sticky fault，取消走 cancel/quiescent；M7 管理对 M8 的运算请求与反馈。M6 发出全工作 abort/reset，不另建与 M7 相竞争的 Tile 调度。

<a id="m06-tm-002"></a>
**M06-TM-002**（兼容别名 `M6-005`）：本地 DONE 只有在所有 K 分片完成、M8 结果正确交付、全部输出有效字节完成 AXIS 握手后置位。输出最后一个 beat 仅 valid 而未 ready 时不得完成。DONE 不包含 S2MM 的 DDR 写完成；联合完成由 M5 判定。

## 4. 中断、错误与取消

<a id="m06-err-001"></a>
**M06-ERR-001**（兼容别名 `M6-006`）：`irq = OR(IRQ_STATUS & IRQ_ENABLE)`，为电平式请求。事件置位优先于同周期 W1C；屏蔽 IRQ 不丢失状态。ISR 清本控制器的状态与 DMA ISR 清 DMA 状态是不同操作，不可互相代替。

<a id="m06-err-002"></a>
**M06-ERR-002**（兼容别名 `M6-007`）：保存第一个协议/计算错误及实际 byte count/tag。出现短包、超长包、TLAST 错位、非法 shape/work、M8 错误时停止本地推进并报告 ERROR；不声称仍能给出正确输出。M5 必须继续完成 DMA 终止和隔离。

ABORT 是本地取消请求，不等价于 DMA reset；ABORTING 不能撤回已呈现的 AXI beat。ERROR/ABORTED 的停机条件见第 7 节；M5 不能无限等待本地结束才启动 DMA 终止。必要时先停 DMA、隔离 stream 再对 M6/M7/M8 做域复位。等待期限 TBD-09，超时则离线恢复。host epoch 在驱动中维护，不凭有限 tag 位宽处理所有旧回调。

## 5. 时钟与复位

V1 自研 AXI-Lite slave adapter 与 M6/M7/M8 使用同一时钟域，频率 TBD-06；PS GP 侧需要时在边界转换时钟。因此第 7 节 write_commit、BUSY 与工作请求可以用同一边沿描述。后续拆域版本必须增加请求/应答、配置快照 CDC 并重新定义跨域生效点，不能直接套用本节周期表。域复位同步释放，期间不接受 START、不产生旧 DONE/IRQ。

硬件复位清本地状态，但 DMA outstanding write 可能仍存在；M5 的安全回收流程不能依赖单独的 M6 reset。板级 reset domain 图列入 TBD-04 的集成交付。

## 6. 预算、验收与开放项

控制开销周期、资源和时序结果 TBD-06/09。周期计数只表示本地工作时间，不可当完整 PL 调用时延。寄存器布局作为设计草案可用于驱动/RTL共同评审；编码、地址窗、共享头文件及冻结 hash 为 TBD-07。

[T-CTRL-01/02](../verification/TEST_PLAN.md) 必须覆盖 AW/W 乱序到达、读写 backpressure、WSTRB、SLVERR、重复 START、终态清除/事件同周期、IRQ mask、错 tag、abort、任意阶段 reset；验证 busy 不丢、仅一个终态、输出握手前不报 DONE。[T-INTEG-01](../verification/TEST_PLAN.md) 验证 DMA 与本地完成先后顺序。开放项见 [ADR](../decisions/ARCHITECTURE_DECISIONS.md)。

## 7. v0.2 周期级控制语义

### 7.1 写提交与读快照

<a id="m06-tm-003"></a>
**M06-TM-003**（兼容别名 `M6-101`）：V1 AXI-Lite adapter 最多保存一个 AW 和一个 W，两个槽独立接收。仅当边沿前两槽均有效且无 pending B response 时，在该边沿执行一次 `write_commit` 并清槽；本边沿刚接收的 AW/W 不旁路立即提交。BVALID 在 commit 后呈现并保持至 BREADY；下一笔 AW/W 在本次 B 握手后的边沿才能接收。START 的线性化点是 write_commit，不是 AW、W 或 B 握手。

读方向最多一笔；AR fire 捕获该边沿前的寄存器值，RVALID 在 post 呈现，RDATA/RRESP 保持至 RREADY；下一 AR 最早在当前 R 握手后的边沿接受，不在同拍复用槽。读写同拍同地址读旧值。读 COMMAND、未定义/未对齐地址返回 SLVERR、零数据。读 cycles LO 在 AR fire 捕获完整 64-bit 快照，随后 HI 读该快照；首次 LO 前 HI 为零，不因 RREADY 延迟重新采样。

非法写无副作用。判定顺序：地址对齐/映射和 RO/WO 权限 → COMMAND 全 strobe 及命令合法性 → 合法普通 RW/W1C 的零 WSTRB 成功无操作 → 非零 strobe 的 busy/保留位检查 → 提交。故零 strobe 不修改任何状态，即使 busy 时写合法 RW/W1C 也成功无操作；RO/无效地址仍 SLVERR。保留位检查只覆盖选中字节，busy 使用 pre 状态，当拍完成不能使 busy START 合法。

| 边沿 | 事件 | post 结果 |
|---|---|---|
| e0 | AW fire，W 未到 | 只保存地址，无 START |
| e1 | W fire | 保存数据，仍无 START |
| e2 | 两槽 pre 有效，commit START | 锁存配置/tag，BUSY=1，进入 VALIDATE；BVALID=1 |
| e3 | BREADY=0 | BVALID 保持；计算独立推进，不重复 START |
| e4 | B fire | 回收响应；本次 START 仍只有一次 |

### 7.2 完整状态转移

<a id="m06-tm-004"></a>
**M06-TM-004**（兼容别名 `M6-102`）：按 M00-TM-007 优先级计算；未列事件保持状态。IDLE 前 M7 已空闲。START 锁存的配置不可被后续写覆盖。

| pre 状态 | 输出/允许操作 | 条件 → post 状态与动作 |
|---|---|---|
| IDLE | busy=0；可写配置；work_req.valid=0 | START commit → VALIDATE，锁配置/tag，清本次计数/首错 |
| VALIDATE | busy=1；不接输入包 | 表/长度/ID 错 → STOPPING(ERROR)；合法 → ISSUE；ABORT → STOPPING(ABORTED) |
| ISSUE | busy=1；work_req.valid=1，payload 保持 | work_req fire → RUN；ABORT/错误取消内部请求 → STOPPING |
| RUN | busy=1；等待成功响应时 work_rsp.ready=1 | 匹配 response fire 且计数正确 → 记录成功候选；成功候选与本地 quiescent 同时成立 → TERMINAL(DONE)；fault/错 tag/计数 → STOPPING(ERROR)；ABORT → STOPPING(ABORTED) |
| STOPPING | busy=1；cancel_req=1；不发新 work，清理旧 response | M7 quiescent 且无本地残留 → TERMINAL(锁存原因)；否则保持；新错误可将未发布的 ABORTED 升级 ERROR |
| TERMINAL | busy=0；请求 valid=0；sticky 保持 | W1C 清最后终态位 → IDLE；START 在旧终态非零时 SLVERR；可预写下次配置 |

只有 IDLE、M7 quiescent 且无持续 fault 时接受 START，否则 SLVERR。ABORT 在 IDLE/TERMINAL 为成功无操作，不覆盖已发布结果；在工作状态请求取消，在 STOPPING 幂等。COMMAND 同写 START/ABORT 或选中字节的保留位非零，SLVERR 且无操作。TERMINAL 不重新处理同一持续 fault；W1C 不能清除 M7/M8 的故障源，故障后必须协调 reset 才能重启。

RUN 先消费合法的成功响应，再等待 `m7_quiescent`。响应待消费时 M7 可保持 `quiescent=0`，因此响应握手不能以 quiescent 为条件。成功候选等待期间仍保持 BUSY，并按错误、取消、成功的顺序裁决。DONE 只能在有效成功响应已消费或正在同拍消费，且 `m7_quiescent` 已在该边沿前成立时发布。[公共终态优先级](00_INTERFACE_CONTRACT.md#m00-tm-007)

### 7.3 故障可见性与 IRQ

<a id="m06-err-003"></a>
**M06-ERR-003**（兼容别名 `M6-103`）：ERROR_CODE 在首错边沿立即锁存；STATUS.ERROR / IRQ_STATUS.ERROR 同时置位，即使 busy=1，以便 M5 立即终止 DMA解除停机等待。DONE 仅在成功进入 TERMINAL 置位，ABORTED 仅在取消且 quiescent 后置位。busy ERROR 表示已知故障但未安全停机，不证明 Buffer 可回收。进入错误终态再次 set ERROR。

W1C 仅在 pre busy=0 合法，否则 SLVERR。`sticky_next = (sticky_old & ~clear_mask) | set_mask`，同拍置位优先。irq 为更新后 sticky 与 enable 的 OR 电平。驱动在 busy 错误期可屏蔽 IRQ并调度恢复，不循环执行必失败的 W1C。STATUS 和 IRQ_STATUS 中终态位置不同，但映射为同一组锁存信息。

<a id="m06-tm-005"></a>
**M06-TM-005**（兼容别名 `M6-104`）：同拍裁决实例：

| 同拍事件 | 唯一结果 |
|---|---|
| START commit + 旧 work 完成 | pre busy=1，START SLVERR；旧 work 可正常完成 |
| ABORT commit + 正常 response fire | 取消优先，不置 DONE；已握手 response 消费后作废，进入 STOPPING；未握手的随 cancel 清理 |
| 包/计算错误 + ABORT | ERROR 优先，保留首错，停止后为 ERROR |
| reset + 任意事件 | 清本地状态/valid/IRQ，不产生旧 completion；驱动另完成外部停机 |
| W1C + 新 START | 单写提交端口不能同拍提交两笔；必须先清，再下一笔 START |

### 7.4 计数与完成边沿

<a id="m06-tm-006"></a>
**M06-TM-006**（兼容别名 `M6-105`）：输入/输出计数来自 M7 的真实 AXIS fire 有效字节数，包含发现故障的那一 beat；故障后丢弃的数据仍计入传输诊断但不进入 Tensor。超过计数范围前置 ERROR，不能 wrap。M7 response 的 tag/计数在 valid 期间稳定；M6 核对后锁存。正常完成只接受 active tag。

字节计数在工作 BUSY 或 ERROR/ABORTED 终态仍锁存时生效，W1C 清除最后一个事件的边沿按 pre 状态计入该拍。正常 DONE、清除终态后的空闲及复位期间冻结或清零。错误或取消终态中若诊断计数饱和，只更新计数，不改变已发布的终态和首错。成功候选等待 quiescent 时，任何额外的有效字节都会改变期望总数，按输入/输出计数错误处理。

ELAPSED_CYCLES 在 START commit 后为 0；之后每个 pre busy=1 的边沿加 1，包括进入 TERMINAL 的边沿，因此最终值为 `terminal_edge - start_edge`。STOPPING 等待计入；reset 清零。

<a id="m06-tm-007"></a>
**M06-TM-007**（兼容别名 `M6-106`）：M7 最后输出在 e0 fire 后最早 post[e0] 呈现 work_rsp，M6 最早 e1 接受 response。若 `m7_quiescent` 在 e1 边沿前成立则可在 e1 发布 DONE，否则等到 quiescent 成立的后续边沿。S2MM IRQ 可在软件观察上早于或晚于 DONE，M5 仍合并三方事件。T-CTRL-03 验证这些边沿及冲突。

## 8. v0.3 子模块实现与指标

[M6 子模块实现设计](implementation/06_ACCELERATOR_CONTROL_IMPL.md) 将本模块拆为 6 个可交接单元（M6.S01～M6.S06），给出源码目标、API/端口、状态与存储所有者、具体算法、实施顺序和逐项验收指标。它收敛首版内部实现选择，不改变本文已定义的边沿、数值和异常合同。

实现时同时读取[联合参数与指标入口](implementation/00_IMPLEMENTATION_INDEX.md)，按同一 profile 生成常量、接口和测试配置。P3-003 合成配置已完成 M6.S01～S06 的定向验证。生产寄存器、工作表身份及板级参数按后续证据冻结。[合成验证报告](../../reports/P3-003/20261124-m6-control-synthetic/summary.md)

## 9. 审查补充与配置状态

| 分类 | 状态 / 可变性 | 依据、前置与影响 |
|---|---|---|
| 用户架构与职责 | Fixed；不允许内部实现改变边界 | 公共合同第12节；本地work控制与寄存器；无DDR地址/DMA编程 |
| 逻辑API/协议、本文行为 | Proposed Contract；同版本profile内必须兼容 | 先生成共同header/package与负例，TBD-07冻结；不等同于实测通过 |
| 本模块参数 | 寄存器布局/编码Proposed/TBD-07；clock/address/IRQ TBD-04/06；只idle改work配置，IRQ mask可busy改 | P3-003/P4-004；AXIL BFM、ROM与三方完成；影响M5/M7 |
| 内部结构/周期 | Proposed参考；选择后绑定profile；不得随运行任意改 | 53个S ID保留；替代代码必须通过同一接口/数值/异常测试 |

### 地址权限与 START 接受见证

<a id="m06-if-201"></a>
**M06-IF-201**：实现公共AXI-Lite端口与本寄存器表；本地相对地址高位不忽略，未定义/不对齐地址均SLVERR。合法RW/W1C零WSTRB按第7.1节无副作用成功，COMMAND仍必须全strobe。普通总线访问错误只产生BRESP/RRESP，不转成本work fault；被接受START后静态表校验失败才是工作控制错误。

<a id="m06-tm-201"></a>
**M06-TM-201**：M5 不能假设普通CPU MMIO写返回AXI BRESP。START后按平台ordering做ACTIVE_TAG和STATUS读回；本epoch唯一HOST_TAG匹配且状态为BUSY或对应sticky终态/ERROR，才构成已接受见证。BUSY可能在软件读到前已消失，不能只等BUSY=1。无匹配见证到配置deadline时进入恢复，保存读回状态，禁止继续正常MM2S启动；平台总线fault按驱动错误处理。

验证：T-CTRL-03/T-INTEG-01覆盖非法地址高位alias、RO零strobe、busy普通RW零/非零strobe、START后迅速失败/完成、写未生效与旧tag。预期合法NOP不改寄存器/计数；非法访问不污染在途work；无接受见证不正常启动TX。

### V06-01 独立 matrix profile（v1 开发接口冻结）

M6 独占新 mover 的 CMD/STS；双向退休与结果计数齐全才完成 job。[合同与开放项](implementation/M5_M6_M7_MATRIX_JOB_V1.md)
