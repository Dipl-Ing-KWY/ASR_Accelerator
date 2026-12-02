# M7 — Dataflow & Buffer Specification

> v0.4 · 2026-11-15 · PL AXI4-Stream / Scratchpad / 固定 Tile 流程  
> 实际 Tensor 形状、packet 长度、Tile 和存储尺寸尚为 TBD。

导航：[总体设计](../OVERALL_DESIGN.md) · [公共接口](00_INTERFACE_CONTRACT.md) · [M3](03_MODEL_PREPARATION.md) · [M5](05_SHARED_MEMORY_DMA.md) · [M6](06_ACCELERATOR_CONTROL.md) · [M8](08_COMPUTE_ENGINE.md) · [测试计划](../verification/TEST_PLAN.md)

## 工程阅读入口（统一质量结构）

| 质量项 | 本模块的明确答案 / 权威位置 |
|---|---|
| Overview & Scope | packet/BRAM/供数/输出重组；不决定量化或访问DDR；原第1节保留 |
| Dependencies & Architecture | M5 AXIS/M6控制→M7↔M8；M3布局；内部 7项：work、parser、RAM、reader、result、TX、fault |
| Interface Specification | [公共类型/端口/API](00_INTERFACE_CONTRACT.md)是权威，本文既有接口/格式章节细化本模块 |
| Functional Requirements | 正文M07-FR/IF/TM/NUM/ERR编号；旧编号只作兼容别名 |
| Timing & Concurrency | 正文v0.2行为章节的FSM/事件；本次补充关闭边界分歧 |
| Memory & Dataflow | 正文布局/生命周期及[子模块实现](implementation/07_DATAFLOW_BUFFER_IMPL.md)的角色/容量表 |
| Configuration & Parameters | 本文末配置状态表；状态与运行时可变性分开 |
| Performance & Resource | 原预算章节及实现指标；F为期望、D为公式、M为待测，不填假结果 |
| Verification & Acceptance | [逐项追踪](../verification/REQUIREMENTS_TRACEABILITY.md)与[测试执行合同](../verification/TEST_PLAN.md)；NOT_RUN |
| Open Issues & Risks | P1-006/P4-001/003/004；byte oracle/RAM/背压/取消；影响M3/M5/M8；[TBD登记](../decisions/ARCHITECTURE_DECISIONS.md)不因本次修订关闭 |

## 1. 职责与结构

M7 连接 DMA AXIS 与 M8 数学接口，负责 packet 解码、Tile/布局转换、BRAM/FIFO 所有权、K 分片推进、输出重组和协议计数。M7 不访问 DDR 地址、不做图分区、不负责量化算法选择。

```text
MM2S → AXIS byte/packet checker → 固定段解包
     → A/B scratchpad → M8 operands / reduction control
M8 result → 输出 buffer → 固定布局打包 → AXIS checker → S2MM
M6 work_req → 固定 schedule 选择 → 本地数据流控制 → work_rsp / 独立 fault
```

<a id="m07-fr-001"></a>
**M07-FR-001**（兼容别名 `M7-001`）：V1 一个 work 对应一个输出 Tile 的完整 K 归约，work 内按 manifest 顺序加载 K 分片；work 之间不保留隐式 partial sum 或权重 cache。后续复用权重/多 work 流水必须升级协议及测试，不能只改其中一个模块。

## 2. 接口和包语义

输入、输出 AXIS 均包括 TDATA、TKEEP、TVALID、TREADY、TLAST；总线宽度/端口连接 TBD-04。字节顺序小端，beat 内低字节 lane 对应低地址；pack 规范定义张量元素顺序，不能用总线端序代替 layout。

<a id="m07-if-001"></a>
**M07-IF-001**（兼容别名 `M7-002`）：每个 work 输入 packet 的段顺序由 M3 固定为参数段（若需要）及逐 K 分片的 A/B；各段长度和对齐由表确定。段间 padding 必须明确，不携带额外 TLAST。输出 packet 为固定输出 Tile，末 beat 唯一 TLAST。V1 不靠数据内容判定段结束。

<a id="m07-err-001"></a>
**M07-ERR-001**（兼容别名 `M7-003`）：除末 beat 外 TKEEP 全有效，末 beat 只允许低位连续有效；传输长度非零。计数只在 valid/ready 成立时累加有效字节。收到提前 TLAST、期望末尾没有 TLAST、超长/TKEEP 不合法都锁存错误。若完全缺失后续输入，驱动超时会终止任务；本地不能无限等候而隐瞒状态。

