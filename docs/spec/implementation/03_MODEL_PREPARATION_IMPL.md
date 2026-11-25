# M3 子模块实现设计

> v0.2 · 2026-11-15 · 7 个子模块 · 未取得真实模型分析结果

导航：[实现入口](00_IMPLEMENTATION_INDEX.md) · [M3 行为规格](../03_MODEL_PREPARATION.md) · [M7 实现](07_DATAFLOW_BUFFER_IMPL.md) · [M8 实现](08_COMPUTE_ENGINE_IMPL.md) · [测试计划](../../verification/TEST_PLAN.md)

> **适用状态：Proposed 实现参考。** 公共合同/父规格定义可观察行为；本文的内部结构和空载周期只约束选择该 reference profile 的实现，不是已测性能或生产冻结。不同内部代码须通过相同接口、数值、ownership 和异常测试。参数证据及状态以父规格配置表和公共合同为准。

## 1. 离线工具链拆分

工具入口统一位于 `scripts/model_preparation/`，每一步接收显式输入 manifest 和 output-dir，非零退出码表示失败，不通过隐藏的当前工作目录猜模型。输出目录按 run/version 隔离，原模型只读。

| ID | 源码目标 / 产物 | 确切职责 | 任务 / 测试 |
|---|---|---|---|
| M3.S01 | `freeze_sources.py`；source manifest | 固定 revision、文件/许可与 hash | P1-001；T-MODEL-01 |
| M3.S02 | `inspect_graph.py`、`trace_stream.py`；inventory/shape/state trace | 从原图与实际运行得到支持范围 | P1-002；T-MODEL-01 |
| M3.S03 | `derive_numeric_contract.py`；tensor/arith contract | 数值步骤、dtype/axis、位宽与支持判定 | P1-002/005；T-MODEL-02、T-COMPUTE-01 |
| M3.S04 | `rewrite_fixed_subgraph.py`；改图及 CPU Ref | 固定边界替换并证明流式等价 | P1-005；T-MODEL-02、T-E2E-01 |
| M3.S05 | `compile_work_schedule.py`；work/segment/copy/ROM 表 | shape 到完整输出 Tile 工作表 | P1-006；T-MODEL-03 |
| M3.S06 | `reference_pack.py`；layout/Golden byte streams | 规范序列化/反序列化与元素溯源 | P1-006；T-MODEL-03、T-DATA-01 |
| M3.S07 | `validate_bundle.py`、`publish_bundle.py`；部署清单 | 联合校验、生成常量、原子发布 | P1-006；T-MODEL-01/03 |

## 2. 可实现接口和算法

<a id="m3-s01"></a>
### M3.S01 — 来源冻结

输入为显式源 URI/revision、预期文件清单及许可记录；保存 source URL、resolved commit、实际 bytes、SHA-256、external-data 引用。引用路径规范化后必须在 bundle 内，拒绝缺失/越界文件；不能仅 hash `.onnx` 而漏外部权重。准备失败留 run 日志，不修改已发布目录。

离线复跑支持从已校验的本地文件读取；下载动作属于后续 P1 执行，本轮不自动进行。每个后续工具在读输入前校验来源 hash。

<a id="m3-s02"></a>
### M3.S02 — 图清单和流式 trace

静态层输出节点稳定 ID、domain/opset、属性、输入/输出边、initializer/type/shape；保留未解析符号，不把 unknown 当 1。运行层用相互独立的 stream 跑首段、稳态、尾段、短输入、reset，逐调用记录真实 shape、状态名/次序/初值、输入输出 hash、调用次数与时间。

优化前图和固定 ORT 优化配置后的执行图分别建清单，维护节点对应关系。PC 时间只作筛选；ARM32 热点排序需要 P1-004 的实际 trace。最终有限 shape 白名单来自所有受支持路径，不只取一段稳态录音。

<a id="m3-s03"></a>
### M3.S03 — NumericContract

对选定子图按拓扑序展开明确操作列表：类型解码、zero-point 广播、乘法、K 归约、bias、缩放、round、cast。每个参数标记 constant / runtime tensor / derived 及 axis；不支持的按 K 变化 scale、非线性或浮点后处理保留在 CPU 边界，除非单独证明并实现。

计算允许输入区间、中心化乘积区间和所有中间量界限，采用无溢出宽整数参考。输出 `W_ACC_min` 与证明条件、最终输出溢出/饱和语义、精确/近似分类。动态参数的值不写死进 ROM；ROM 只冻结来源、类型、shape、范围与处理路径，实际值走 PARAM。不满足位宽证明即拒绝该 profile。

<a id="m3-s04"></a>
### M3.S04 — 固定改图与 Reference

输入为显式原节点 ID 集、按顺序排列的边界 Tensor、支持 shape 和算术合同。替换后保持所有外部使用者、图输入输出和 state 更新依赖；消除的 initializer 只有在无其他使用者时才可从改图删除。运行 ONNX 检查、类型/shape 检查及真实 ORT load。

