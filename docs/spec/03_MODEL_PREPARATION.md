# M3 — Model Preparation Specification

> v0.4 · 2026-11-15 · PC 离线阶段 · 尚未下载/分析真实 ONNX 或生成部署包

导航：[总体设计](../OVERALL_DESIGN.md) · [公共接口](00_INTERFACE_CONTRACT.md) · [测试计划](../verification/TEST_PLAN.md) · [决策与 TBD](../decisions/ARCHITECTURE_DECISIONS.md)

## 工程阅读入口（统一质量结构）

| 质量项 | 本模块的明确答案 / 权威位置 |
|---|---|
| Overview & Scope | 固定模型离线分析/改图/pack；不实现通用编译器；原第1节保留 |
| Dependencies & Architecture | 原始ONNX→M3→M4/M5/M6/M7/M8；内部 7项：来源、图trace、数值、改图Ref、work、pack、validator |
| Interface Specification | [公共类型/端口/API](00_INTERFACE_CONTRACT.md)是权威，本文既有接口/格式章节细化本模块 |
| Functional Requirements | 正文M03-FR/IF/TM/NUM/ERR编号；旧编号只作兼容别名 |
| Timing & Concurrency | 正文v0.2行为章节的FSM/事件；本次补充关闭边界分歧 |
| Memory & Dataflow | 正文布局/生命周期及[子模块实现](implementation/03_MODEL_PREPARATION_IMPL.md)的角色/容量表 |
| Configuration & Parameters | 本文末配置状态表；状态与运行时可变性分开 |
| Performance & Resource | 原预算章节及实现指标；F为期望、D为公式、M为待测，不填假结果 |
| Verification & Acceptance | [逐项追踪](../verification/REQUIREMENTS_TRACEABILITY.md)与[测试执行合同](../verification/TEST_PLAN.md)；NOT_RUN |
| Open Issues & Risks | P1-001/002/005/006；真实模型和跨chunk Golden；阻塞真实M4/M7/M8部署；[TBD登记](../decisions/ARCHITECTURE_DECISIONS.md)不因本次修订关闭 |

## 1. 目标与范围

M3 将固定版本 Zipformer Small CTC INT8 转化为可验证的 CPU 原模型、带固定 Custom Op 的模型、权重布局、静态工作表及 Golden 数据。M3 决定子图边界，M4 只执行已决定的路径；不构建自动编译器或运行时图分区器。

PC 原模型来自 [2025-04-01 模型发行包](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01.tar.bz2)。固定 revision、文件大小和 SHA-256 见[来源锁](../../configs/model_preparation/fixed_source.json)。TBD-01 的上板执行、候选子图、部署布局和目标机内存仍需对应证据。磁盘文件大小与运行内存分别记录。

## 2. 输入与产物

| 输入 | 必须记录 |
|---|---|
| 原始模型及外部权重 | 来源、固定 commit/revision、SHA-256、许可证、文件相对路径 |
| tokens / 配置 | 文件 hash、blank token、采样率、特征参数、状态初值与 chunk 规则 |
| 工具环境 | Python、ONNX、ORT、sherpa、图优化配置、平台与执行 Provider |
| 校验语料 | 清单 hash、文本标准化版本、PCM 格式、随机种子、边界样例 |
| 目标硬件约束 | DMA 传输上限、stream width、BRAM 可用预算、布局/ABI 版本；未测值标 TBD |

下列目录和名称是 M3 各阶段的产物入口。原模型实际文件以来源清单为准，PC 分析产物按独立 run 记录，部署产物随联合 profile 生成：

```text
model/original/                 原始文件，只读保留
model/prepared/                 改图模型与匹配的 tokens/config
model/metadata/model_manifest.json
model/metadata/operator_inventory.json
model/metadata/tensor_contracts.json
model/metadata/block_config.json
model/metadata/weight_layout.json
model/metadata/work_schedule.json
model/golden/                   输入、原输出、改图输出、比较结果
```

<a id="m03-if-001"></a>
**M03-IF-001**（兼容别名 `M3-001`）：manifest 每个必填值必须具有数据来源；部署构建不得接受 `TBD`、缺失 hash、未支持 dtype 或未封闭的动态维度。schema version 的具体编码在 TBD-07 冻结。

## 3. 分析与固定流程