输出 payload/TKEEP/TLAST 在 stall 时稳定；输出消费未完成前不能覆盖 buffer。输入允许背压，但不能在未握手时推进地址/段/K 索引。

## 3. M8 本地协议

M7 向 M8 提交公共契约 M00-IF-014 中的 `tile_req`，再经配对 `mac` valid/ready 通道交付操作数；不再保留“valid/ready 或直接同步存储读取”两种边界解释。BRAM 读取在 M7 内部处理，宽度/读延迟数值为 TBD-06。

<a id="m07-num-001"></a>
**M07-NUM-001**（兼容别名 `M7-004`）：first_k 清本输出 Tile 的累加器，后续 K 分片累加，last_k 才产生最终结果；bias/输出转换的应用次数必须与 M8 规范一致。M7 必须在 first_k 前保证前一 work 已退出，不允许不同输出 Tile 的累加状态交叉污染。

<a id="m07-tm-001"></a>
**M07-TM-001**（兼容别名 `M7-005`）：V1 M7/M8 边界采用可背压的请求、配对 MAC、结果和分片响应通道。M8 的不可停内部流水线必须由 M8 自己预留容量并控制 ready；M7 不负责推测其供给周期。不能对外声称有 ready，却内部无条件消费。

## 4. 存储组织与复用

| 存储 | 保存内容 | 所有权 |
|---|---|---|
| 输入/权重 scratchpad | 当前 K 分片的有效元素及 padding | FILLING → READY → COMPUTING → FREE |
| 累加存储 | 当前输出 Tile 所有 K 分片部分和 | M8 从 first_k 到最终结果握手独占 |
| 输出 buffer/FIFO | 已完成 Tile 的可传输输出 | WRITING → READY → DRAINING → FREE |
| 参数存储 | 当前 work 的量化/静态属性 | PARAM 装载时写；参数全部提交并校验后只读至本地终态 |

<a id="m07-fr-002"></a>
**M07-FR-002**（兼容别名 `M7-006`）：先证明单缓冲正确性；ping-pong 是后续优化选项。双缓冲采用独立 bank 状态，producer 只能写 FREE bank，consumer 只能读 READY bank，切换由完成握手驱动。不能用翻转 bit 代替 bank 生命周期检查。

对 Tile 大小 `Mt,Nt,Kt` 和每元素字节数 `bA,bB,bAcc,bY`，初步存储模型为：

`B_M7_payload = Mt*Kt*bA + Kt*Nt*bB + Mt*Nt*bY + PARAM/FIFO/beat/vector`；采用折叠参考 M8 时，另计 `B_M8_payload = P_LANES*ceil(Mt*Nt/P_LANES)*W_ACC/8 + Mt*Nt*bY + operand/pipeline`。内部非字节位宽按 bits 精确汇总再向上取整；M7/M8 各自的结果 RAM 不能漏算或合并成一份。

该式是有效存储估算；BRAM 实例数还需考虑端口、宽深比、banking、对齐和综合映射，不可直接用总字节除容量宣称资源满足。

## 5. 边界、padding 与固定表

<a id="m07-num-002"></a>
**M07-NUM-002**（兼容别名 `M7-007`）：M/N 尾 Tile 保留真实有效范围，填充结果不得作为逻辑输出；K 尾部填充应使用量化零值或 mask 屏蔽，不得默认填数值 0 就等价于实数 0。表必须说明 padding 是在 PS staging、M7 还是 M8 处理，责任只能有一个明确来源。

输入顺序、transpose/broadcast、weight repacking 和输出坐标都按 M3 表；M7 不为未知 shape 临时推断 stride。任何访问不得超过表声明的 scratchpad 或 packet 范围。A/B 复用次数必须可从 schedule 推导，并与 Golden 计数一致。

## 6. 完成、错误与复位

<a id="m07-tm-002"></a>
**M07-TM-002**（兼容别名 `M7-008`）：本地成功要求所有输入字节接收、M8 正常完成、输出字节数正确且末 beat 已握手；以成功 work_rsp 向 M6 报告 tag 和实际字节数；错误/取消不发送成功 rsp，使用 fault/quiescent。输出送入 DMA 只证明 stream 传输完成，DDR completion 仍由 M5 判定。

