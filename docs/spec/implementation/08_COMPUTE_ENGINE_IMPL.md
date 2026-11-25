# M8 子模块实现设计

> v0.2 · 2026-11-15 · 6 个子模块 · 首版输出折叠引擎，真实算术配置与并行度 TBD

导航：[实现入口](00_IMPLEMENTATION_INDEX.md) · [M8 数学/行为规格](../08_COMPUTE_ENGINE.md) · [M3 数值来源](03_MODEL_PREPARATION_IMPL.md) · [M7 实现](07_DATAFLOW_BUFFER_IMPL.md) · [测试计划](../../verification/TEST_PLAN.md)

> **适用状态：Proposed 实现参考。** 公共合同/父规格定义可观察行为；本文的内部结构和空载周期只约束选择该 reference profile 的实现，不是已测性能或生产冻结。不同内部代码须通过相同接口、数值、ownership 和异常测试。参数证据及状态以父规格配置表和公共合同为准。

现有输出驻留阵列采用错拍传播和固定提交偏移。原型的参数、时序与复跑范围见[脉动阵列原型](M8_SYSTOLIC_PROTOTYPE.md)。下文的 `P_LANES` 分组、bank 和单向量在途规则属于本文的折叠参考方案。

## 1. 确定的微架构

一次 mac fire 锁存 `A[MT],B[NT],q`；内部 `P_LANES` 通道逐组更新输出。物理输出位置 `t=m*NT+n`，`bank=t%P_LANES`、`address=floor(t/P_LANES)`；每组 g 同时处理 `t=g*P_LANES+lane`。有效条件为 `t<MT*NT && m<mv && n<nv`。全组完成才提交这个 q，再接下一 q。

这是输出固定位置累加、K 串行的可综合基线；不要求矩阵阵列尺寸等于 Tile 尺寸。`P_LANES=1` 是合法合成测试配置，不代表最终并行度。实际硬件 P、W_ACC、时钟、RAM 映射由 TBD-01/06 决定。

```text
tile_req → context_controller → folded_scheduler
mac → operand_latch ──────────────→ mac_lanes_accumulator
                                          ↓ final slice
                                     finalizer → result RAM
                                                     ↓
                              response_emitter → result / slice_rsp
```

顶层 `pl/rtl/compute/compute_engine_top.sv` 仅接线；全部 `clk_compute/rst_compute`，无 DDR/DMA 控制端口。

| ID | 源码目标（相对 pl/rtl/compute） | 入口/状态责任 | 任务 / 测试 |
|---|---|---|---|
| M8.S01 | `compute_context.sv` | tile_req、tag/slice/extent/arith snapshot；生命周期/first/last | P4-002；T-COMPUTE-01/03 |
| M8.S02 | `operand_latch.sv` | mac valid/ready；A/B/q 配对暂存、类型扩展 | P4-002；T-COMPUTE-01/03 |
| M8.S03 | `folded_scheduler.sv` | group 地址/mask、accepted/committed、K 顺序 | P4-002；T-COMPUTE-02/03 |
| M8.S04 | `mac_lanes_accumulator.sv` | 中心化乘法、P 个 bank 的累加与写提交 | P4-001/002；T-COMPUTE-01/03 |
| M8.S05 | `result_finalizer.sv` | 最终一次 bias/requant/cast、result RAM | P4-002；T-COMPUTE-01/03 |
| M8.S06 | `compute_response.sv` | row-major result、slice_rsp、fault/cancel/quiescent 汇总 | P4-002；T-COMPUTE-02/03 |

## 2. 子模块行为

<a id="m8-s01"></a>
### M8.S01 — ContextController

IDLE 接受 first_k=1/slice0，锁全部 arithmetic identity 与需要的动态参数值，进入 INIT；INIT 逐 bank address 清本 work 的累加状态，完成才接受 mac。后续 tile_req 必须同 tag、连续 slice、同 mv/nv/算术快照和batch/m0/n0，更新合法k0/kv/last；不得清累加器。k0须等于先前已完成片的有效K之和，最后片kv可以较小。每 slice 清 accepted/committed/q_next，last 后进入 FINALIZE。

tile_req.ready 仅在 IDLE/BETWEEN、无旧响应且非 fault/cancel 时为1。BETWEEN 保留上下文，不是 quiescent。错误立即上报并取消整个上下文，不能修改 extent 继续算。K=0 无合法请求路径。

<a id="m8-s02"></a>
### M8.S02 — OperandLatch

一个向量槽，`mac.ready = context_accepting && slot_empty && no_cancel_or_fault`。fire 时核对 tag/slice/q、有效 extent，从 packed operand 按 signedness 扩展；零点减法在足够宽有符号域执行，原始8位数不得先截断差值。锁存的 A/B 在 S03 消费所有组前保持不变。

mac fire 仅表示 accepted 加一；不能直接 committed 加一。槽的完成事件由 S03 在最后有效/屏蔽组都处理完时发回；初版不在同一边沿释放槽并接下个向量，简化取消与容量判定。

