# M7 子模块实现设计

> v0.2 · 2026-11-15 · 7 个子模块 · 首版单缓冲、串行 RAM 访问

导航：[实现入口](00_IMPLEMENTATION_INDEX.md) · [M7 行为规格](../07_DATAFLOW_BUFFER.md) · [M3 布局](03_MODEL_PREPARATION_IMPL.md) · [M8 实现](08_COMPUTE_ENGINE_IMPL.md) · [测试计划](../../verification/TEST_PLAN.md)

> **适用状态：Proposed 实现参考。** 公共合同/父规格定义可观察行为；本文的内部结构和空载周期只约束选择该 reference profile 的实现，不是已测性能或生产冻结。不同内部代码须通过相同接口、数值、ownership 和异常测试。参数证据及状态以父规格配置表和公共合同为准。

## 1. 结构、存储和端口

```text
M6 work_req → work_controller → ingress_parser → tile_ram(A/B/PARAM)
                                    ↑                 ↓
MM2S AXIS ──────────────────────────┘          operand_reader → M8 mac
M8 result → result_store → axis_tx_packer → S2MM AXIS
                ↑              ↑
             fault_barrier ← 所有错误 / cancel
```

顶层 `pl/rtl/dataflow/dataflow_top.sv` 连线。所有叶子 `clk_compute/rst_compute`；stream 宽度为 `8*B_AXIS`、TKEEP 为 B_AXIS。内部控制与 M8 端口使用公共 package。

| ID | 源码目标（相对 pl/rtl/dataflow） | 状态/接口所有权 | 任务 / 测试 |
|---|---|---|---|
| M7.S01 | `work_controller.sv` | work/slice/q 调度；tile_req/slice_rsp/work_rsp | P4-003；T-DATA-01/03 |
| M7.S02 | `axis_ingress_parser.sv` | 输入 beat、segment/byte/element parser、packet 检查 | P4-003；T-DATA-01/02/03 |
| M7.S03 | `tile_ram.sv` | A/B/PARAM 写提交和单请求同步读接口 | P4-001/003；T-DATA-01/03 |
| M7.S04 | `operand_reader.sv` | 向量寄存器、read 请求、mac valid/q | P4-003；T-DATA-01/03 |
| M7.S05 | `result_store.sv` | result 校验、写入和有效结果计数 | P4-003；T-DATA-01/03 |
| M7.S06 | `axis_tx_packer.sv` | 输出 beat hold、TKEEP/TLAST、tx bytes | P4-003；T-DATA-01/02/03 |
| M7.S07 | `fault_barrier.sv` | 首错、取消传播、外部保持和 quiescent | P4-003/004；T-DATA-02/03 |

内部 RAM 写接口为 `wr_valid/ready, region, elem_addr, elem_value`，fire 表示提交到 RAM 写口；读为 `rd_req(valid/ready,region,elem_addr)`、`rd_rsp(valid/ready,value)`，一笔读在途，返回停顿时保持。接口读延迟定义为：请求 e 接受后，rsp.valid 最早 post[e+R_RAM]，最早响应 fire 在 e+R_RAM+1，`R_RAM>=1`。实际 primitive 外面用寄存器 wrapper 满足此合同，不把原始 BRAM 的 read latency 与握手边沿混用。

## 2. 子模块实现

<a id="m7-s01"></a>
### M7.S01 — WorkController

采用 IDLE→PARAM/A_LOAD/B_LOAD→ISSUE→FEED→WAIT_SLICE→下一片或TX→RESP。work_req 接受时锁描述并清 rx/tx/result/slice/q/fragment；PARAM 缺省零 span 时跳过。每一段装载完成不仅是最后输入 beat fire，还须 parser 残余 bytes 和所有 RAM write 已提交。

ISSUE 发送 tile_req，fire 后 FEED；q 仅 mac fire 增加。每片 k_valid 个向量后 WAIT_SLICE，期间 S05 继续接收 result。匹配 slice_rsp 后才进入下一片；末片 slice_rsp.ready 仅在 input TLAST 已验证且 result 全部写提交后置1；result.ready 与之独立，rsp 接收后才 TX。最后输出 fire 后产生 work_rsp，保持至 M6 接收；不能同拍从新 work_req 重新开始。

q 的唯一可写寄存器归 S04；S01 发 begin_slice/stop 控制并观察 mac fire/本片结束，不另维护一份可独立推进的 q。S01 拥有 slice_id 和整个 work 状态，parser/result/tx 各只拥有自己的字节或元素游标。

<a id="m7-s02"></a>
### M7.S02 — IngressParser

首版只缓存一个完整 beat，按 byte lane 从低到高逐字节消费，每拍最多处理一个 byte，完成一个元素时交 S03。支持跨 beat 元素：保存 `fragment_value/fragment_bytes`，按 little-endian 拼接；元素最终 byte 必须使用本拍新值。段内 padding 元素可写到物理位置，但计算不读有效范围外的 K；段 alignment bytes 消费计数但不写 Tensor。

