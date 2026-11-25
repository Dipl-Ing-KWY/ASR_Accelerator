# P3-003 M6 合成控制配置

> 2026-11-24 · `m6-control-synthetic-v1` · Proposed · `deployable=false`
>
> 本文选定 P3-003 的可执行控制原型：单计算时钟、32-bit 本地 AXI-Lite 地址、固定两项合成 ROM 和独立 M7 测试桩。数值只约束本配置，不冻结生产寄存器 ABI、模型工作表、板级地址或时钟。

导航：[M6 父规格](../06_ACCELERATOR_CONTROL.md) · [M6 子模块实现](06_ACCELERATOR_CONTROL_IMPL.md) · [公共合同](../00_INTERFACE_CONTRACT.md) · [测试计划](../../verification/TEST_PLAN.md) · [机器可读配置](../../../configs/verification/m6_control_synthetic.json)

## 1. 交付范围、权威与单一来源

本配置覆盖 M6.S01～S06，沿用 `pl/rtl/control/axil_frontend.sv`、`register_file.sv`、`work_validator.sv`、`work_sequencer.sv`、`event_irq.sv`、`control_counters.sv` 及连接顶层 `accelerator_control_top.sv` 的归属。M5 独占 DMA 编程；M6 不接收 DDR 地址、不读写 DMA 寄存器。此处没有真实矩阵数学、M7 数据流或 M8 算术的验收结论。

公共合同决定跨模块语义，M6 父规格决定寄存器和本地生命周期，本文明确选择原型参数和边界实现。`configs/verification/m6_control_synthetic.json` 是本次合成数值的唯一机器输入：

- `constants` 是符号名到无符号整数；`registers` 是符号名到 `offset/access/mask/reset`；`works` 是固定行列表。JSON 数值均为十进制整数；本文十六进制仅便于阅读。
- 同一生成入口输出 `m6_control_params_pkg`、`asr_m6_control_generated.h`、ROM 与测试常量。生成产物记录源路径、原始 JSON 文件 SHA-256 和生成器身份。不得从本文手抄生产头文件。
- `mask` 表示该寄存器已定义位，不授予 RO 写权限。生成时核对 ID 的 RO reset 与同名常量一致、寄存器不重叠且对齐、ROM 键唯一、每项长度非零且不超所声明容量。未知 schema、缺字段、非法枚举、越界整数与 `deployable=true` 均拒绝进入本合成生成入口。
- `lookup_work(block,shape,work)` 的输出为 `{match, expect_in_bytes[31:0], expect_out_bytes[31:0]}`，共 65 bits；未匹配返回全零。此组合查表函数只提供生成常量，S03 必须保留本节规定的同步请求/响应时序。

本配置相关要求为 M00-TM-006/007、M00-IF-014/016/204、M06-FR-001、M06-IF-001/002/201、M06-TM-001～007/201、M06-ERR-001～003。验收沿用 T-CTRL-01/02/03 与 T-CONTRACT-01；RTL 测试不能替代 T-INTEG-01 的真实 M5/DMA 联合完成或板测。

## 2. 唯一外部端口

方向均相对 `accelerator_control_top`。所有信号处于 `clk_compute` 域；没有未声明的异步路径。`rst_compute` 高有效，由集成层保证同步释放。复位有效时请求 ready、请求/响应 valid、busy、sticky、计数和 IRQ 为零；首个 reset 无效的采样边沿只建立 `reset_done`，从下一采样边沿才可 fire。