错误立即锁存并停止启动新 Tile；保持 AXIS 协议直到 M5 停 DMA/隔离复位。ABORT 按第 8 节取消内部队列/计算，但不能清掉尚未握手的外部输出 valid；协调 reset 才统一清 bank、计数和残留。下一 work 必须从 clean state 开始，不能把旧 FIFO 数据当新参数。

当前 V1 M6/M7/M8 必须同一计算域；新增内部时钟域属于版本化变更，需为所有请求/响应、fault 和 reset 定义 CDC，不能作为本版任选实现。

## 7. 性能、验证与开放项

记录输入等待、M8 等待、输出背压、bank 冲突和有效计算占比。吞吐不只取决于 MAC 并行度，也受 BRAM 端口和 DMA 包开销限制。Tile/阵列/BRAM 预算与频率 TBD-06；需要保证的持续吞吐 TBD-09。

[T-DATA-01/02](../verification/TEST_PLAN.md)：先用 M8 stub 测数据位置/次数和 AXIS，不依赖神经网络计算；覆盖单元素、非整 Tile、多个 K 分片、tail mask、随机 stall、短长包、TLAST 错位、reset/abort、可选 ping-pong bank 竞争。输出 byte stream 必须与独立 pack/unpack Reference 完全一致。

工作表 TBD-01、AXIS/DMA 参数 TBD-04、本地接口/存储预算 TBD-06；与 [M8](08_COMPUTE_ENGINE.md) 一起通过模型分析门槛后再冻结 RTL 端口。开放项见 [决策记录](../decisions/ARCHITECTURE_DECISIONS.md)。

## 8. v0.2 确定性数据流算法

### 8.1 Packet 到存储的唯一映射

<a id="m07-if-002"></a>
**M07-IF-002**（兼容别名 `M7-101`）：V1 layout 使用 M3 第 9 节的段表：可选 PARAM，然后每个 K 分片的 A_s、B_s；每段起始 byte offset 按 AXIS beat 字节数 B 对齐，段内 padding 仍占传输字节。段间不插 TLAST。M7 按 offset/length 解包，不读取隐藏包头、不从数据值猜段边界。一个 beat 不跨两个段；最后一段可为非整 beat。

元素按小端组装；A_s 为物理 `[Mt,Kt]` 的 row-major，B_s 为 `[Kt,Nt]` 的 row-major。仅有效 extent 参与数学运算。末尾 packet padding bytes 与量化 pad 元素不同：前者跳过不送 M8，后者位于已声明物理数组、按 extent 屏蔽。输出只含 `[m_valid,n_valid]` row-major 的有效元素，不输出 M/N padding。

输入计数 `rx_next = rx_bytes + popcount(TKEEP)` 只在 AXIS fire 更新。应满足 `rx_next <= EXPECT_IN_BYTES` 且 `TLAST == (rx_next == EXPECT_IN_BYTES)`；不满足即 fault，故障 beat 仍算已接收但不参与后续算术。每个非末 beat TKEEP 全 1；末 beat 为低位连续 1，不能零长。未 fire 的 invalid payload 不触发包错。

### 8.2 单缓冲 V1 FSM

<a id="m07-tm-003"></a>
**M07-TM-003**（兼容别名 `M7-102`）：V1 不重叠两片的 LOAD/COMPUTE，不启用 ping-pong；后续优化必须保持相同可观察合同并更新容量证明。状态及允许推进如下：