CPU Reference 的核心放 `ps/ort_custom_op/reference_kernel.cc`，直接依据数学合同按逻辑 Tensor 计算，不复用 RTL 的分组循环作为唯一 oracle。M3 的 host 宽整数参考再与它交叉比对。原模型与 CUSTOM_REF 使用独立 state，按 chunk 比较 logits、state 和文本；一个矩阵相同不代表改图等价。

<a id="m3-s05"></a>
### M3.S05 — WorkScheduleCompiler

先显式展开 batch/broadcast/transpose 得到有限个 rank-2 实例。顺序固定为 batch→m0→n0；一个 work 覆盖有效输出矩形并完成整个 K。每片 `k0=s*KT`，实际 extent 取余量和 Tile 的较小者。M/N/K=0 或超出支持集直接拒绝，不能发空 packet。

每个 work 生成：完整身份、有效 extent、slice 列表、PARAM/A/B 段的 offset/payload/span、总输入长度、有效输出长度、输出目的地。所有段起点按 B_AXIS 对齐，非末段 span 向上对齐，末段不额外补齐；逻辑 padding、段字节 padding 分开表示。

同时生成 M5 纯字节输出 copy plan：每有效行 r，`src=r*nv*sizeof(Y)`，`dst=((m0+r)*N+n0)*sizeof(Y)`，长度 `nv*sizeof(Y)`；batch 加显式 base。驱动只执行经验证的范围 copy，不推导 ONNX shape。work 表/ROM 不包含用户指针或 DDR 地址。

<a id="m3-s06"></a>
### M3.S06 — ReferencePacker

接口 `pack(work, logical_inputs, dynamic_params) -> bytes` 和 `unpack(work, bytes, logical_output)`。A 片按 `[MT,KT]` row-major，B 按 `[KT,NT]` row-major；元素明确 endian/位型，padding 元素按量化合同、段对齐字节固定 0。半元素跨 beat 时按字节连续拼接，不能将低 TKEEP 有效字节错当元素计数。

产生独立元素地址 oracle：每个 packet offset 能追到原 tensor/坐标或 padding。解包测试从规范坐标重新计算，不简单调用同一个 packer 逆函数作为唯一证明。输出只有 mv*nv 个元素，不能发送物理 MT*NT 的尾部格子。

<a id="m3-s07"></a>
### M3.S07 — 校验与发布

schema 验证后执行：输出覆盖恰一次、K 覆盖无漏重、动态参数完整、对齐/长度/尾 TKEEP、handle-independent copy plan 范围/非重叠、DMA/BRAM/累加器容量、首版完整 job staging 内存上界检查。生成头、SV package、ROM 和测试常量后重读校验 hash。

以独立目录构造完整产物，所有检查成功才原子更新 bundle 指针/索引；原子方式按实际文件系统实现，不能用半写 manifest 暴露完成。状态保持 INGEST…REFERENCE_READY/HARDWARE_VALIDATED 的既定含义，后者需要关联真实板测证据。

## 3. 指标、容量与拒绝条件

| 子模块 | F：验收指标 | D / M：计算方法或待定值 |
|---|---|---|
| M3.S01 | 所有依赖文件可追溯且 hash 一致；原始文件改动=0 | 文件总 bytes 实读；不使用模型名称猜大小 |
| M3.S02 | 受支持路径无未解释 shape/state；所有替换节点有 trace | 节点次数、每 shape CPU 时间、峰值内存，真实值 TBD-01/05/09 |
| M3.S03 | 每算术步骤/轴有依据；合法范围无意外溢出 | `W_ACC_min` 来自区间证明；精确输出差异=0；近似容差 TBD-08 |
| M3.S04 | 外部边界和状态依赖保留；三层比较可定位误差 | 改图增量时延/CER 差异实测，不能预设收益 |
| M3.S05 | 每输出元素一次、每 K 项一次；work_id 连续 | 每 rank2 实例 `Nwork=ceil(M/MT)*ceil(N/NT)`；每 work `Ns=ceil(K/KT)` |
| M3.S06 | byte oracle/pack/unpack 一致；padding 不参与有效运算 | 每 work MAC=`mv*nv*K`；输入 packet bytes 为段 span 和；输出=`mv*nv*sizeof(Y)` |
| M3.S07 | 缺证据/不支持/TBD 的部署包发布数=0；半成品发布数=0 | bundle 生成时间/存储占用记录，初期无固定门槛 |

首版 M5 完整 job staging 下界为 `sum(aligned_input_packet_bytes) + max(rx_tile_bytes) + logical_output_bytes`，再加对齐、元数据、共享常量去重后的实际分配。总内存账本还须加入 ORT、音频、内核等；不足则拒绝该 profile 并调整 Tile/分区或另立有界按 work 打包方案，不能将超额内存需求留给运行时碰运气。