| 端口 | 方向/位宽 | 语义 |
|---|---|---|
| `clk_compute`, `rst_compute` | input，1 | 时钟及高有效域复位 |
| `s_axi_awaddr`, `s_axi_araddr` | input，32 | 完整本地相对 byte offset；不能忽略任何高位 |
| `s_axi_awprot`, `s_axi_arprot` | input，3 | 本配置不据此改变寄存器权限 |
| `s_axi_awvalid`, `s_axi_wvalid`, `s_axi_arvalid` | input，1 | 对应 AXI-Lite 请求 valid |
| `s_axi_awready`, `s_axi_wready`, `s_axi_arready` | output，1 | 对应 AXI-Lite 请求 ready |
| `s_axi_wdata` | input，32 | 写数据 |
| `s_axi_wstrb` | input，4 | 每位选择一个 8-bit byte lane |
| `s_axi_bresp`, `s_axi_rresp` | output，2 | OKAY=`2'b00`，SLVERR=`2'b10` |
| `s_axi_bvalid`, `s_axi_rvalid` | output，1 | 事务响应，stall 保持 |
| `s_axi_bready`, `s_axi_rready` | input，1 | 主机接收响应 |
| `s_axi_rdata` | output，32 | AR fire 时寄存器 pre 值；非法读返回 0 |
| `irq` | output，1 | `|(IRQ_STATUS & IRQ_ENABLE)`，同域电平 |
| `work_req_valid` / `work_req_ready` | output / input，1 | M6→M7 请求，payload 保持至握手或共同同步取消 |
| `work_req_tag` | output，32 | START 时锁存的 HOST_TAG |
| `work_req_block_id`, `work_req_shape_id`, `work_req_work_id` | output，32 | START 时锁存并通过 ROM 校验的身份 |
| `work_req_expect_in_bytes`, `work_req_expect_out_bytes` | output，32 | 同一 ROM 行的固定长度 |
| `work_rsp_valid` / `work_rsp_ready` | input / output，1 | M7→M6 正常成功响应；没有 error 字段 |
| `work_rsp_tag`, `work_rsp_in_bytes`, `work_rsp_out_bytes` | input，32 | 响应 valid 时稳定；tag 和完整实际计数 |
| `m7_fault_valid` | input，1 | M7 已锁存的故障，保持至协调域复位 |
| `m7_fault_tag`, `m7_fault_code` | input，32 | fault 有效时的身份及本配置错误编码；无 slice 字段 |
| `cancel_req` | output，1 | STOPPING 中的持续取消电平；不是单拍脉冲 |
| `m7_quiescent` | input，1 | 无内部在途、无 pending 外部输出、无旧响应；丢弃输入本身不阻止置位 |
| `m7_in_fire`, `m7_out_fire` | input，1 | 真实 M7 输入/输出 AXIS 边界的 `TVALID && TREADY` 监测 |
| `m7_in_keep`, `m7_out_keep` | input，8 | 对应 fire 的 8-byte beat 有效 lane；没有 fire 时不计数 |

M6 不携带 AXIS TDATA/TLAST，也不承担 M7 的包检查。TKEEP 监测仅做 popcount，孔洞/零 keep/错 TLAST 由 M7 通过 fault 报告。8-byte 监测宽度只属于合成测试接口，不声明生产 DMA 绑定。输入 fire 必须反映已经发生的外部握手，ABORT 不能撤销它。工作通道的 valid/payload 稳定和同步取消遵守 M00-TM-006/007。

## 3. 固定身份与合成 ROM

| 常量 | 值 | 说明 |
|---|---|---|
| `IP_ID` | `0x4D365359` | 本合成 M6 标识 |
| `ABI_VERSION` | `0x80000001` | 合成 ABI 版本，不是生产 ABI |
| `BUILD_ID` | `0xF6000001` | 本控制原型的索引，不宣称存在对应 bitstream |
| `CONFIG_ID` | `0xF6000301` | 本合成表身份 |
| `COUNT_MAX` | `0xFFFFFFFF` | 32-bit 字节计数饱和上限 |
| `STREAM_KEEP_WIDTH` | 8 | 监测 beat 的 byte lanes |
| `L_VALIDATE` | 2 | validate 请求采样到响应被 S04 采样的边沿差 |
| `MAX_IN_PACKET_BYTES` / `MAX_OUT_PACKET_BYTES` | 21 / 13 | 两项合成 ROM 的容量上限 |

| 固定行 | BLOCK_ID | SHAPE_ID | WORK_ID | 输入 bytes | 输出 bytes |
|---|---|---|---|---:|---:|
| `SYNTH_FULL` | `0xF6000001` | `0xF6000011` | `0xF6000101` | 16 | 8 |
| `SYNTH_TAIL` | `0xF6000001` | `0xF6000011` | `0xF6000102` | 21 | 13 |

