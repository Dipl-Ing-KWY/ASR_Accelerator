# M6 子模块实现设计

> v0.2 · 2026-11-15 · 6 个子模块 · 单计算时钟域，寄存器数值编码仍按 TBD-07 冻结

导航：[实现入口](00_IMPLEMENTATION_INDEX.md) · [M6 行为规格/寄存器表](../06_ACCELERATOR_CONTROL.md) · [M7 实现](07_DATAFLOW_BUFFER_IMPL.md) · [测试计划](../../verification/TEST_PLAN.md)

> **适用状态：Proposed 实现参考。** 公共合同/父规格定义可观察行为；本文的内部结构和空载周期只约束选择该 reference profile 的实现，不是已测性能或生产冻结。不同内部代码须通过相同接口、数值、ownership 和异常测试。参数证据及状态以父规格配置表和公共合同为准。

## 1. 层次与内部接口

```text
AXI-Lite → axil_frontend → register_file → work_validator → work_sequencer → M7
                             ↑                  ↑              ↑
                         counters         immutable ROM    event_irq
```

`pl/rtl/control/accelerator_control_top.sv` 仅连接以下叶子。全部工作在 `clk_compute/rst_compute`，32-bit AXI-Lite 数据。边界 clock converter 属于 BD 集成，不在 AW/W 中临时加入未知 CDC。

| ID | 源码目标 / 状态所有者 | 内部接口 | 任务 / 测试 |
|---|---|---|---|
| M6.S01 | `axil_frontend.sv`：AW/W/B、AR/R 缓冲 | `wr_commit(addr,data,strb)` / `wr_resp`；`rd_capture(addr)` / `rd_value,resp` | P3-003；T-CTRL-01/03 |
| M6.S02 | `register_file.sv`：shadow cfg、可读视图与命令解码 | cfg_snapshot、start/abort event、irq_clear/mask | P3-003；T-CTRL-01/03 |
| M6.S03 | `work_validator.sv`：固定 ROM 校验 | validate_req(snapshot) → valid/descriptor/error | P3-003，P4-004；T-CTRL-01/03 |
| M6.S04 | `work_sequencer.sv`：本地 FSM 与 active tag | work_req/rsp、cancel、busy、terminal events | P3-003，P4-004；T-CTRL-02/03 |
| M6.S05 | `event_irq.sv`：sticky 状态、首错和 IRQ | fault/terminal、W1C、mask → status/error/irq | P3-003；T-CTRL-02/03 |
| M6.S06 | `control_counters.sv`：字节/周期快照 | start、busy、AXIS fire/keep、read_lo → counts | P3-003，P4-004；T-CTRL-01/03 |

上述路径均相对 `pl/rtl/control/`。内部无独立异步寄存器总线：S01 的 commit/capture 为单拍同步事件，S02 组合给出 pre-state 判定和读数据，S01 在该边沿锁响应；不得在 S02 再加一拍而不延迟 S01 的响应。

## 2. 子模块实现与精确时序

<a id="m6-s01"></a>
### M6.S01 — AXI-Lite Frontend

分别保存 `aw_full,awaddr` 和 `w_full,wdata,wstrb`，各只容纳一个事务；B pending 时不接新写。两槽在 pre 有效且无 B 时才 wr_commit，commit 清槽、锁 BRESP、post 置 BVALID。刚在同一边沿捕获的 AW/W 不旁路触发 commit。B stall 时响应稳定，B fire 当拍不接下一 AW/W。

AR 无 pending R 才可接受；AR fire 边沿捕获寄存器 pre 值和 RRESP，post 置 RVALID；R stall 稳定，不重复执行 read side effect。无 read clear；LO 的计数快照只有 AR fire 时发生。未对齐/非法地址返回 SLVERR，read data=0。

<a id="m6-s02"></a>
### M6.S02 — RegisterFile

实现父规格偏移和访问权限，不在本文件重新编号。普通 RW 按 WSTRB 字节合并，再检测被选中字节内的保留位；COMMAND 必须 full strobe，START+ABORT 非法。写非法则整个写不生效。