| 状态 | 动作/ready | 离开条件 |
|---|---|---|
| IDLE | work_req.ready=1；AXIS in.ready=0；无输出 valid | work_req fire 后锁表/tag、清计数，转 PARAM 或 A_LOAD |
| PARAM | 只接本段 packet 数据 | 参数齐且语义有效 → A_LOAD；错误 → FAULT |
| A_LOAD | AXIS ready 仅在当前 A bank/解包容量可接时有效 | 完整 A 段及其 padding 已接收 → B_LOAD |
| B_LOAD | 同上加载 B | 完整 B 段到齐，且 BRAM 写已提交 → ISSUE |
| ISSUE | tile_req.valid=1，payload 稳定；AXIS ready=0 | tile_req fire → FEED |
| FEED | 逐 q 读 A[:,q]/B[q,:]；mac.valid 由读结果就绪驱动 | 恰 k_valid 次 mac fire → WAIT_SLICE |
| WAIT_SLICE | 不接新 AXIS；result.ready 独立由存储容量驱动；非末片全部 MAC 已发才 rsp.ready；末片还须结果已全部写提交 | 非末片 rsp fire → 下一片 A_LOAD；末片 rsp fire 且输入末包已验证、无 pending write → TX |
| TX | 输入 ready=0，逐 beat 输出最终 Tile | 最后 AXIS out fire → RESP |
| RESP | work_rsp.valid=1，tag/计数稳定；所有请求 ready=0 | work_rsp fire → IDLE |
| FAULT / CANCEL | 锁 fault/转发 cancel，禁止新片/结果；AXIS in.ready=1，接收但丢弃，外部已有 out.valid 保持 | 外部 pending 输出消失且内部 quiescent → 保持停机；由 M6/M5 复位清场 |

只有最后输入 TLAST 已验证、最后 result 收齐、末片 slice_rsp 被消费后才能 TX。非末片不产生最终输出；任何半成品不会提前出现在输出 AXIS。

work_req fire 清 rx_bytes、tx_offset、result_count、slice_id 和解包残片，并使 bank 状态回到本 work 的初始分配；每次进入新的 FEED 将 q 置零。非末片 response 消费后 slice_id 仅加一次，不能因 WAIT_SLICE 多停若干拍而连续增加。

### 8.3 BRAM 与配对操作数

<a id="m07-tm-004"></a>
**M07-TM-004**（兼容别名 `M7-103`）：读延迟 `R_bram >= 1` 是冻结参数，不能假定组合读。M7 为每个读请求保留 q/tag；等 A/B 两侧对应向量均到齐后才置 mac.valid，payload 保持至 mac fire。q 从 0 开始，仅 mac fire 后加 1，达到 k_valid 后不再发 MAC。当前参考基线不预取下一 q；后续 Proposed 预取须显式信用/在途计数，并保持公共协议及取消行为。

同一 A/B bank 在 LOAD 写，在 FEED 读；V1 不依赖同地址读写的器件 read-first/write-first 行为。最后写提交后的下一边沿才允许读取。result 写入独立输出区，TX 只读已提交结果，不与 M8 同地址读写。

### 8.4 结果与分片顺序

<a id="m07-tm-005"></a>
**M07-TM-005**（兼容别名 `M7-104`）：结果期望序号 `r=0..m_valid*n_valid-1`，对应 `row=r//n_valid, col=r%n_valid`，last 仅在最大 r 为 1。只在 result fire 写相应 output slot 并增加 r。错 tag、坐标、last 或多余结果均 fault。

非末片 slice_rsp 只允许在本片全部 mac fire 后接收；末片还须所有结果 received_count 和 committed_count 均达 m_valid*n_valid 且无 pending write，才拉高 slice_rsp.ready。rsp fire 不自动使下片请求同边沿被接收：M7 更新状态后最早下一边沿发起新请求。参数/有效 M/N 在整个 work 内不变，K 分片 slice_id 必须从 0 连续增加。

### 8.5 输出背压与停机

<a id="m07-tm-006"></a>
**M07-TM-006**（兼容别名 `M7-105`）：TX 的下一 payload 由已保存结果和 tx_offset 生成，只有 out fire 才更新 tx_offset；stall 保持 data/keep/last。ABORT/fault 到达时不再生成新 beat；已经呈现的一拍必须完成握手或等待协调 reset。若该拍正好完成，计数仍更新，但不能回报 work 成功。内部 result/mac 等通道按 M00-TM-007 同步取消。

M7 quiescent 的条件为 M8 quiescent、无 BRAM 未提交结果、无旧内部 response、无外部 AXIS out.valid；IDLE 正常无上下文时也为 quiescent。FAULT/CANCEL 中即使达到 quiescent，仍不接受新 work，直到恢复 reset；fault 早已通过 sideband 通知 M6。接收并丢弃输入不创建新计算上下文，不妨碍本地 quiescent，外部 DMA 停机仍由 M5 确认。

### 8.6 时序例与验证

<a id="m07-fr-003"></a>
**M07-FR-003**（兼容别名 `M7-106`）：以两个 K 分片解释逻辑次序（长度和间隔不是实际性能值）：