未列 block/shape/work 组合均不匹配。不存在零长合法 work，不按 work_id 的低位 alias 查表。HOST_TAG 只标识本次请求，不参与 ROM 索引；全 32-bit 值（含 0）在 RTL 中均可用，M5 另保证当前 epoch 内不复用。

这些 ID 故意与真实投影配置分离。不得用两项 stub 行替代 P1-006 模型 schedule，也不得将相同数值添加为生产合法 block。生产模型/schedule/bitstream hash、物理基址、计算频率、IRQ 号、DMA 能力、期限、资源预算及板级证据均在 JSON 中为 `null`；生产 `abi_frozen=false`。

## 4. 完整寄存器映射

所有 offset 是 32-bit 本地 byte address。表外地址或低两位非零均 SLVERR；例如 `0x00010020` 不映射 BLOCK_ID。所有表项按一个 32-bit word 访问。

| Offset | 名称 | 访问 | Defined mask | Reset / 读值 |
|---|---|---|---|---|
| `0x00` | IP_ID | RO | `0xFFFFFFFF` | `0x4D365359` |
| `0x04` | ABI_VERSION | RO | `0xFFFFFFFF` | `0x80000001` |
| `0x08` | BUILD_ID | RO | `0xFFFFFFFF` | `0xF6000001` |
| `0x0C` | CONFIG_ID | RO | `0xFFFFFFFF` | `0xF6000301` |
| `0x10` | COMMAND | WO | `0x00000003` | 无存储；读 SLVERR/0 |
| `0x14` | STATUS | RO | `0x0000000F` | 0；BUSY/DONE/ERROR/ABORTED 位为 0/1/2/3 |
| `0x18` | IRQ_STATUS | RW1C | `0x00000007` | 0；DONE/ERROR/ABORTED 位为 0/1/2 |
| `0x1C` | IRQ_ENABLE | RW | `0x00000007` | 0；同 IRQ_STATUS 位序 |
| `0x20` | BLOCK_ID | RW_IDLE | `0xFFFFFFFF` | 0 |
| `0x24` | SHAPE_ID | RW_IDLE | `0xFFFFFFFF` | 0 |
| `0x28` | WORK_ID | RW_IDLE | `0xFFFFFFFF` | 0 |
| `0x2C` | HOST_TAG | RW_IDLE | `0xFFFFFFFF` | 0 |
| `0x30` | EXPECT_IN_BYTES | RW_IDLE | `0xFFFFFFFF` | 0 |
| `0x34` | EXPECT_OUT_BYTES | RW_IDLE | `0xFFFFFFFF` | 0 |
| `0x38` | ACTIVE_TAG | RO | `0xFFFFFFFF` | 0；接受 START 后保持至下一 START/reset |
| `0x3C` | IN_BYTES_ACCEPTED | RO | `0xFFFFFFFF` | 0；输入监测计数 |
| `0x40` | OUT_BYTES_ACCEPTED | RO | `0xFFFFFFFF` | 0；输出监测计数 |
| `0x44` | ERROR_CODE | RO | `0xFFFFFFFF` | 0；首错，下一接受 START/reset 清零 |
| `0x48` | ELAPSED_CYCLES_LO | RO | `0xFFFFFFFF` | 0；AR fire 返回 pre cycles 低 word 并锁完整快照 |
| `0x4C` | ELAPSED_CYCLES_HI | RO | `0xFFFFFFFF` | 0；返回最近 LO 捕获的高 word |

`RW_IDLE` 的准确含义是非 busy 可写，包括 TERMINAL 预写下一配置；修改 shadow 不改变 active snapshot。IRQ_ENABLE 在 busy 可写。STATUS 的三项事件位与 IRQ_STATUS 是同一组锁存信息的不同位映射。保留位读 0。

写访问依次判断，前一层失败则整个事务 SLVERR 且无副作用：