## 4. 实施顺序

S01→S02→S03→S04；S05/S06 消费已批准算术合同及 P3 的传输约束；S07 汇总产物。合成 profile 可独立测试索引/字节规则，但不将其节点、尺寸或性能填入真实模型清单。

## 规范需求与验收入口

本模块实现受以下父规格规范性需求约束；内部参考结构不能替代它们：

[M03-FR-001](../03_MODEL_PREPARATION.md#m03-fr-001)、[M03-FR-002](../03_MODEL_PREPARATION.md#m03-fr-002)、[M03-FR-003](../03_MODEL_PREPARATION.md#m03-fr-003)、[M03-IF-001](../03_MODEL_PREPARATION.md#m03-if-001)、[M03-IF-002](../03_MODEL_PREPARATION.md#m03-if-002)、[M03-IF-003](../03_MODEL_PREPARATION.md#m03-if-003)、[M03-IF-004](../03_MODEL_PREPARATION.md#m03-if-004)、[M03-IF-005](../03_MODEL_PREPARATION.md#m03-if-005)、[M03-IF-006](../03_MODEL_PREPARATION.md#m03-if-006)、[M03-IF-007](../03_MODEL_PREPARATION.md#m03-if-007)、[M03-IF-201](../03_MODEL_PREPARATION.md#m03-if-201)、[M03-NUM-001](../03_MODEL_PREPARATION.md#m03-num-001)、[M03-NUM-002](../03_MODEL_PREPARATION.md#m03-num-002)、[M03-NUM-201](../03_MODEL_PREPARATION.md#m03-num-201)、[M03-TM-001](../03_MODEL_PREPARATION.md#m03-tm-001)。

每个 S ID 到 Requirement/Test 的逐项关系见[需求追踪](../../verification/REQUIREMENTS_TRACEABILITY.md)；上下游类型和所有权以[公共合同](../00_INTERFACE_CONTRACT.md)为准。M3.S01 来源和 M3.S02 主机范围见[PC 裁判验收](../../../reports/P1-002/20261120-m3-referee/summary.md)。

### P1-005 双投影 CPU Reference 与 M8 仿真范围

| 原图节点 | A 形状 | B 形状 | Y 形状 | 累加最少位宽 |
|---|---|---|---|---:|
| `/out/MatMul_quant` | `[1,32,2432]` | `[2432,192]` | `[1,32,192]` | 28 位 |
| `/feed_forward3/out_proj/MatMul_quant` | `[32,1,640]` | `[640,192]` | `[32,1,192]` | 26 位 |

改图保留两个节点的有序边界，使用相同的 `asr.ref::FixedMatMulInteger` v1。CPU 参考仅接受表中的完整形状组合。每次调用读取本节点的标量 U8 激活零点和 S8 权重零点 0，以宽整数计算 `Y = Σₖ (A − Za) × B` 并写回 INT32。原图的量化、缩放、bias 与状态路径保持原样。双投影配置统一生成参考内核白名单和仿真工作表。[固定配置](../../../configs/model_preparation/fixed_projection_reference.json)

两个节点共享同一逻辑行映射。对于 `A[d0,d1,K]`，行号 `m=i0*d1+i1`，所有行复用同一个 `B[K,N]`，结果位置按相同索引映回原 rank-3 张量。M8 仿真在展平后使用 `batch=0`，依次遍历 `m0`、`n0`，每个 work 覆盖一个输出 Tile，并按 K 递增处理所有分片。最后一片结果和响应全部握手后，下一 work 的合法首片初始化累加器并锁存新的动态零点。

`compile_projection_work.py` 生成 `deployable=false` 的逻辑表，用于驱动 M8 的逻辑请求、操作数与结果接口。[双投影验收与复跑](../../../reports/P1-005/20261123-dual-projection/summary.md)

P1-006 的 Proposed 8×8 profile 已提供 64 位 AXIS、16 位 BTT、8 B 段对齐、64 B TX slot 对齐及 4 MiB 单 job 数据分区。给定同一份两节点数值合同与实录捕获，`publish_bundle.py` 生成字段、段表、copy plan、Golden 和同源常量，经离线验证后标为 `REFERENCE_READY`。部署 ROM 编码、provider 上板验收和运行时容量仍待确定。[8×8 数据包参考](../../../reports/P1-006/20261123-navigator-8x8-reference/summary.md)

### Schema与签核补充

S03形成完整ArithmeticRecord并校验动态参数合法域；S07将Fixed/Proposed/TBD、字段来源与冻结证据纳入manifest验证。生产包缺证据拒绝，synthetic包始终non-deployable；联合profile生成公共param_snapshot位串与work_origin，不能由M7/M8各自猜参数端口。
