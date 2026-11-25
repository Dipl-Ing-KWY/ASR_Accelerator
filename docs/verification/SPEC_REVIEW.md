# Specification Behavior Review

> 本文保留前几轮审查历史及其当时统计；当前全面审查结论以[SPEC_REVIEW_REPORT](SPEC_REVIEW_REPORT.md)为准。

> v0.3 · 2026-11-15 · 审查范围：九份模块/公共规格、九份子模块实现文档与配套测试、ADR、开发计划  
> 结论：行为合同已明确，可开展基于已知参数的协议/参考实现；真实模型专用实现与部署仍受 TBD 门槛约束。没有执行模型、RTL 或板级验收。

导航：[公共接口](../spec/00_INTERFACE_CONTRACT.md) · [测试计划](TEST_PLAN.md) · [开发计划](../AGENT_DEVELOPMENT_PLAN.md) · [ADR](../decisions/ARCHITECTURE_DECISIONS.md)

## 1. 已保留的架构事实

领航者 XC7Z020 / 1 GB DDR3 / ES8388 I²S、ARM32 Linux、双核 A9 多线程、固定 Zipformer Small CTC INT8、sherpa/ORT Custom Op、GP 控制/HP DMA、coherent staging 和固定子图均未改变。根目录历史总体设计保持原样。

## 2. 已消除的实现歧义

| 原歧义 / 风险 | v0.2 规范结果 | 对应验证 |
|---|---|---|
| “收到 start”究竟是 AW、W、B 还是寄存器写时 | AW/W 独立保存，一次 write_commit 生效；B stall 不重复启动 | T-CTRL-03 |
| done、error、abort 同拍由实现任意决定 | pre 状态判定，reset>error>cancel>done；响应已握手则作废而非要求重送 | T-CONTRACT-01、T-CTRL-03 |
| ABORT 立即拉低 VALID 会破坏 AXIS | 外部 pending beat 保持直到握手/协调 reset；内部同步 cancel 单独定义 | T-DATA-03、T-CONTRACT-01 |
| PL 需要先排空才报错，驱动却等报错才停 DMA | fault/ERROR 立即可见，busy 可保持；quiescent 后才终态，M5 协调终止 | T-DMA-04、T-CTRL-03 |
| M7/M8 可选择不同接口造成 A/B 错位或相互等 | 配对 mac 通道，片响应和最终结果分开；等响应期间继续接结果 | T-DATA-03、T-COMPUTE-03 |
| BRAM 当作组合读取/同址读写模式未声明 | 读延迟参数化，读向量成对就绪后才能 valid，单缓冲阶段隔离 | T-DATA-03 |
| 每个 K 分片重复 bias/requant | 非末片仅累加，全部提交后最后一片后处理一次 | T-COMPUTE-03 |
| Packer 与 RTL 各自理解 layout/tail | work/段/byte offset 公式、A/B row-major、有效输出覆盖及 mask | T-MODEL-03 |
| I²S slot 边界、最后 bit/最后样本的 off-by-one | e0/msb_delay/W 定义，W 位收齐提交，period 按成功握手计数 | T-AUDIO-04 |
| 音频缺口时保留哪些旧块由线程随机决定 | 旧 epoch 未消费块全部失效，RESET 独立通道、ACK 后重启 | T-PRE-03、T-RUNTIME-03 |
| 等待超时后立即释放导致旧 DMA 写入 | WAIT_EXPIRED 非终态；执行期限/取消先恢复，无法停机则隔离 | T-DMA-04 |
| 回调早于初始化、terminate 后又 issue | 先安装事件/引用，恢复先封闭编程；终态发布前再裁决取消/期限 | T-DMA-04 |
| sherpa state/endpoint reset 的未证实假设 | 单 stream owner，错误销毁流，generation 抑制旧结果，默认不自动 endpoint reset | T-RUNTIME-03 |

## 3. 剩余开放项及允许推进的范围

| 仍未确认 | 阻塞的具体输出 | 可先做的工作 |
|---|---|---|
| 实际 ONNX shape/state/量化与算子边界，TBD-01 | 宣称适配该模型的固定计算/pack 配置 | 真实模型分析、规范 validator、明确标识的合成协议模型 |
| ARM32 库版本/注册点，TBD-02 | 正式运行时部署及 sherpa adapter API 签核 | 构建/最小 Custom Op PoC、独立生命周期 mock |
| MIC/I²S 时钟/slot/W，TBD-03 | 真实采集 profile 和引脚/时序约束 | 参数化接收器/packetizer BFM、资料核对 |
| DMA/provider/复位/可接收保证，TBD-04 | 正式驱动启动与停机安全保证 | 驱动 mock、目标 provider 审查和 loopback |
| 容量、BRAM 延迟、Tile/位宽/实现资源，TBD-05/06 | 最终端口位宽、内存配置、实现后性能 | 逻辑接口和事件时序实现、容量公式与位宽证明 |
| UAPI/常量编码/ID，TBD-07 | 软件/RTL 二进制兼容性发布 | 从本规格生成初始常量草案与兼容性负例 |
| 容差、期限、工作负载，TBD-08/09/10 | 正式精度/性能/功耗通过结论 | 探索测量、事件顺序精确测试、结果原始数据收集 |

这些是已登记的参数/可行性门槛，不是让实现自行选择时序。实现若需要改变已定义握手、取消、布局或 ownership，必须同步合同与 ADR，不能仅在本模块内留下不同解释。

## 4. 下游 Agent 的实施检查表

实现前提交所用 profile 版本及每个 TBD 参数来源，并逐项确认：