1. 检查完整地址对齐、映射和写权限。RO 写即使 WSTRB=0 仍失败。
2. COMMAND 必须 WSTRB=`4'b1111`；除 bit0 START / bit1 ABORT 外所有位为 0，START+ABORT 同写非法。完整写 0 在任意非复位状态成功 NOP。
3. 合法普通 RW/RW1C 的 WSTRB=0 成功 NOP，跳过 busy 和保留位检查。因此 busy 配置零 strobe、busy W1C 零 strobe 都不报错。
4. 非零 strobe 按 pre busy 检查：RW_IDLE 和 IRQ_STATUS 在 busy 拒绝；IRQ_ENABLE 允许。只检查被 strobe 选中字节内的保留位是否非零。选中字节有非法位则整个写不生效。
5. 普通 RW 只合并被选中字节；RW1C 只清除选中字节内写 1 的事件位。W1C 不清 ERROR_CODE、ACTIVE_TAG、计数或 M7 的 fault 源。

普通 AXI-Lite 访问错误仅反映为 BRESP/RRESP，不产生 work fault，也不打断旧 work。合法 START 接受后发生 ROM/长度错误才产生 work ERROR。COMMAND START 的执行还要求 pre 状态 IDLE、reset_done、M7 quiescent 且无 M7 fault；START 在 busy 或保留旧终态时 SLVERR。ABORT 在 IDLE/TERMINAL 成功 NOP，在 STOPPING 幂等。

## 5. 周期规则与验证响应

所有判定使用边沿前状态。AW/W 各一个槽、B 一个槽，两槽 pre 均有效且无 pending B 才执行一次 write_commit；同边沿刚收到 AW/W 不旁路提交。B stall 保持，B fire 边沿不收下一 AW/W。无 stall 时 e0 收 AW/W、e1 commit、e2 收 B、e3 最早收下一写。

读方向一笔在途。AR fire 捕获寄存器 pre 值与 RRESP；R stall 不重采样、不重触发 LO side effect。当前 R fire 边沿不能再收 AR；无 stall 时最小读间隔 2 周期。读写同地址同边沿读旧值。未曾读 LO 的 HI 为 0；开始新 work 不销毁已经捕获的 LO/HI 配对快照，复位清快照。

S03 采用固定同步验证时序：

| 边沿 | 行为 |
|---|---|
| e0 | START write_commit；锁 active snapshot，BUSY=1，cycles=0，进入 VALIDATE |
| e1 | 第一次 VALIDATE 边沿；S03 采样唯一 validate_req，S04 标记 sent |
| e2 | 读取/锁存 ROM 结果；本边沿不能提前向 S04 完成 |
| e3 | S04 采样一次 validate_rsp；合法进入 ISSUE，非法立即置 ERROR 并进入 STOPPING |
| e4 | 若 M7 ready 且无更高优先级事件，最早 work_req fire，进入 RUN |

`L_VALIDATE=2` 指 e3−e1。S03 不接受重复请求；response 是单拍 pulse，无背压。取消使 pending/generation 无效，迟响应不能令 STOPPING/TERMINAL/新 work 进入 ISSUE。本地 validator 清理完成才可发布停止终态。

校验顺序为整个 `(block,shape,work)` 键，再输入长度，再输出长度。固定行长度本身由生成器证明处于容量内；运行配置不能更改 ROM。未知 ID 报 ERR_SELECTION，即使长度也错；合法 ID 的输入/输出同时错时报 ERR_EXPECT_IN。

## 6. 生命周期、成功响应与终态优先级

FSM 保持 IDLE/VALIDATE/ISSUE/RUN/STOPPING/TERMINAL 六态。RUN 内可保存一个 `success_pending`，它表示正常响应已消费，仍等待本地 quiescent，不是新的 work 或队列。

