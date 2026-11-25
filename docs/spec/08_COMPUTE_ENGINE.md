# M8 — Compute Engine Specification

> v0.4 · 2026-11-15 · PL 数学运算单元 · 首个真实模型子图与精确量化格式 TBD-01

导航：[总体设计](../OVERALL_DESIGN.md) · [接口契约](00_INTERFACE_CONTRACT.md) · [M3](03_MODEL_PREPARATION.md) · [M6](06_ACCELERATOR_CONTROL.md) · [M7](07_DATAFLOW_BUFFER.md) · [测试计划](../verification/TEST_PLAN.md) · [脉动阵列原型](implementation/M8_SYSTOLIC_PROTOTYPE.md)

## 工程阅读入口（统一质量结构）

| 质量项 | 本模块的明确答案 / 权威位置 |
|---|---|
| Overview & Scope | 批准数学/累加/后处理；无packet/DDR/图调度；原第1节保留 |
| Dependencies & Architecture | M7→M8→M7；M3 ArithmeticRecord；内部 6项：context、operand、fold、MAC/acc、finalize、response |
| Interface Specification | [公共类型/端口/API](00_INTERFACE_CONTRACT.md)是权威，本文既有接口/格式章节细化本模块 |
| Functional Requirements | 正文M08-FR/IF/TM/NUM/ERR编号；旧编号只作兼容别名 |
| Timing & Concurrency | 正文v0.2行为章节的FSM/事件；本次补充关闭边界分歧 |
| Memory & Dataflow | 正文布局/生命周期及[子模块实现](implementation/08_COMPUTE_ENGINE_IMPL.md)的角色/容量表 |
| Configuration & Parameters | 本文末配置状态表；状态与运行时可变性分开 |
| Performance & Resource | 原预算章节及实现指标；F为期望、D为公式、M为待测，不填假结果 |
| Verification & Acceptance | [逐项追踪](../verification/REQUIREMENTS_TRACEABILITY.md)与[测试执行合同](../verification/TEST_PLAN.md)；NOT_RUN |
| Open Issues & Risks | P1-005/006/P4-001/002；位宽证明、Golden/RTL/实现/板测；影响M3/M7；[TBD登记](../decisions/ARCHITECTURE_DECISIONS.md)不因本次修订关闭 |

## 1. 目标与范围

M8 只执行已批准子图的数学运算，与 DDR 地址、AXI DMA、ONNX 图调度、模型加载及音频无关。初始方向为 INT8 GEMM；Conv、bias/requant 融合是候选扩展，不能在真实算子分析前宣告全部支持。

<a id="m08-if-001"></a>
**M08-IF-001**（兼容别名 `M8-001`）：硬件支持集必须列出输入 signedness、位宽、shape 范围、transpose/broadcast、zero-point、scale 和输出类型。当前全部真实模型值 TBD-01。若真实图需要 uint8×int8 或浮点输出，必须实现对应语义或保持相关边界在 CPU；不能仅凭模型名 INT8 选择 signed×signed。

## 2. 数学语义与量化边界

基础矩阵乘法描述为 `A[M,K] × B[K,N] → C[M,N]`。下式仅是标量/按指定轴广播 zero-point 的参考表达，实际属性必须由 M3 证明：

```text
acc[m,n] = Σ_k (Aq[m,k] - zA[...]) * (Bq[k,n] - zB[...])
```

<a id="m08-num-001"></a>
**M08-NUM-001**（兼容别名 `M8-002`）：必须明确 `acc` 是最终整数输出还是后续缩放的中间值。仅当选定图的尺度关系允许时，才可使用：

```text
real[m,n] = acc[m,n] * sA[...] * sB[...]
Yq[m,n]   = clamp(round(real[m,n] / sY[...]) + zY[...])
```

若 scale 随 K 变化，不能直接提到求和外。bias 可以位于整数域或浮点域，必须匹配原图；不是每个 MatMul 都有 bias/requant。动态量化参数每次输入变化时应更新，并在 M00-IF-009 参数段/边界合同中定义，不能固定成初次运行的值。