START commit 使用 shadow cfg 的 pre 值形成 active snapshot；同时其他地址不能再发生第二写。运行期写受保护配置拒绝；TERMINAL 可预写下一配置但旧 sticky 未清不能 START。STATUS 是 S04/S05 的单一组合视图，不在两个模块各存一份不同的 busy/error。

<a id="m6-s03"></a>
### M6.S03 — WorkValidator

work ROM 与 M3 表同源，索引是 block/shape/work；输出有效 extent、片数、segment/arith config 引用和预期 byte counts。请求只来自 VALIDATE 状态的稳定 snapshot；ROM 同步读取、锁结果后向 S04 回应，延迟 `L_VALIDATE` 由生成配置声明并测试，不依赖组合大 ROM。

核对所有 ID、长度、配置容量和表身份；任何失败先报 fault，再走 STOPPING，不把不合法输入送 M7。ROM 不含 DDR 地址；HOST_TAG 是运行身份，不能影响 ROM 选择的数学内容。

辅助接口采用单拍 pulse：S04 在首次处于 VALIDATE 的边沿发送一次 validate_req 并置 sent，不因保持 VALIDATE 重发；S03 只接受空闲时请求，锁 snapshot，在固定 L_VALIDATE 边沿差后输出一次 validate_rsp。S04 在该边沿采样，无 response 背压；取消后到达的旧 response 被丢弃。S03 保存 pending/generation，软取消使旧返回无效，本地清理完毕才允许下一 START，不能把旧 ROM 返回用于新请求。

<a id="m6-s04"></a>
### M6.S04 — WorkSequencer

精确采用 IDLE/VALIDATE/ISSUE/RUN/STOPPING/TERMINAL。START 锁 active tag、清计数、BUSY=1；合法 validate response 后发 work_req 并保持到 fire。RUN 只接匹配 work_rsp，同时持续监控 fault；响应计数不符也是错误。