若已批准量化合同使用轴参数，索引取 work 的全局 m0/n0 和 `k0+q`，不能把局部 q 当作整个 K 的绝对索引。参数只支持已生成的 axis/广播模式；未实现模式在 profile 校验时拒绝。全局坐标由静态 work/slice 表派生，不新增任意运行时矩阵指令。

<a id="m8-s03"></a>
### M8.S03 — FoldedScheduler

组数 `G=ceil(MT*NT/P_LANES)`。每个 q 顺序 g=0..G-1，按上式选 A[m]、B[n]，屏蔽无效 lane；不跨 q 重排。初版组间也不重叠：发组请求、等该组的累加写提交，再发下一组。最后组提交后 committed+1 并释放向量槽。

accepted==kv 后停止接收，但须等 committed==kv。非末片此时才允许运行 slice_rsp；末片先 FINALIZE。cancel/fault 禁止新的 group 发射，已发不可停物理运算携带 context generation，其旧写提交被丢弃；等待 pipeline 无残留才可 quiescent。

<a id="m8-s04"></a>
### M8.S04 — MAC 与 banked accumulator

P 个 lane 各拥有深度 G 的 accumulator bank。一个 group 读各 bank 同一 address=g，选择有效 A/B，计算中心化 product，再加原 accumulator 后写回。LOAD/INIT、MAC update、FINALIZE read 分相位，避免端口争用与读写同址歧义；RAM payload 不在全局 reset 整阵列清零，而是 INIT 显式写零。

使用显式位宽的 signed 运算，product、加法中间位宽与 W_ACC 来自 M3 证明。参考使用直接 zero-point 中心化，首版不做代数补偿或多乘打包。DSP 映射由综合报告确认，不能把一个逻辑 lane 宣称等于一个 DSP。若算子要求 wrap/saturate，按已证明合同在规定步骤执行；不偷偷替换输出语义。

组内采用注册阶段，声明 `R_ACC>=1,L_MUL>=1,L_ADD>=1`。下节边沿合同给出不重叠基线；优化流水线必须更新周期模型而保留 K 顺序/数学与取消语义。

<a id="m8-s05"></a>
### M8.S05 — Finalizer

仅最后 slice 且全部 MAC committed 后，按有效 row-major 遍历 accumulator。执行 arith_cfg 的剩余有序步骤：无后处理直接 cast；需要 bias/requant 的配置只应用一次。每元素先检查模式支持，再计算/写 result RAM；不支持浮点/scale轴等模式在 M3/启动检查拒绝，不能在此给近似占位值。

初版一次一个输出元素在途，等待其结果写提交后再读下一个。result RAM 预留最多 MT*NT*W_Y bits，与 accumulator 分开，全部有效值写完才开始 OUTPUT。round/tie/负数/饱和必须和 Reference 一致；真实 multiplier/shift/latency 当前 TBD-01/06。

<a id="m8-s06"></a>
### M8.S06 — ResponseEmitter

非末片不发 result；committed==kv 才发 slice_rsp，保持到 fire 后进入 BETWEEN。末片从 result RAM 按 row-major 读取，一项 pending result，row/col/last/value/tag stall 稳定；只有最后 result fire 后才置 slice_rsp.valid。rsp fire 后上下文才回 IDLE。

本地 fault 为 sticky 独立旁路，立即可见；cancel 同步取消内部 result/rsp，不等待下游消费旧成功。quiescent 由 context 无效、operand 无 pending、运算/读返回全排空、结果/响应无 pending 合取。不能只看 FSM==IDLE 而忽略旧 pipeline。

## 3. 组执行边沿与周期公式

以下 latency 定义为请求边沿到结果寄存器 post 更新的边沿差，不与 ready/valid handshake 迟一拍规则混淆。S03/S04 的组请求是单拍内部 enable，只有 S04 空闲才允许，回报 commit 也是同步事件。

| 相对 group_issue 边沿 e | 行为 |
|---|---|
| e | 接受本组 g、lane mask、操作数，启动 accumulator read |
| e+R_ACC | acc read 数据 post 可用 |
| e+R_ACC+1 | 锁乘法输入并启动乘法阶段 |
| e+R_ACC+1+L_MUL | product post 可用 |
| e+R_ACC+2+L_MUL | 锁 acc/product 并启动加法阶段 |
| e+R_ACC+2+L_MUL+L_ADD | 新累加值 post 可用 |
| e+R_ACC+3+L_MUL+L_ADD | 有效 lane 写 accumulator，group_commit |

定义 `D_GROUP=R_ACC+L_MUL+L_ADD+3`。相邻 group_issue 至少间隔 `D_GROUP+1`，未裁剪的物理 G 组均走该节拍，invalid lane 禁止写。mac 在 e0 接受，第一组 e0+1 issue，最后组在 `e0+G*(D_GROUP+1)` commit。无外部 stall 且仍有输入时，下一 mac 最早在 `e0+G*(D_GROUP+1)+1` 接受；这是初版向量接纳间隔，不是最终阵列峰值。