每 beat 接受前检查 TKEEP/TLAST 与该 packet 剩余长度：非末 beat 全 keep，末 beat 低位连续且恰够剩余 bytes，仅 packet 最后一 beat TLAST=1。段结束但非 packet 结束不产生 TLAST。由于非末段按 B_AXIS 对齐，一 beat 不跨段；元素可以跨 beat。提前 TLAST、缺失 TLAST、超长或孔洞 keep 均 fault，已 fire 的有效 bytes 仍计入统计。

正常 ready 仅在 beat 缓存空且当前 FSM 允许装载时为1，缓存未消费完不接下一 beat。FAULT/CANCEL 转 drop-only ready=1，不再写 RAM；计数/诊断与丢弃分类分开。一次停止事件不能把仍在寄存器里的旧 bytes 当作新 work 头。

<a id="m7-s03"></a>
### M7.S03 — TileRam

分别保存 A `MT*KT` 元素、B `KT*NT` 元素和有界 PARAM；A 地址 `m*KT+q`，B 地址 `q*NT+n`。初版每个存储 region 一逻辑写口、一同步读口；LOAD 时无计算读，FEED 时无加载写，不依赖同址读写模式。

物理映射可使用推断 RAM 或固定 primitive，wrapper 的 request/response 延迟和容量不变。非法地址 fault；编译时检查深度/位宽及总预算。复位清 wrapper valid/outstanding，RAM payload 不全清；装载覆盖和 context valid 保证旧内容不被使用。

共享 cancel 到达时清尚未接受的内部 request/response valid，已发 RAM read 保留内部在途标记直至确定返回，再直接丢弃，不等待已取消的 S04 重新拉 ready。该期间 quiescent=0；所有残留退出才置1。已提交 RAM write 可完成，但上下文立即 invalid，不得计入正常段完成或被新 work 使用。

<a id="m7-s04"></a>
### M7.S04 — OperandReader

每 q 开始清无效 lane 的向量寄存器，按 m=0..mv-1 读 A[m,q]，再按 n=0..nv-1 读 B[q,n]。一次只发一个 RAM read 并等响应；全部有效元素返回后才置 mac.valid，payload 包含完整配对向量、tag/slice/q。无效 M/N lane 明确填0并由 extent 屏蔽，不能把 padding zero-point 当有效运算。

mac stall 期间不重读/改向量；fire 后才推进 q 并开始下一向量。首版不预取下一 q、不重叠 LOAD/FEED，避免 bank 数、read-after-write 和取消排空解释分叉。以后若增加预取，必须声明 outstanding credit 和 generation。

空载边沿合同：tile_req 或前一个 mac 在 e0 fire 后，第一笔元素读最早 e1；一个 read response fire 后下一笔 read 最早下一边沿。令 E=mv+nv，wrapper 符合上文 R_RAM 定义，则最后元素响应最早 e0+E*(R_RAM+2)，mac.valid 在其 post 置位，最早 mac fire 为再下一边沿。这里未计 M8 ready stall，若实例选择额外寄存器级须在 profile/周期 scoreboard 中增加，不能声称仍满足此最小延迟。

<a id="m7-s05"></a>
### M7.S05 — ResultStore

只在最后 slice 收集有效 row-major 结果；expected linear index r 从0开始，期望 row=floor(r/nv)、col=r%nv、last=(r==mv*nv-1)。身份、坐标、顺序、类型/数值模式不符 fault，不依据对方 row/col 任意寻址。

按逻辑连续地址 r 写结果 Tile RAM，write commit 前的 pending 返回要有容量；result.ready 只有能保存本次数据时才置1。received_count 与 committed_count 分开；all_results_ready 需两者均达到 mv*nv 且无 pending write。TX 与收集不重叠。

<a id="m7-s06"></a>
### M7.S06 — AxisTxPacker

读取连续结果字节，组成一个 pending beat；elem/byte fragment 跨拍保留。beat 填满或已到有效输出末尾才置 TVALID；末尾 TKEEP 为有效低位，TLAST 仅最后一次。无效 byte lane 固定0便于检查，但不计有效传输。

TX ready stall 时所有信号保持；tx_bytes/beat index 仅 fire 推进。cancel 后不产生新 beat，但既有 pending beat 必须持有到 fire 或协调硬复位；因此 soft abort 不能保证在无限背压环境下有限 quiescent。

<a id="m7-s07"></a>
### M7.S07 — FaultBarrier

观察 parser/RAM/result/M8 错误即锁首错并上报 M6，独立于正常 rsp 和 TX。fault/cancel 按公共优先级使内部新事务失效，同步向 M8 发 cancel。已经握手的 response 消费后丢弃；未握手内部通道按共同 cancel 规则清除。

quiescent 条件为 reader/write/response 全部无 pending、M8 quiescent、外部输出无 pending；drop-only 输入不阻止本地 quiescent，但 M5 必须另证明 DMA 停止。FAULT/CANCEL 保持至协调 reset，quiescent=1 本身不是重新接单许可。

## 3. 指标与存储预算