整数输出的 MatMulInteger、量化输出的 QLinearMatMul、Q/DQ 包装的浮点 MatMul、ORT 融合节点可能具有不同边界。语义依据实际 domain/opset 和实现：[MatMulInteger](https://onnx.ai/onnx/operators/onnx__MatMulInteger.html)、[QLinearMatMul](https://onnx.ai/onnx/operators/onnx__QLinearMatMul.html)。不得用一个公式声称覆盖所有形式。

## 3. 位宽、舍入与溢出

<a id="m08-num-002"></a>
**M08-NUM-002**（兼容别名 `M8-003`）：减 zero-point 前必须按输入类型正确扩展；8-bit 输入减任意同类型零点可能需要 9-bit 有符号差值，不能仍按 8-bit 相乘而截断。若使用代数补偿避免宽乘法，应证明与直接中心化完全等价，并分别证明补偿项和累加器不会提前溢出。

<a id="m08-num-003"></a>
**M08-NUM-003**（兼容别名 `M8-004`）：INT32 是候选累加/输出类型，不是无条件安全保证。对允许的 K、输入范围、零点和 bias 证明：

`K_max * max_abs(A-zA) * max_abs(B-zB) + max_abs(bias_in_acc_units) ≤ 2^(Wacc-1)-1`

这是保守充分条件；也可给出更紧的区间证明。不能满足时应扩大内部位宽或限制合法配置，并在输出处精确遵循原算子溢出语义。不能把本应 wrap 的结果任意改成 saturation，也不能用宿主 C++ 有符号溢出的未定义行为作 Golden。Reference 使用足够宽的整数或显式模运算。

<a id="m08-num-004"></a>
**M08-NUM-004**（兼容别名 `M8-005`）：requant 的 multiplier、shift、舍入方向、半整数 tie、负数处理、饱和范围和顺序由 M3 冻结。某些 ONNX 量化算子要求 nearest ties-to-even；使用“加半再右移”前必须证明正负边界等价。固定点近似若改变输出，需预设容差与 CER 验证；不能自动以 ±1 LSB 判通过。

## 4. K 分片与本地接口

M7 提供已经过范围检查的配置、有效 extent/mask 和 operands；M8 不自行从内存包推断 shape。握手协议见 [M7 第 3 节](07_DATAFLOW_BUFFER.md)。端口宽度、阵列组织、pipeline latency 和 stall 实现为 TBD-06。

<a id="m08-num-005"></a>
**M08-NUM-005**（兼容别名 `M8-006`）：first_k 时初始化新的输出 Tile，所有 K 分片完成后才产出结果；bias/scale/activation 如属于 block，只能在规定位置应用一次，不能每片重复加 bias 或 requant 后再累加。尾部 mask 对无效 K 项禁止累加，对无效 M/N 项禁止输出逻辑结果。

<a id="m08-tm-001"></a>
**M08-TM-001**（兼容别名 `M8-007`）：V1 边界采用可背压通道。内部流水线可停或不可停均由 M8 保证：接收前预留运算/结果容量，空间不足时撤销 ready，已接收操作不能丢失。结果在 `result_valid && !result_ready` 时稳定；最终结果消费完成之前不能将累加器复用于另一 work。

result 仅含公共合同定义的 tag/row/col/value/last，不附错误标志；错误走独立 fault。slice_rsp 是成功片响应，末片只在所有 result 已被 M7 接收后发送，不代表 DMA 或逻辑作业完成。

## 5. 架构候选与资源预算

实现可从 MAC PE、阵列、累加器、可选后处理、结果寄存器拆分，但本阶段不冻结 RTL 文件名或具体阵列形状。原总体设计的 4×4/8×8、100 MHz 是探索点，**实际阵列、目标时钟、综合/实现 Fmax、DSP/LUT/FF/BRAM 和功耗全部 TBD-06/10**。

理想并行度为 P 个有效 MAC/cycle 时，忽略存储与尾部的计算下界为 `ceil(M*N*K/P)` cycles；该式不是实际延迟。实测需要加加载、pipeline fill/drain、K 分片调度、边界浪费和 stall。不能假设一个 DSP48E1 必然承载任意数量的 INT8 MAC，需验证实际乘法/打包结构。

资源预算必须与 M1、DMA、互联、M6/M7 共同分配，不能把 XC7Z020 全部 DSP/BRAM 都交给 M8。使用的器件 part、速度等级、工具版本、约束和 report 必须保存。

## 6. 错误、复位与演进

非法配置在执行前拒绝；内部协议错、非法 extent、未支持量化模式向 M7/M6 报错。数值溢出若是原算子允许的语义应照合同处理，否则视为违反已证明范围，不可静默截断。

<a id="m08-err-001"></a>
**M08-ERR-001**（兼容别名 `M8-008`）：内部同步 cancel/reset 清或使全部 partial sum、pipeline valid、结果 valid 和首片标志失效；不得产生旧 work completion。不可立即清除的物理运算必须带 generation 标识并在 quiescent 前完全退出。硬件状态复位后仍需 M5 完成外部 DMA 停机才能重用 Buffer。

Conv 仅在 M3 证明热点收益及数据展开/额外搬运成本后立新 block/version；bias/requant/激活融合逐项增加 Golden 与全模型回归，不能只验证孤立随机矩阵。

## 7. 验证、交付与开放项

[T-COMPUTE-01/02](../verification/TEST_PLAN.md) 覆盖真实模型向量、随机矩阵、正负极值、非零 zero-point、signed/unsigned、K 长累加、多个 K 分片、tail mask、bias 一次性、tie 舍入、饱和/溢出、随机 stall 与 reset。未支持类型必须拒绝而非给出近似结果。

整数精确模式要求逐元素相同；浮点/近似模式使用预先确定的误差限（TBD-08）并继续检验模型 logits/state/text/CER。数学 Reference 与 RTL 不应共用同一份容易复制错误的实现逻辑。

交付为算子支持矩阵、量化推导、位宽证明、配置/端口合同、独立 Golden、RTL 测试结果、综合/实现资源时序报告及板级比对。TBD-01/06/08/10 的关闭证据见 [ADR](../decisions/ARCHITECTURE_DECISIONS.md)。

## 8. v0.2 逐事务数学执行规则

### 8.1 请求与累加上下文

<a id="m08-tm-002"></a>
**M08-TM-002**（兼容别名 `M8-101`）：M8 接口完全采用 M00-IF-014。一次 tile_req 是一个 K 分片；同一输出 Tile 的所有片共享一个累加上下文。IDLE 仅接受 first_k=1、slice_id=0；中间片仅接受前片 response 已握手、相同 tag/arith_cfg/m_valid/n_valid、slice_id 递增、first_k=0。任一不符置 fault，不把非法请求当新 Tile。

`1<=m_valid<=Mt, 1<=n_valid<=Nt, 1<=k_valid<=Kt`。V1 不接受 K=0/空 Tile；M3 留 CPU 或生成已验证的其他路径。第一片被接受后累加器初始化，初始化完成前 mac.ready=0。静态和本次动态量化参数在 first_k 锁存完整快照，后片不得重新采样配置总线。quiescent 在无上下文的 IDLE 或已完全取消/排空状态为 1；BETWEEN 保留未完成累加上下文时为 0。

每次合法 tile_req fire 都将该片的 accepted、committed、q_next 清零；仅 first_k 清累加上下文/本 work 输出索引，非首片保留 acc。新片不得继承上一片的 k_valid 计数。结果索引在最后一片进入 OUTPUT 前置零，只随 result fire 前进。

### 8.2 一次 MAC 握手的精确含义

<a id="m08-num-006"></a>
**M08-NUM-006**（兼容别名 `M8-102`）：mac fire 的 q 必须等于本片已接收计数 q_next。从原始位型按 profile 的 signedness 解码整数，足够位宽减 zero-point，再对每个 `m<m_valid,n<n_valid` 执行一次逻辑更新：

```text
product[m,n,q] = (decode(A[m]) - zA[m,...]) * (decode(B[n]) - zB[...,n])
acc[m,n]      = exact_accumulate(acc[m,n], product[m,n,q])
```

无效 M/N lane 不更新；每片仅接收 k_valid 个真实 K 位置，packet 的 K padding 不送入 mac。一个向量 fire 是全部有效外积元素的一次逻辑接收，物理实现可串行/折叠；M8 必须跟踪 accepted 与 committed，不能把“最后输入接收”当作“最后乘积已写回”。

对同一 acc 的更新按全局 K 增序生效。若更改结合次序或补偿形式，必须证明在已冻结整数/溢出规则下等价；浮点路径不能借整数结合律假定 bit-exact。内部寄存器更新只依当前有效运算，不因 mac.valid 在 stall 多拍而重复累加。

### 8.3 数学操作顺序

<a id="m08-num-007"></a>
**M08-NUM-007**（兼容别名 `M8-103`）：每个 arith_cfg 必须给出有序运算列表：decode → zero-point 修正 → 乘法 → 累加语义 → 可选 bias → 可选 scale/requant → 输出转换。没有该列表的 profile 不支持。bias、舍入、饱和只能在列表指定位置执行，且完整 K 归约结束后每个有效输出一次；非末片不得先舍入/饱和再把结果当部分和。

若列表声明 `round_nearest_even`，Reference 必须以符号无关方法定义 tie：取精确待舍入数 x 的 `a=floor(x), f=x-a`；f<1/2 取 a，f>1/2 取 a+1，f=1/2 取其中偶数。由此 -1.5→-2、-2.5→-2、1.5→2、2.5→2。此例只定义已选 rounding 模式，不替真实模型选择该模式。multiplier/shift 近似及其误差属于 TBD-01/08，不能默认 ±1 LSB。

### 8.4 FSM 与 response 条件

<a id="m08-tm-003"></a>
**M08-TM-003**（兼容别名 `M8-104`）：

| 状态 | 通道行为 | 转移条件 |
|---|---|---|
| IDLE / BETWEEN | tile_req.ready=1，无 result valid | 合法 tile_req fire → INIT（首片）或 ACCEPT（后片） |
| INIT | 清/初始化当前 Tile；mac.ready=0 | 初始化完成 → ACCEPT |
| ACCEPT | mac.ready 由内部容量决定；按 q 接收 | 接收计数达到 k_valid → DRAIN |
| DRAIN | mac.ready=0；等待所有已接收运算提交 | 非末片且 committed=k_valid → RESP；末片 → FINALIZE |
| FINALIZE | 按算术列表后处理并存结果 | 所有有效输出完成 → OUTPUT |
| OUTPUT | result.valid；row-major；stall 保持 | 最后 result fire → RESP |
| RESP | slice_rsp.valid=1；payload 保持；tile_req.ready=0 | rsp fire → BETWEEN（非末片）或 IDLE（末片） |
| CANCELLED / FAULT | 取消内部待处理通道，运算失效/排空；fault 立即可见 | 完全排空 → quiescent=1，等待协调 reset |

slice_rsp 最早在完成所依赖事件的 post 呈现，下一边沿才可握手；result 与最后 slice_rsp 不可同边沿一起被接受。下一片不能在上一 response 握手同边沿被接受。

### 8.5 结果顺序与取消

<a id="m08-tm-004"></a>
**M08-TM-004**（兼容别名 `M8-105`）：输出 r 从 0 开始，row/col 同 M07-TM-005，last 仅在最后有效元素置位。result fire 才增加 r；result 不携带 M/N padding。非末片无任何 result。cancel 与最后 mac/result/rsp 同拍时，内部 cancel 优先，无正常响应；不能在新 work 中观察旧结果或旧部分和。

<a id="m08-fr-001"></a>
**M08-FR-001**（兼容别名 `M8-106`）：T-COMPUTE-03 必须同时检查 accepted/committed 事件账本、每个 acc 更新次数、片间状态与 result 时序。示例测试覆盖：mac valid 连续高但 ready 低、最后 MAC 尚未提交、非末片长期等待下一片、result 最后元素 stall、后片 tag/配置变化、cancel 与末 response 同拍、复位后首片。内部周期可以随实现变化，事件数量/顺序必须恒定。

## 9. v0.3 子模块实现与指标

[M8 子模块实现设计](implementation/08_COMPUTE_ENGINE_IMPL.md) 将本模块拆为 6 个可交接单元（M8.S01～M8.S06），给出源码目标、API/端口、状态与存储所有者、具体算法、实施顺序和逐项验收指标。它收敛首版内部实现选择，不改变本文已定义的边沿、数值和异常合同。

实现时同时读取[联合参数与指标入口](implementation/00_IMPLEMENTATION_INDEX.md)，按同一 profile 生成常量/接口和测试配置。功能硬约束、参数推导值与待实测门槛分别记录；未完成模型/硬件证据的数值仍为 TBD。所有子模块当前尚未实现，文档拆分不代表测试通过。

## 10. 审查补充与配置状态

| 分类 | 状态 / 可变性 | 依据、前置与影响 |
|---|---|---|
| 用户架构与职责 | Fixed；不允许内部实现改变边界 | 公共合同第12节；批准数学/累加/后处理；无packet/DDR/图调度 |
| 逻辑API/协议、本文行为 | Proposed Contract；同版本profile内必须兼容 | 先生成共同header/package与负例，TBD-07冻结；不等同于实测通过 |
| 本模块参数 | dtype/axis/round/位宽TBD-01；P/latency/clock/resource TBD-06；折叠为Proposed参考 | P1-005/006/P4-001/002；位宽证明、Golden/RTL/实现/板测；影响M3/M7 |
| 内部结构/周期 | Proposed参考；选择后绑定profile；不得随运行任意改 | 53个S ID保留；替代代码必须通过同一接口/数值/异常测试 |

### 实际数值合同与配置快照

<a id="m08-num-201"></a>
**M08-NUM-201**：实现支持集合是已签核ArithmeticRecord的有限集合，必须逐项匹配domain/opset、dtype/axis、零点、累加/round/cast步骤和容差类别。无证据的模式返回UNSUPPORTED，不用signed8×signed8加法器冒充全部INT8。精确整数路径以独立宽整数/显式模运算Golden逐元素一致；浮点/近似路径先冻结容差和全模型比较规则，不事后允许±1来放过错误。

<a id="m08-if-201"></a>
**M08-IF-201**：M8 first_k接收公共param_snapshot和work_origin，锁本work完整动态参数；其后不读M7内部RAM或可变配置总线。按全局batch/m0/n0/k0+q解析已批准axis；后片快照、arith身份、m_valid/n_valid、batch/m0/n0须一致，否则fault。k0按先前片k_valid累计推进，k_valid允许尾片变小；二者不是必须整work保持的字段。M7负责对静态表核验完整K、first/last与片数，M8核验收到的片连续性及每片计数。PARAM_BITS及axis存储不足必须在构建/配置阶段拒绝。内部折叠/流水延迟只来自所用profile，不改变外部接受/提交/结果数量与顺序。

验证：T-COMPUTE-01/03覆盖非零/动态零点、全局轴索引、负tie、范围边界、取消和片间参数变化；T-MODEL-03验证profile缺失或未知mode在DMA前拒绝。当前真实算子/量化仍TBD-01，不能把合成输入PASS记为该模型支持。