- 每个 valid 的产生、保持、撤销条件；每个 ready 的容量依据；每个 fire 的副作用。
- 每个 FSM 状态的进入/退出、未列事件处理、reset/error/cancel 优先级和终态清除。
- 队列/Buffer 的唯一所有者、发布可见性、引用释放及旧 epoch 回调处理。
- 数组/byte offset/有效 extent、BRAM 延迟、尾部处理、输出覆盖和 accepted/committed 区别。
- 超时起点、等待超时与执行期限、停机无法完成时的 OFFLINE 行为。
- 用事件轨迹证明要求，不能只以最终文字/矩阵或“仿真不报错”作为时序验收。

## 5. 本轮检查证据的边界

本轮验证文档链接、需求到测试的追踪、任务依赖和行为公式/冲突规则的一致性；新增用例的实际实现执行结果仍为 NOT_RUN。协议参数化示例或静态枚举仅验证规范自身，不能当作真实模型算子分析、RTL 仿真、DMA provider 验证或板测证据。

上一轮 v0.2 文档检查结果：147 条带编号要求全部关联测试；32 项测试全部分派到开发计划；33 个开发任务依赖无环；166 处内部文件链接均可解析。九份 Spec 的版本头已统一为 v0.2，开发计划为 v0.3。根目录总体设计 hash 不变，docs 内总体设计仍完整保留历史原文，仅追加导航。

对 M3 的规范公式另做 2916 组**合成参数组合**静态枚举：M∈{1,3,5}，N∈{1,2,5}，K∈{1,3,7}，Mt∈{1,2,4}，Nt∈{1,3}，Kt∈{1,2,4}，B∈{1,4,8}，PARAM payload∈{0,3} bytes；以 8-bit A/B 的示例布局检查输出每元素恰覆盖一次、K 无漏重、段起始对齐、长度和末 TKEEP。该检查通过，仅证明所写索引/布局公式在这些边界组合上的自洽性，不生成真实模型 Golden，也不关闭 TBD-01/04/06。

## 6. v0.3 子模块实现审查

新增[实现入口及八份分解](../spec/implementation/00_IMPLEMENTATION_INDEX.md)，合计 53 个 S ID，覆盖 M1～M8。每项给出单一职责、未来源码位置、API/端口或逻辑通道、状态/存储所有者、实现算法、F/D/M 指标、对应任务与测试。保留已有 147 条行为要求及其测试映射，不为源码文件数新增虚假的功能需求。

本轮明确三项先前仍可多解的内部结构：M5 内核 executor/组装与 HAL pack 的分工；M7 一 beat 缓存、逐字节解析、单 outstanding RAM read；M8 一向量在途、按输出分组、逐 K 提交。周期公式明确空载条件，背压/时钟停止不声称有有限正常完成上界。

实现可行性仍需证明：完整 job packets 是否能放入实际可用 DDR；串行 parser/供数与折叠引擎是否达到目标；BRAM/DSP 映射和 ARM32/provider 能力是否满足。TBD-01～10 不因拆分而关闭。

功能指标中的零错误/精确一致均是未来判据。没有执行真实模型、代码构建、RTL 仿真、综合或板测。文档及合成公式检查的范围与统计见本节最终检查记录。

### 6.1 最终文档检查记录

- docs 下共24份 Markdown；新增9份实现文档，53个子模块 ID 唯一且都有详细实现卡和测试映射。
- 147条既有编号行为要求仍全部关联测试；32项测试仍分派到开发计划；33个 P 任务依赖无环。
- 298处内部文件链接可解析；Markdown 表格列数、代码围栏和章节编号检查通过。
- 对折叠输出 bank/mask 与组执行边沿公式做10,800组**合成枚举**：MT/NT∈1..4，P_LANES∈1..MT*NT，mv/nv遍历有效范围，R_ACC∈{1,2,3}、L_MUL∈{1,2}、L_ADD∈{1,3}。有效输出恰覆盖一次，周期递推与公式一致。
- 对逐行输出 copy plan 做243组合成枚举：M∈{1,2,5}、N∈{1,3,7}、MT∈{1,2,4}、NT∈{1,3,4}、元素字节数∈{1,2,4}；目的输出 byte 恰覆盖一次且源 Tile 范围合法。
- 根目录历史 OVERALL_DESIGN.md hash 保持 `ed7b6739bd4a29eeb1ac991a8d837dd494f885b5bad3594690a5b90fcb6e64e5`；docs 总体设计仍以完整历史原文开头，仅追加本轮入口。

这些静态/合成检查只验证文档连接、追踪和所写索引/周期公式的自洽性，不是 RTL 仿真、模型精度、驱动恢复或板级性能证据。原有模型/硬件 TBD 与所有实现测试的 NOT_RUN 状态保留。

### 6.2 简要更改清单

新增 implementation 入口及 M1～M8 八份实现分解；原九份 Spec 升级 v0.3 并链接子模块；开发计划升级 v0.4；TEST_PLAN/ADR/SPEC_REVIEW 升级 v0.3；PERFORMANCE_BENCHMARK 升级 v0.2。新增 ADR-020～022，记录内核 executor、串行单缓冲/折叠计算、联合 profile/有界队列的首版选择与再评估条件。

本轮在项目原位编辑，保留原有设计与行为编号；未创建或提交 Git 仓库，未生成占位 RTL/驱动，不将计划写成已实现状态。

## 7. 后续全面审查入口

上文第1～6节保留此前行为/子模块审查历史及当时统计，不作为当前文档计数。本次完整Gap、修改原因、剩余风险与就绪结论统一维护在[SPEC_REVIEW_REPORT](SPEC_REVIEW_REPORT.md)，当前需求/实现/测试映射统一维护在[REQUIREMENTS_TRACEABILITY](REQUIREMENTS_TRACEABILITY.md)。避免在两份审查记录中并行维护两套现状结论。