| 子模块 | F：判据 | D / M：明确指标 |
|---|---|---|
| M7.S01 | 每片恰 kv 次 mac fire；每 work 恰一个成功 rsp | slice 数=`ceil(K/KT)`；成功前所有结果/输入/输出条件齐备 |
| M7.S02 | 每有效 byte 恰解释一次；非法 packet 不成功 | 每 beat 一个缓存；首版 byte 处理上限1 byte/cycle，额外握手/写 stall 单列 |
| M7.S03 | 越界=0；未写完不发 tile；无同址读写依赖 | payload bits=`MT*KT*W_A + KT*NT*W_B + PARAM_bits`；物理 BRAM 数含映射碎片另报 |
| M7.S04 | A/B 同 q 同步；mac stall 稳定 | 每 q RAM reads=`mv+nv`；向量寄存器 bits=`MT*W_A+NT*W_B`；串行读取时间由 R_RAM 和请求/响应事件精确推导 |
| M7.S05 | result 顺序/tag/last 全检；覆盖恰一次 | 最大储存 bits=`MT*NT*W_Y`；有效数据 bytes=`mv*nv*sizeof(Y)` |
| M7.S06 | 正常输出长度与 M3 完全一致；末 stall 不早完成 | beats=`ceil(output_bytes/B_AXIS)`；总周期含 RAM 读/拼包/背压 |
| M7.S07 | fault 不等待 output；取消无旧 completion | 正常无 stall 清理时间由 pending 数/延迟推导；外部无限 stall 无有限上界 |

首版 work 时间按互斥状态累计：`C_load + C_issue + C_feed_and_wait + C_tx + C_rsp`，每个状态实际驻留周期计一次。C_feed_and_wait 包含向量读取、M8 ready stall、结果及片响应，不能另把这些重加到总时间。理想外部 AXIS bandwidth `B_AXIS*fclk` 只是线路上界，本实现 byte parser 和串行读会更慢；必须报告这些瓶颈。

## 4. 实施顺序

S02/S03 byte oracle → S04 配对向量 scoreboard → S05/S06 结果重组 → S01 全 work → S07 对抗停顿/取消 → M8 联合。synthetic 测试包含多字节元素跨 beat、段对齐 padding、MT/NT/KT 非整尾与不同 R_RAM。

## 规范需求与验收入口

本模块实现受以下父规格规范性需求约束；内部参考结构不能替代它们：

[M07-ERR-001](../07_DATAFLOW_BUFFER.md#m07-err-001)、[M07-FR-001](../07_DATAFLOW_BUFFER.md#m07-fr-001)、[M07-FR-002](../07_DATAFLOW_BUFFER.md#m07-fr-002)、[M07-FR-003](../07_DATAFLOW_BUFFER.md#m07-fr-003)、[M07-IF-001](../07_DATAFLOW_BUFFER.md#m07-if-001)、[M07-IF-002](../07_DATAFLOW_BUFFER.md#m07-if-002)、[M07-IF-201](../07_DATAFLOW_BUFFER.md#m07-if-201)、[M07-NUM-001](../07_DATAFLOW_BUFFER.md#m07-num-001)、[M07-NUM-002](../07_DATAFLOW_BUFFER.md#m07-num-002)、[M07-TM-001](../07_DATAFLOW_BUFFER.md#m07-tm-001)、[M07-TM-002](../07_DATAFLOW_BUFFER.md#m07-tm-002)、[M07-TM-003](../07_DATAFLOW_BUFFER.md#m07-tm-003)、[M07-TM-004](../07_DATAFLOW_BUFFER.md#m07-tm-004)、[M07-TM-005](../07_DATAFLOW_BUFFER.md#m07-tm-005)、[M07-TM-006](../07_DATAFLOW_BUFFER.md#m07-tm-006)、[M07-TM-201](../07_DATAFLOW_BUFFER.md#m07-tm-201)。

每个 S ID 到 Requirement/Test 的逐项关系见[需求追踪](../../verification/REQUIREMENTS_TRACEABILITY.md)。上下游类型和所有权以[公共合同](../00_INTERFACE_CONTRACT.md)为准。

8×8 候选使用 64 位 AXIS，在 FEED 内每拍发送一组 16 B 操作数。A 的 8 个 64 位行 bank 并行读取同一 q，B 以一个 64 位字返回对应向量。同步读和返回队列共享两个信用。8×8 的 S02 段解析与分片调度位于 `m7_projection_feed.sv`，S03/S04 使用 `tile_ram.sv` 和 `operand_reader.sv`。串行参考的接口和周期公式描述本文其余章节。[8×8 供数合同](M7_8X8_PROJECTION_FEED.md) · [P4-003 输入子项证据](../../../reports/P4-003/20261123-m7-feed-8x8/summary.md)

### 最终提交与快照补充

S01仅在S05 received/committed均达期望且无pending写时允许最终slice_rsp.ready；S05 result.ready不依赖此条件。PARAM装载后构造公共固定宽快照并在first_k提交给M8，后片保持一致；不靠M8直接访问未定义的M7内部RAM。