- START 接受后 active 配置保持，S03 合法响应后才发 work_req。请求被接收前不允许 M7 消费输入；该条件由 M7/stub 的输入 ready 保证。
- RUN 且尚未消费成功响应时，work_rsp.ready 不得依赖 m7_quiescent。检查 tag、响应输入/输出计数、固定期望值和实际监测计数；三种计数必须一致。监测比较包括本边沿已经 fire 的字节。
- 正常响应被接收但 pre m7_quiescent=0 时保留 BUSY，设置 success_pending，停止接收第二份正常响应；随后观察 quiescent 才进入 DONE。若响应和 quiescent 同边沿均合法，可同边沿 DONE；常规 M7 在响应握手后才空闲，故需下一边沿。
- 最后输出 e0 fire，work_rsp 最早 post e0 有效；e1 接收响应后 M7 最早 post e1 quiescent；M6 e2 发布 DONE。不得把 M7 的 post quiescent 当成 e1 的 pre 值，也不能等 quiescent 才接收 work_rsp。
- 任意尚未发布终态的 active 状态，顺序均为 `reset > 已观测控制/协议/计算错误 > ABORT > 正常成功 > 正常推进`。ABORT 与正确 rsp 同拍时，已握手响应消费后作废，禁止 DONE；错误 rsp 与 ABORT 同拍仍是 ERROR。
- STOPPING 持续 cancel_req，不产生新 work。共同 cancel 下内部通道不产生逻辑 fire，可撤销未完成 valid；父层刚接收到 ABORT 而子层尚未看到 cancel 的边沿，旧响应可已握手并作废。STOPPING 中迟到响应属于清理数据，不重新作为 ERR_UNEXPECTED_RSP。
- ERROR_CODE、STATUS.ERROR、IRQ_STATUS.ERROR 在首错边沿立即可见，BUSY 可仍为 1。ERROR/ABORTED 终态等 M7 quiescent 且本地无残留后发布。取消等待期间出现首错升级为 ERROR；首错已有时绝不被覆盖。
- TERMINAL 不重新处理持续 M7 fault，也不被迟到完成修改。清最后一个终态 sticky 才回 IDLE；START 仍须满足 M7 无 fault/quiescent 条件。M7 FAULT/CANCEL 后的恢复由 M5 协调域 reset，W1C 不能代替。

IRQ 使用 `(old & ~clear) | set`，同边沿 set 优先；mask 不影响 sticky。软件 W1C 若 pre busy=1，即使本边沿进入 TERMINAL 也拒绝，所以不能把这种访问当作“成功清除与新事件竞争”。底层 S05 的 set/clear 竞争另用叶子测试验证。

正常 DONE 仅证明本地 stream 边界和内部工作完成。M5 仍须合并 MM2S、S2MM、M6、有效接收长度和 epoch/tag，才能宣布输出可消费。START 的软件见证是唯一 ACTIVE_TAG 匹配且观察到 BUSY 或对应 sticky 事件；不能只等待短暂 BUSY，也不能假设 CPU MMIO write 返回 AXI BRESP。

## 7. 错误编码与同时事件

这些错误码仅属于本合成 ABI，不替代 M5 的共享 errno/完成原因编码。

| 常量 / 十六进制值 | 触发条件 |
|---|---|
| `ERR_NONE` / `0x00000000` | 本次无错误；取消终态本身不伪造错误码 |
| `ERR_SELECTION` / `0x00000001` | 固定 ROM 键不匹配 |
| `ERR_EXPECT_IN` / `0x00000002` | 输入期望长度与合法 ROM 行不符 |
| `ERR_EXPECT_OUT` / `0x00000003` | 输出期望长度与合法 ROM 行不符 |
| `ERR_RSP_TAG` / `0x00000004` | 正常响应 tag 或有效 M7 fault tag 与 active tag 不符 |
| `ERR_RSP_IN` / `0x00000005` | 正常响应输入计数、实际输入监测计数、期望输入计数不一致 |
| `ERR_RSP_OUT` / `0x00000006` | 正常响应输出计数、实际输出监测计数、期望输出计数不一致 |
| `ERR_IN_OVERFLOW` / `0x00000007` | 尚未发布终态时输入计数将超过 COUNT_MAX |
| `ERR_OUT_OVERFLOW` / `0x00000008` | 尚未发布终态时输出计数将超过 COUNT_MAX |
| `ERR_CYCLE_OVERFLOW` / `0x00000009` | busy 周期数将超过 64-bit 范围 |
| `ERR_M7_UNKNOWN` / `0x0000000A` | 有效 M7 fault 的 code 不在下列三个允许编码内 |
| `ERR_UNEXPECTED_RSP` / `0x0000000B` | active VALIDATE/ISSUE 尚未交付请求即收到正常 rsp，或 success_pending 时再次收到 rsp |
| `ERR_M7_INPUT` / `0x00000100` | M7 输入包错误 |
| `ERR_M7_COMPUTE` / `0x00000200` | M7 转发的计算错误 |
| `ERR_M7_OUTPUT` / `0x00000300` | M7 输出计数/协议错误 |