1. 固定下载版本并校验文件，不覆盖原文件；读取 opset、IR version、external data、metadata、graph input/output、initializer。
2. 导出原图和固定 ORT 优化等级下的实际执行图。统计每个节点的 domain/opset、shape、dtype、调用次数；区分图中节点与 ORT 融合节点。
3. 跑完整流式语料，记录首 chunk、稳态 chunk、尾 chunk、状态更新。静态 shape inference 不足时采集运行时 shape trace。
4. PC profiling 用于初筛；最终价值排序依赖 ARM32 的 CPU 时间、调用次数、搬运字节和全路径开销。未完成板上数据不得宣称热点已验证。
5. 选择一个真实可替换 GEMM/MatMul 子图；证明 rank/broadcast/transpose/bias/量化边界，估算新增拷贝和 DDR 流量。找不到兼容节点时保留 CPU，记录原因。
6. 生成具有 CPU Reference 实现的 Custom Op，先验证改图等价，再生成硬件打包、work 表和 Golden。
7. CPU Reference、RTL/板卡数据对齐后，才将该部署包标为硬件可用。后续融合重新执行以上验证。

<a id="m03-fr-001"></a>
**M03-FR-001**（兼容别名 `M3-002`）：优先复用已量化模型，不默认重新量化。若必须再量化，应另立 ADR，固定校准集及其 hash，将量化误差与硬件替换误差分开评估。

## 4. 子图合同与量化要求

<a id="m03-if-002"></a>
**M03-IF-002**（兼容别名 `M3-003`）：每个 block 条目必须包含原节点集合和有序边界、Custom Op domain/name/version、输入输出名称/shape/dtype、量化常量或动态来源、权重排列、shape 白名单、work 数量、最大工作集和 CPU Reference 版本。

激活类型从实际模型的原节点与运行 trace 确认，可能包含动态激活量化、uint8×int8、Q/DQ、整数 MatMul、float scale、ORT contrib/fused op。P1-005 确认 `/out/MatMul_quant` 与 `/feed_forward3/out_proj/MatMul_quant` 为 uint8 激活 × int8 权重、int32 输出。两个节点从各自的原节点读取标量动态激活零点，权重零点为标量 0。其余候选与部署工作集仍属 TBD-01。[输出投影合同](../../reports/P1-005/20261123-dual-projection/contracts/out.json) · [FFN 投影合同](../../reports/P1-005/20261123-dual-projection/contracts/ffn3.json)

<a id="m03-num-001"></a>
**M03-NUM-001**（兼容别名 `M3-004`）：对每个边界给出从原图到硬件数学表达的推导，明确 zero-point 修正、动态 scale、axis 和广播、bias 单位、累加宽度、输出 dtype、rounding/saturation。整数精确路径逐元素完全一致；浮点或定点近似的容差必须预先声明并经 CER 验证，不可看结果后放宽。