初始化每拍清 P 个 bank 同 address，G 个写边沿；进入/退出 INIT 的状态边沿另按轨迹计。FINALIZE 周期为有效输出数乘单元素实际步骤成本加状态开销，步骤 latency 固化到 profile 后可精确计算，当前数值 TBD。OUTPUT 包含 RAM 读和下游背压，不能给无限 stall 下的有限上界。

## 4. 指标与验证分配

| 子模块 | F：硬判据 | D / M：容量与性能 |
|---|---|---|
| M8.S01 | first 仅初始化一次；后片不丢部分和；非法 slice 拒绝 | 初始化 writes=`G*P_LANES` 个物理槽，超出 MT*NT 槽可屏蔽 |
| M8.S02 | 配对/q 一致；ready 不超容量；无提前 committed | 1个向量槽；bits=`MT*W_A_centered+NT*W_B_centered` 加身份 |
| M8.S03 | 每有效输出每 q 更新恰一次；accepted-committed∈{0,1} | `G=ceil(MT*NT/P_LANES)`；mac 接纳间隔按上节公式 |
| M8.S04 | 精确模式逐元素差异=0；位宽/符号/溢出满足合同 | acc bits=`P_LANES*G*W_ACC`；逻辑乘法 lane=P_LANES；DSP/BRAM/LUT 待综合 |
| M8.S05 | bias/requant 每有效输出一次；mode 不支持拒绝 | final output count=`mv*nv`；result RAM bits≤`MT*NT*W_Y`；latency TBD-06 |
| M8.S06 | 最后 result fire 前不 rsp；stall 稳定；取消无旧成功 | 一个 result pending、一个 slice rsp；输出背压周期独立记录 |

有效工作量每 work=`mv*nv*K` MAC；若报告 OPS，明确是否把一次 MAC 算2次操作。基线有效吞吐为 `有效 MAC / 实际计算区间`，不能用 `P_LANES*fclk` 代表该折叠实现；该值至多是算术发射上界且不含供数/停顿。完整收益继续按 Custom Op 与端到端 Benchmark 判断。

M7 与 M8 各持有一份结果 Tile，联合资源账本必须计入两份；M8 accumulator 的 bank 深度向上取整导致的物理空槽也需计入。只有实现后时序满足冻结约束且资源在预算内才签核，不能以公式当作资源报告。

## 5. 实施顺序

M3 数学 oracle/位宽证明 → S04 单 lane 极值与 RAM 提交 → S02/S03 多组/非整尾 → S01 多 K 分片 → S05 数值后处理 → S06 随机 stall/cancel → 与 M7 实际字节包联合。synthetic sweep 至少覆盖 P=1、P 不整除 MT*NT、mv/nv 尾部、KT 尾部与不同 R_ACC/L_MUL/L_ADD；未支持模式做拒绝测试而不是跳过后宣称支持。

## 规范需求与验收入口

本模块实现受以下父规格规范性需求约束；内部参考结构不能替代它们：

[M08-ERR-001](../08_COMPUTE_ENGINE.md#m08-err-001)、[M08-FR-001](../08_COMPUTE_ENGINE.md#m08-fr-001)、[M08-IF-001](../08_COMPUTE_ENGINE.md#m08-if-001)、[M08-IF-201](../08_COMPUTE_ENGINE.md#m08-if-201)、[M08-NUM-001](../08_COMPUTE_ENGINE.md#m08-num-001)、[M08-NUM-002](../08_COMPUTE_ENGINE.md#m08-num-002)、[M08-NUM-003](../08_COMPUTE_ENGINE.md#m08-num-003)、[M08-NUM-004](../08_COMPUTE_ENGINE.md#m08-num-004)、[M08-NUM-005](../08_COMPUTE_ENGINE.md#m08-num-005)、[M08-NUM-006](../08_COMPUTE_ENGINE.md#m08-num-006)、[M08-NUM-007](../08_COMPUTE_ENGINE.md#m08-num-007)、[M08-NUM-201](../08_COMPUTE_ENGINE.md#m08-num-201)、[M08-TM-001](../08_COMPUTE_ENGINE.md#m08-tm-001)、[M08-TM-002](../08_COMPUTE_ENGINE.md#m08-tm-002)、[M08-TM-003](../08_COMPUTE_ENGINE.md#m08-tm-003)、[M08-TM-004](../08_COMPUTE_ENGINE.md#m08-tm-004)。

每个 S ID 到 Requirement/Test 的逐项关系见[需求追踪](../../verification/REQUIREMENTS_TRACEABILITY.md)；上下游类型和所有权以[公共合同](../00_INTERFACE_CONTRACT.md)为准。所有实现验证仍为 NOT_RUN。

### 数值身份补充

计算配置按公共arith_cfg_id、param_snapshot和work_origin接入；first_k完整锁存动态参数，后片不得重新取可变总线。实际支持矩阵以M3的ArithmeticRecord为准，未实现模式拒绝；内部fold/group周期仅用于所选参考profile的性能oracle。