```text
accept work → PARAM/A0/B0 全部写完 → accept tile0(first=1,last=0)
→ k_valid0 次 mac fire → M8 全部乘加提交 → slice_rsp0 fire
→ A1/B1 全部写完/末输入 TLAST 检查 → accept tile1(first=0,last=1)
→ k_valid1 次 mac fire → 有效结果逐个 result fire → slice_rsp1 fire
→ 输出 AXIS 若干 beat（stall 时不推进）→ 末 beat fire
→ 最早下一边沿 work_rsp fire → 本地 quiescent 成立后 M6 DONE
```

T-DATA-03 用不同 BRAM 延迟、独立 A/B 读延迟、末结果/末 AXIS stall、最后 beat 同拍 cancel 验证本表；不只检查最终数组值。

## 9. v0.3 子模块实现与指标

[M7 子模块实现设计](implementation/07_DATAFLOW_BUFFER_IMPL.md) 将本模块拆为 7 个可交接单元（M7.S01～M7.S07），给出源码目标、API/端口、状态与存储所有者、具体算法、实施顺序和逐项验收指标。它收敛首版内部实现选择，不改变本文已定义的边沿、数值和异常合同。

[M7 8×8 供数合同](implementation/M7_8X8_PROJECTION_FEED.md) 描述本节所允许的信用预取候选。它定义 A/B bank 地址、同步读及向量排空时序，用于 P4-003 输入子路径验收。

实现时同时读取[联合参数与指标入口](implementation/00_IMPLEMENTATION_INDEX.md)，按同一 profile 生成常量/接口和测试配置。功能硬约束、参数推导值与待实测门槛分别记录；未完成模型/硬件证据的数值仍为 TBD。所有子模块当前尚未实现，文档拆分不代表测试通过。

## 10. 审查补充与配置状态

| 分类 | 状态 / 可变性 | 依据、前置与影响 |
|---|---|---|
| 用户架构与职责 | Fixed；不允许内部实现改变边界 | 公共合同第12节；packet/BRAM/供数/输出重组；不决定量化或访问DDR |
| 逻辑API/协议、本文行为 | Proposed Contract；同版本profile内必须兼容 | 先生成共同header/package与负例，TBD-07冻结；不等同于实测通过 |
| 本模块参数 | B/Tile/RAM/容量TBD-04/06；串行访问Proposed参考；同work参数不变；ping-pong仅V2候选 | P1-006/P4-001/003/004；byte oracle/RAM/背压/取消；影响M3/M5/M8 |
| 内部结构/周期 | Proposed参考；选择后绑定profile；不得随运行任意改 | 53个S ID保留；替代代码必须通过同一接口/数值/异常测试 |

### 最后结果写提交与参数寿命

<a id="m07-tm-201"></a>
**M07-TM-201**：最终slice_rsp.ready仅在全部mac已发送、输入TLAST已验证、result_received==result_committed==mv*nv且无pending write时置1。result.ready由自身容量独立决定，不等待slice_rsp，从而不形成环等。若result最后握手边沿仍有RAM写延迟，继续WAIT_SLICE直到提交，再接片响应进入TX。任何fault/cancel优先，禁止把提前到达的rsp当作成功。

<a id="m07-if-201"></a>
**M07-IF-201**：PARAM加载/校验结束才形成公共param_snapshot；整个work不可修改，first_k与后续片均携带同一快照/arith_cfg_id及batch/m0/n0。每片k0/k_valid/first/last按完整静态K表验证并推进，不能因参数快照恒定而固定k0。片内A/B存储的覆盖权仅在前片rsp接收后返回LOAD；参数区、M7结果区、M8累加/结果区分别记容量与所有者。当前V1单缓冲，ping-pong为V2 Proposed，不成为本版隐含必需功能。

验证：T-DATA-03延迟最后result写提交并提前保持slice_rsp.valid，验证ready在commit前为0、result通道仍可推进，TX无早读；改变PARAM或片间origin必须拒绝，不使用旧work参数。T-DATA-01独立byte oracle验证地址/结果覆盖。

### V06-01 独立 matrix profile（v1 开发接口冻结）

M7 保持双 A panel 与每个 B panel 的合法复用，私有 C 按行主序写回。[合同与开放项](implementation/M5_M6_M7_MATRIX_JOB_V1.md)