参考算子语义应按**模型实际 opset**查询：[MatMulInteger](https://onnx.ai/onnx/operators/onnx__MatMulInteger.html)、[QLinearMatMul](https://onnx.ai/onnx/operators/onnx__QLinearMatMul.html)。二者不能混同；也不能将某一版本的规则无条件套到融合节点。

## 5. 静态 Shape、Tile 与布局

<a id="m03-if-003"></a>
**M03-IF-003**（兼容别名 `M3-005`）：`shape_id` 只能选择离线确认的维度组合，动态输入需映射到有限白名单及已验证 padding。未支持 shape 在 DMA 前拒绝；不允许静默截断上下文、状态或时间维。

<a id="m03-if-004"></a>
**M03-IF-004**（兼容别名 `M3-006`）：`work_schedule` 对每个 work 定义输出坐标/有效范围、K 分片顺序、各输入段元素/字节数、padding、输出字节数、zero-point/scale 来源、权重偏移和 pack/unpack 规则。一个输出元素的 K 归约必须完整在同一 work 内完成；不把部分和当作最终输出。

M3 的参考 packer 与 M7 测试解包器应独立校验。除数值外必须证明每个逻辑元素的来源、位置、访问次数和边界 mask，覆盖非 Tile 整数倍尺寸。表内容还须满足 M5 DMA 长度/对齐、staging 容量和 M7 BRAM 预算；否则禁止出包。

<a id="m03-if-005"></a>
**M03-IF-005**（兼容别名 `M3-007`）：可配置硬件 build/config ID 必须唯一映射完整静态表 hash；ID 编码/宽度 TBD-07。软件启动既检查全量 hash，也检查硬件可读 ID。不得仅凭 block_id 相同认为两个部署版本兼容。

## 6. Streaming 与改图等价

原图 PC 参考在 `N=1` 下使用 `float32[1,77,80]` 特征、64 帧步进、74 个按原始 I/O 名称配对的状态。`new_processed_lens` 每个执行窗口增加 32。执行条件以固定原图、sherpa 特征帧和实际流式 trace 为准。M3 的跨块状态记录覆盖首/中/尾、静音、短输入、EOF、reset 和上游中断后重建流；部署支持形状及跨平台状态验证由 TBD-01 继续关闭。[PC 配置与输入](../../reports/P1-002/20261118-pc-asr-final/summary.md)

<a id="m03-fr-002"></a>
**M03-FR-002**（兼容别名 `M3-008`）：改图必须保留原输入输出边界及状态更新依赖；若被替换区域含状态输出，须一并纳入 Golden。原模型 → 改图 CPU Reference → 改图 PL 三层比较，分别定位图转换误差与硬件误差。

## 7. 错误、版本与可复现性

不支持节点/属性、形状不闭合、量化证据不全、文件 hash 不匹配、输出缺失、模型检查失败，都导致准备流程失败并保留诊断，不生成“可部署”标记。量化转换和权重重排必须可追溯到原张量；许可文件与补丁随版本清单记录。

生成脚本应确定性输出；相同输入、配置及工具版本产生相同 manifest/权重 hash。随机 Golden 保存种子。原始模型不可被 graph optimizer 原地覆盖。

## 8. 预算、验收与开放项

| 项目 | 当前状态 | 关闭证据 |
|---|---|---|
| 实际算子、shape、state、量化格式、MAC 数 | TBD-01 | graph inventory、trace、量化推导 |
| 首个 PL block、Tile/packet 工作集 | TBD-01/06 | ARM32 profiling、pack round-trip、容量证明 |
| 模型文件大小、常驻权重和 peak working set | TBD-01/05 | 文件清单、运行内存测量 |
| 数值/CER 容差、语料与规范化 | TBD-08 | 预先固定测试配置及结果 |

验收对应 [T-MODEL-01/02、T-COMPUTE-01、T-E2E-01](../verification/TEST_PLAN.md)。产物齐全且通过改图 CPU Reference 对比后，才允许冻结 M7/M8 数据格式；该门槛不要求先证明性能收益。性能选型采用 [全路径 Benchmark](../verification/PERFORMANCE_BENCHMARK.md)。

## 9. v0.2 准备流程、索引和产物不变量

### 9.1 准备阶段与原子发布

<a id="m03-fr-003"></a>
**M03-FR-003**（兼容别名 `M3-101`）：准备程序按 `INGEST → ANALYZE → SELECT → REWRITE_REF → PACK_VERIFY → REFERENCE_READY → HARDWARE_VALIDATED` 推进。每一步先校验上步版本/hash；失败不推进状态。REFERENCE_READY 只表示数学/布局参考可用，HARDWARE_VALIDATED 还必须绑定真实 driver/bitstream 和板测证据。不得因为文件名包含 `prepared` 就推断状态。

产物先生成到本次 run 的临时目录，完成全量校验后才发布 manifest/完成标记；失败包没有可部署标记，不覆盖上一已验证包。消费者读取一次不可变 manifest 快照；包内任何文件变化使校验失败，不边运行边重新加载同名权重。

### 9.2 规范化数学与 work 顺序

<a id="m03-num-002"></a>
**M03-NUM-002**（兼容别名 `M3-102`）：先将选定原图边界证明为有限的 rank-2 GEMM 实例集合，batch/broadcast/transpose 的展开映射必须显式保存；不能让 M7/M8 运行时猜这些语义。对一个实例 A[M,K]、B[K,N]，M/N/K 为正：

```text
work_id = 0
for batch_instance in declared_order:
  for m0 in range(0, M, Mt):
    for n0 in range(0, N, Nt):
      current_work_id = work_id
      mv=min(Mt,M-m0); nv=min(Nt,N-n0)
      for s in range(ceil_div(K,Kt)):
        k0=s*Kt; kv=min(Kt,K-k0)
        A_s[m,q] = A[m0+m,k0+q]     # m<mv且q<kv
        B_s[q,n] = B[k0+q,n0+n]     # q<kv且n<nv
      emit_work(current_work_id)
      work_id += 1
```

上例的 work_id 意为按迭代顺序编号 0..work_count-1，不由运行时重新排序。`first_k=(s==0)`、`last_k=(s==slice_count-1)`；K padding 不送 MAC。输出逻辑元素 `C[m0+m,n0+n]` 必须恰由一个 work/一个 result 写入，无遗漏、无重叠。K=0 或未知维度不在 V1 支持集。

### 9.3 Pack 表的字节级规则

<a id="m03-if-006"></a>
**M03-IF-006**（兼容别名 `M3-103`）：V1 layout 将 PARAM（若有）及每片 A_s、B_s 按上述顺序串接。每段记录 `role,slice_id,byte_offset,payload_bytes,storage_bytes,element_dtype,physical_dims,valid_dims,pad_rule`。元素小端、row-major；A_s physical_dims=[Mt,Kt]，B_s=[Kt,Nt]。PARAM 内每个字段必须有名称、类型、计数、byte offset、静态/动态来源及合法范围。

令 B=AXIS 每 beat 字节数。第一段 offset=0；除末段外 `storage_bytes=ceil_div(payload_bytes,B)*B`，下一段 offset 为前段 offset+storage_bytes；末段 storage_bytes=payload_bytes。段间 byte padding 为 0，参与 DMA 字节计数、永不参与数学运算。不存在的 PARAM 不占长度。一个 beat 不跨段，但元素可能跨 beat，接收器须保留部分元素。

数组内无效 m/n/k 元素用 pad_rule 生成：能定义量化零值时使用对应 zero-point；不存在对应轴参数的无效 lane 可填 0 且必须 mask。实际参与运算只取 mv/nv/kv 范围，pad 规则不能成为偷减 K 或忽略非零零点的借口。

`input_bytes = sum(segment.storage_bytes)`；`output_bytes = mv*nv*sizeof(output_dtype)`，输出无 M/N padding。末 beat `TKEEP=(1<<remaining_bytes)-1`，满 beat 全 1；只有 packet 末 beat TLAST=1，段边界不置 TLAST。所有乘积/加法做溢出检查，长度还需满足实际 DMA 和 staging 上限。

### 9.4 Manifest 的强制字段与跨表检查

<a id="m03-if-007"></a>
**M03-IF-007**（兼容别名 `M3-104`）：下表是逻辑 schema，不是可将 TBD 直接打包的示例：

| 记录 | 必需内容 | 必须拒绝 |
|---|---|---|
| model | 文件/revision/hash、opset、tokens、feature/state/decoder 配置 | 缺失/不匹配来源、外部权重文件未列入 |
| tensor | ordered role/name、dtype/rank/dims/byte strides、量化来源 | 不支持类型、未封闭动态维度、尺寸计算溢出 |
| arith_cfg | 按顺序的运算列表、axis/broadcast、acc 范围、round/saturate/overflow、输出类型 | 缺省假定 signedness、未知 bias 单位或动态量化来源 |
| work | 完整身份、batch/m0/n0、mv/nv、slice_count、Mt/Nt/Kt、每段及期望字节 | 交叠输出、漏 K、非连续 slice_id、段长度/对齐矛盾 |
| hardware_profile | ABI/build/config/layout ID、B、容量/读延迟、可用模型/shape 白名单 | 与消费方不匹配、未有来源的数值 |
| evidence | Reference/pack/板测状态、配置/hash、测试记录路径 | 未运行测试被标 PASS、REFERENCE_READY 被当硬件可用 |

独立 validator 不依赖 RTL 计算结果：校验整个输出覆盖、每个 K 索引恰一次、pack→unpack→原张量映射、对称/非对称与尾部 pad、所有计数字节、同 hash 同产物。工作表改变需要新 config ID，不能只覆盖 JSON 保持旧 ID。

### 9.5 流式参考顺序与验收

<a id="m03-tm-001"></a>
**M03-TM-001**（兼容别名 `M3-105`）：Golden 文件至少记录每步 `(stream_id, chunk_seq, input_state_hash, input_tensor_hash, output_tensor_hash, next_state_hash)`。原图和改图 CPU Reference 使用独立且相同初态的 stream，按相同音频序列驱动；每步比较成功才接受对应 next_state，不能把一方输出状态喂给另一方从而掩盖累积误差。

T-MODEL-03 验证 schema 负例、输出完整覆盖、空/非法 shape 拒绝、非整 Tile 的 byte dump、动态量化参数变化、改变 work 顺序/段 offset/hash 后拒绝，以及准备中断不发布半成品。真实模型数值仍为 TBD-01，公式不构成已经分析过模型的证据。

## 10. v0.3 子模块实现与指标

[M3 子模块实现设计](implementation/03_MODEL_PREPARATION_IMPL.md) 将本模块拆为 7 个可交接单元（M3.S01～M3.S07），给出源码目标、API/端口、状态与存储所有者、具体算法、实施顺序和逐项验收指标。它收敛首版内部实现选择，不改变本文已定义的边沿、数值和异常合同。

实现时同时读取[联合参数与指标入口](implementation/00_IMPLEMENTATION_INDEX.md)，按同一 profile 生成常量/接口和测试配置。M3.S01 的来源已校验。M3.S02 的 PC 原图、实际特征窗、状态与优化图由 P1-002 交付。候选数值合同、改写、pack、work 与部署校验随 P1-004/005/006 的证据推进。[来源验收](../../reports/P1-001/20261118-model-source/summary.md)

## 11. 审查补充与配置状态

| 分类 | 状态 / 可变性 | 依据、前置与影响 |
|---|---|---|
| 用户架构与职责 | Fixed；不允许内部实现改变边界 | 公共合同第12节；固定模型离线分析/改图/pack；不实现通用编译器 |
| 逻辑API/协议、本文行为 | Proposed Contract；同版本profile内必须兼容 | 先生成共同header/package与负例，TBD-07冻结；不等同于实测通过 |
| 本模块参数 | 原模型 revision 已固定，PC profile 的 shape 和状态已观测；部署 shape 白名单、候选算术与 Tensor 合同为 TBD-01；layout/schema/ABI 待 TBD-07 | P1-001/002/005/006；原图和改图 Golden；阻塞真实 M4/M7/M8 部署 |
| 内部结构/周期 | Proposed参考；选择后绑定profile；不得随运行任意改 | 53个S ID保留；替代代码必须通过同一接口/数值/异常测试 |

### 数值与部署合同签核

<a id="m03-num-201"></a>
**M03-NUM-201**：每个支持 block 的 ArithmeticRecord 必须包含原domain/opset/node集合、完整操作顺序、每步输入/中间/输出dtype、精确round/overflow/saturation、scale/zero-point的axis与广播、动态参数合法域和来源、bias单位、全局坐标映射、acc范围证明及Golden hash。浮点scale必须有限且为正；zero-point必须在声明dtype域；其他范围按真实算子属性。未经证明不能把按K变化scale提出求和，不能使用名称INT8推导signedness或安全W_ACC。

<a id="m03-if-201"></a>
**M03-IF-201**：manifest 的逻辑schema、implementation_profile与生成C/SV常量必须经过同一validator。每个部署必填字段附来源和冻结证据；Proposed参数不得自动转成Fixed。未知Tensor stride、动态shape、PARAM布局、arith模式或位宽证明缺失时，生成器拒绝生产包，允许另行输出明确non-deployable的synthetic包。原图、改图Ref、RTL和板级证据分别记录，不能通过同一脚本标签冒用下一层PASS。

验证：T-MODEL-01/03 与 T-COMPUTE-01 用参数缺失、错误axis、NaN/Inf/nonpositive scale、zero-point越界、未知opset/mode、未证明累加范围作负例；提交/DMA次数必须为0。实际模型支持清单当前TBD-01，未产生真实ArithmeticRecord。

### V06-01 独立 matrix profile（v1 开发接口冻结）

M3 在模型加载前绑定固定双节点的 raw B 与 panel-major hash，并保持 A 的原始量化。[合同与开放项](implementation/M5_M6_M7_MATRIX_JOB_V1.md)