有效 fault 的身份先校验。只有 `ERR_M7_INPUT/COMPUTE/OUTPUT` 是合法 m7_fault_code，其他值（包括 0）为 ERR_M7_UNKNOWN。IDLE/TERMINAL 的未归属/持续 fault 不产生新的 work 结果；IDLE 的 fault 阻止新 START。

同边沿有多个尚未锁存的错误时，按以下顺序选唯一首错；已经有首错则保持：

1. 控制/配置：ERR_SELECTION、ERR_EXPECT_IN、ERR_EXPECT_OUT、ERR_UNEXPECTED_RSP、ERR_RSP_TAG、ERR_M7_UNKNOWN、ERR_CYCLE_OVERFLOW。
2. 输入：ERR_IN_OVERFLOW、ERR_RSP_IN、ERR_M7_INPUT。
3. 计算：ERR_M7_COMPUTE。
4. 输出：ERR_OUT_OVERFLOW、ERR_RSP_OUT、ERR_M7_OUTPUT。

组内也按列出顺序；只有当前状态真正适用的条件参与，不拿无效响应 payload 产生错误。正常推进时计数尚未达到 expected 不构成错误。已发布终态不因后续诊断事件重开；外部 DMA 恢复仍由 M5 负责。

## 8. 计数、边界与保留诊断

输入和输出计数各为 32-bit 无符号值：`delta = fire ? popcount(keep[7:0]) : 0`。用至少 33-bit 中间和检测溢出，输出饱和到 `0xFFFFFFFF`，绝不自然回绕。一次 fire 恰计一次，ABORT/fault 边沿 fire 仍计数。

计数窗口由 pre 状态定义：接受 START 将计数置 0；之后 busy 时计数，包括进入终态的边沿。ERROR/ABORTED 终态仍保留该 work 的诊断窗口，继续计入 drop-only 外部边界 fire，直至 reset 或 W1C 清最后 sticky。清最后 sticky 的边沿仍属于原窗口；随后 IDLE 的 stray fire 忽略。DONE 终态及无 active work 时计数冻结。ERROR/ABORTED 已发布之后的溢出只饱和诊断数，不新置错误、不更改首错或终态。

ELAPSED_CYCLES 是 64-bit 饱和计数。START post 为 0，每个 pre busy 边沿加 1，包括 VALIDATE、RUN 中等待 quiescent、STOPPING 和进入终态的边沿；终态后冻结。正常最终值为 `terminal_edge - start_edge`。LO 的 AR fire 锁完整 pre 快照；当拍增长/START/reset 的 post 值不能撕裂读数。域复位清快照。

主路径 COUNT_MAX 固定为 32-bit 上限。独立 S06 测试允许从接近上限的已知内部计数状态启动或使用明确的测试实例参数，记录该方法，用有限周期验证饱和和故障；不能把缩小计数范围当成实际 top 的量程。周期高 word 的边界同样用有限定向叶子测试验证。

## 9. 合成向量与必须保留的覆盖

JSON 的向量只定义协议字节数，没有虚构输入/输出 Tensor 数学关系。每个 keep 列表元素对应一次真实 fire；非末项 keep 为 `0xFF`，末项可 `0x1F`。测试桩可以在任何相邻 fire 间插入有限 stall，但必须保持已呈现的外部 beat。

| 向量 | work / HOST_TAG | 输入 keep 序列 | 输出 keep 序列 | 正常成功条件 |
|---|---|---|---|---|
| `synthetic_full` | SYNTH_FULL / 1 | FF, FF | FF | in=16、out=8、tag=1；rsp 后 quiescent |
| `synthetic_tail` | SYNTH_TAIL / 2 | FF, FF, 1F | FF, 1F | in=21、out=13、tag=2；rsp 后 quiescent |