成功响应握手与停机检查分别进行。RUN 临时锁存成功候选，等待本地 quiescent。在 quiescent 之前发生错误或 ABORT 时，清除该候选并按相应停止路径收敛。RUN 的响应接收条件独立于 quiescent。[父规格终态条件](../06_ACCELERATOR_CONTROL.md#m06-tm-004)

reset > error > abort > successful response。若 abort 与 rsp fire 同拍，接收并丢弃旧响应，禁止 DONE。STOPPING 拉 cancel_req，继续消费可安全丢弃的旧内部响应；M7 quiescent 后才终态。TERMINAL 不反复采集尚未 reset 的 sticky fault 生成新事件。最后终态 W1C 清除后回 IDLE，但 M7 fault/quiescent 条件仍可阻止 START。

<a id="m6-s05"></a>
### M6.S05 — EventIrq

首错锁存有效位/原因/tag；同拍错误来源优先级按 IF-X 定义，后续错误只增加诊断计数而不覆盖首错。ERROR_STATUS/IRQ.ERROR 在 fault 观察边沿后立即可见，允许 BUSY=1；不等待工作流排空。

sticky 更新按 `(old & ~clear) | set`，BUSY pre=1 的 W1C 拒绝。IRQ 为 `|(irq_status & irq_enable)` 的电平请求；mask 不清事件。IRQ enable reset=0。驱动可在忙错误时屏蔽避免中断风暴，但错误状态保留直到合法清理。

<a id="m6-s06"></a>
### M6.S06 — Counters

AXIS input/output 监控由真实 M7 边界 fire+TKEEP 提供，每个有效 byte 计一次，含导致 fault 的已接收 beat。START post 计数为0；每 pre busy 周期 cycles+1，包括终态转换与 STOPPING 周期。计数饱和不 wrap，支持长度超过字段容量的 profile 必须被拒绝或先升级 ABI。

LO read_capture 锁存整个64位周期数并返回低位；HI 返回该快照高位，首次未锁存为0。与 START/计数变化同拍读取 pre 值。计数表明本地活动，不代表 DDR 已完成。

## 3. 指标与周期案例

| 子模块 | F：判据 | D：明确延迟/容量；M：待测项 |
|---|---|---|
| M6.S01 | 每写一 commit、每读一 capture；stall payload 不变 | AW/W/R/B 各一个槽；e0 同收 AW/W，e1 commit，最早 e2 B fire；无 stall 新 AW/W 最早 e3，最小连续写间隔3周期 |
| M6.S02 | 非法写无副作用；读写同拍读旧值 | RW 字段按32位寄存器草案；storage 综合后统计 |
| M6.S03 | 不合法 profile 不产生 work_req | ROM 大小由工作表推导；L_VALIDATE 编译时声明，实装值 TBD-06 |
| M6.S04 | 同时在途 work≤1；取消/错误不发布 DONE | 若最后 AXIS 输出 e0 fire，work_rsp 最早 post e0；M6 接收后在 quiescent 成立的边沿发布 DONE |
| M6.S05 | 首错不覆盖；set 胜 clear；错误立即可见 | 观察 fault 的该边沿 post 置 ERROR；跨外部 IRQ 同步延迟另计 |
| M6.S06 | counters 与事件轨迹精确相等；无自然回绕 | cycles64；字节宽度按寄存器/最大包一致校验；clock 和时序 TBD-06 |

AR e0 fire 后 RVALID post e0，最早 e1 R fire，新 AR 最早 e2，连续读最小间隔2周期。该空载控制时序是初版设计约束，不是实测吞吐；背压可无限延长，不能据此定义毫秒超时。

## 4. 实施顺序

S01 独立 AXI-Lite BFM → S02/S06 寄存器 scoreboard → S03 synthetic ROM → S04/S05 假 M7 响应与故障 → loopback → 真实 work ROM。S04 不实现 DMA 控制寄存器，不增加输入/输出 DDR 地址字段。

## 规范需求与验收入口

本模块实现受以下父规格规范性需求约束；内部参考结构不能替代它们：

[M06-ERR-001](../06_ACCELERATOR_CONTROL.md#m06-err-001)、[M06-ERR-002](../06_ACCELERATOR_CONTROL.md#m06-err-002)、[M06-ERR-003](../06_ACCELERATOR_CONTROL.md#m06-err-003)、[M06-FR-001](../06_ACCELERATOR_CONTROL.md#m06-fr-001)、[M06-IF-001](../06_ACCELERATOR_CONTROL.md#m06-if-001)、[M06-IF-002](../06_ACCELERATOR_CONTROL.md#m06-if-002)、[M06-IF-201](../06_ACCELERATOR_CONTROL.md#m06-if-201)、[M06-TM-001](../06_ACCELERATOR_CONTROL.md#m06-tm-001)、[M06-TM-002](../06_ACCELERATOR_CONTROL.md#m06-tm-002)、[M06-TM-003](../06_ACCELERATOR_CONTROL.md#m06-tm-003)、[M06-TM-004](../06_ACCELERATOR_CONTROL.md#m06-tm-004)、[M06-TM-005](../06_ACCELERATOR_CONTROL.md#m06-tm-005)、[M06-TM-006](../06_ACCELERATOR_CONTROL.md#m06-tm-006)、[M06-TM-007](../06_ACCELERATOR_CONTROL.md#m06-tm-007)、[M06-TM-201](../06_ACCELERATOR_CONTROL.md#m06-tm-201)。

每个 S ID 到 Requirement/Test 的逐项关系见[需求追踪](../../verification/REQUIREMENTS_TRACEABILITY.md)。P3-003 的六个子模块已在合成配置下交付，RTL 和独立 BFM 按同一 profile 生成常量。上下游类型和所有权以[公共合同](../00_INTERFACE_CONTRACT.md)为准。[合成配置](M6_P3_003_CONTROL_PROFILE.md) · [P3-003 验证](../../../reports/P3-003/20261124-m6-control-synthetic/summary.md)

### 控制访问补充

零WSTRB与权限/busy判定严格使用父规格顺序；普通SLVERR不锁工作fault。M5通过唯一active tag和busy/终态见证START接受，不能要求软件读取AXI BRESP，也不能只等短暂BUSY。验证ROM辅助pulse的延迟是选定reference profile约定，取消后的迟返回必须丢弃。