验证方从本合同和 JSON 自行产生激励与预期；不能从 RTL 函数反向生成 oracle。至少覆盖：

| Test / S ID | 必需场景 |
|---|---|
| T-CTRL-01 / S01、S02 | AW-first/W-first/同拍，B/R stall，写最小 3 周期与读最小 2 周期，AR pre 快照，未对齐/高地址/表外地址、WO read/RO write、全量和字节 strobe |
| T-CTRL-01/03 / S02、S03 | 全寄存器 reset，选中/未选中保留位，busy RW 零/非零 strobe，busy W1C 零/非零 strobe，COMMAND partial/0/START+ABORT；两项 ROM、三类校验错误、确切 L_VALIDATE、取消的迟响应 |
| T-CTRL-02/03 / S04、S05 | ISSUE stall、正常 rsp 与 quiescent 分离、错 tag/错输入/错输出/重复 rsp、fault 在各 active 阶段、BUSY+ERROR、首错保持、四级同时错误、ABORT+response、ABORT+fault、STOPPING 升级、所有状态 reset |
| T-CTRL-02 / S05 | IRQ mask 不丢事件，set 优先 clear，busy W1C 不清，TERMINAL 预写/禁止 START，fault 持续时清 sticky 后仍不能 START，协调 reset 后首 work |
| T-CTRL-01/03 / S06 | fire/keep 精确计数、stall 不计、取消同拍计数、STOPPING 和 ERROR/ABORTED 终态的 discard 诊断窗口、最终 W1C 边沿、DONE 冻结、输入/输出/周期饱和、LO/HI 跨低 word 回绕快照 |
| T-CTRL-03 / S02、S04 | 快速 ROM 失败/快速正常完成后的 ACTIVE_TAG+STATUS 接受见证，旧 tag/未生效 START 不被见证认可 |

测试时钟可使用 JSON 的 10 ns 周期，只为仿真调度；它不是板级 100 MHz 约束或达成证据。未运行的综合、CDC/时序、DMA、真实 M7/M8 和板级子项保留 NOT_RUN/BLOCKED 及原因。每次 run 记录 profile SHA-256、生成产物 hash、环境、命令、退出码、scenario/test/requirement/S ID 与证据路径，不覆盖旧 run。

## 10. 已澄清的文档边界与待冻结项

以下处理落实公共合同，没有改变固定模型、单 work 或 M5 DMA 所有权：

| 原表述边界 | 本配置裁定及同步位置 |
|---|---|
| M6 RUN 概览写 rsp fire 直接 DONE；公共合同要求终态前 quiescent；M7 RESP 中仍有 pending response | 先消费正常 rsp，再以 success_pending 等 quiescent；不能使 rsp.ready 依赖 quiescent。M6 §7.2/7.4、M6 S04 和 M7 §8.6 的时序例同步说明 |
| M6 字节计数要求包含 fault 后丢弃，而 M7 quiescent 允许继续 drop-only 输入 | busy 与保留 ERROR/ABORTED 的窗口内继续计数；最终 W1C 后冻结；周期仍在终态冻结。M6 §7.4/S06 同步说明 |
| set 优先 W1C 与忙时禁止非零 strobe W1C 看似竞争 | 两条均有效：公共写入口先按 pre busy 拒绝，S05 内部以 set 胜 clear；不能凭同拍完成绕过 busy 权限 |
| 固定表身份要求与软件仅能写 block/shape/work/length 的寄存器表 | ROM/config ID 为构建常量；软件先读身份匹配，再 START。RTL 校验选择和长度；没有虚构可写 CONFIG_ID |

本配置是协议验证输入，不是架构生产签核。TBD-04/05/06/07/09 中板级地址/时钟/IRQ、真实容量、实现时序/资源、生产 ABI/工作表身份、期限及相应证据继续由原任务关闭。当前文档交付不使 P3-003、P4-004、G2/G3 或任何未运行的测试自动完成。
