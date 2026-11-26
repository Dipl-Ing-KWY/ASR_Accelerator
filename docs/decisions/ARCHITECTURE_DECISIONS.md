# Architecture Decisions & Open Issues

> v0.4 · 2026-11-15 · 整体设计阶段 · 继承已确认架构，记录本轮细化约定与尚未验证事项

导航：[总体设计](../OVERALL_DESIGN.md) · [公共接口](../spec/00_INTERFACE_CONTRACT.md) · [测试计划](../verification/TEST_PLAN.md) · [性能基准](../verification/PERFORMANCE_BENCHMARK.md)

## 1. 状态与证据规则

- **基线确认**：来自用户本轮约束及既有总体设计的架构选择，不代表已完成工程实测。
- **本轮设计约定**：为使模块可交接而细化的默认方案；实现前按指定 Gate 验证/冻结，不能标为原对话已经确认的硬件事实。
- **待验证 / TBD**：没有模型分析、构建、原理图核对或测试证据；必须给出责任模块和关闭方式。
- **已取代**：未来更改时保留旧 ADR，并指向替代项；不得删除历史理由。

本次只读取到项目根目录的总体设计，未发现模型、RTL、驱动、原厂 PDF/XDC 或测试报告。已读取前轮模块划分记录；没有因此假定其引用的附件已在本地可用。文档编写完成不等于架构/RTL 签核。

## 2. 决策记录

| ID / 状态 | 决策与理由 | 代价 / 重新评估触发条件 | 关联 |
|---|---|---|---|
| ADR-001 / 基线确认 | 领航者 XC7Z020、1 GB DDR3、ES8388 I²S、双核 A9 ARM32 Linux；遵循既有硬件范围 | 可用 RAM、时钟/引脚/Codec 配置需核对；不得用 ARM64 平台结果替代 | [M1](../spec/01_AUDIO_CAPTURE.md)、[M4](../spec/04_ASR_RUNTIME.md) |
| ADR-002 / 原模型来源已验证 | Zipformer Small CTC 中文 INT8 2025-04-01，固定发行资产和逐文件身份，原始模型作为 CPU Golden | ARM32 基线、首个 PL 候选子图、目标精度和性能仍待验证 | [M3](../spec/03_MODEL_PREPARATION.md)、[来源验收](../../reports/P1-001/20261118-model-source/summary.md) |
| ADR-003 / 基线确认 | sherpa-onnx + ORT CPU EP；离线静态分区 + Custom Op；先一个真实节点，再扩大子图 | Custom Op 注册可能需 sherpa 小补丁；ARM32 ABI 与版本待验证；不做通用 EP/运行时动态调度 | [M4](../spec/04_ASR_RUNTIME.md) |
| ADR-004 / 基线确认 | GP 控制、HP DMA 访问 DDR、DMA↔计算 AXIS；暂不引入 AHB | 共享 DDR 带宽及数据包开销需实测；只有明确瓶颈才重新评估互联 | [接口](../spec/00_INTERFACE_CONTRACT.md) |
| ADR-005 / 基线确认 | V1 coherent DMA Buffer + ORT Tensor staging；V2 再研究 cacheable/零拷贝 | CPU 访问和复制成本可能高；共享物理内存不等于自动零拷贝或 HP 硬件一致性 | [M5](../spec/05_SHARED_MEMORY_DMA.md) |
| ADR-006 / 基线确认 | Audio/Inference 双 Worker + Linux SMP；ORT intra-op 1/2 实验，sequential/inter-op=1 | 无保证收益；单流 encoder state 串行；profiling 后再考虑 affinity | [M4](../spec/04_ASR_RUNTIME.md) |
| ADR-007 / 本轮设计约定 | M5 独占 DMA 编程，优先 DMAEngine provider；M6 仅本地 FSM，不持 DDR 地址 | Simple DMA/provider 兼容性须 PoC；若改硬件自主 DMA，需重写控制权及 ABI，不可双重控制 | [M5](../spec/05_SHARED_MEMORY_DMA.md)、[M6](../spec/06_ACCELERATOR_CONTROL.md) |
| ADR-008 / 本轮设计约定 | V1 一次在途逻辑 job，离线有序 work 表；每 work 一输出 Tile、完整 K 归约、一入一出 packet | 更多提交/权重传输可能昂贵；测得收益不足时再评估融合/双缓冲/权重复用 | [M3](../spec/03_MODEL_PREPARATION.md)、[M7](../spec/07_DATAFLOW_BUFFER.md) |
| ADR-009 / 本轮设计约定 | 音频采用 32-bit 右对齐有符号 PCM 容器；有效 W 来自板级核对；独立 Audio DMA | 相对窄 PCM 有额外流量；避免与 I²S slot 混淆；W/通道/时钟不在本轮猜定 | [M1](../spec/01_AUDIO_CAPTURE.md) |
| ADR-010 / 本轮设计约定 | M2 负责前处理语义，V1 Fbank 实际在 M4 单一 Inference Worker 的 sherpa stream 内执行 | Audio Worker 只做采集/重采样；外置 Fbank 要有已验证输入接口，避免双重提取与并发 stream 访问 | [M2](../spec/02_AUDIO_PREPROCESSING.md)、[M4](../spec/04_ASR_RUNTIME.md) |
| ADR-011 / 本轮设计约定 | 音频 V1 使用 SG 描述符受控归还，不预设纯 cyclic ring 可保证独占 | 需要 provider/SG 支持和足够预挂深度；未归还时可背压并显式溢出，不覆写 CPU 正在读的 period | [M5](../spec/05_SHARED_MEMORY_DMA.md) |
| ADR-012 / 本轮设计约定 | DMA+本地计算联合完成；timeout/cancel 必须 quiesce 后回收，错误流重建 | 恢复复杂但避免旧写和状态污染；不自动在 chunk 中途 CPU 回退 | [接口](../spec/00_INTERFACE_CONTRACT.md)、[M4](../spec/04_ASR_RUNTIME.md) |
| ADR-013 / 本轮设计约定 | M6 32-bit AXI-Lite 寄存器草案；物理地址/数值编码/UAPI 冻结待验证 | 草案不能当现成驱动 ABI；变更要同步头文件、RTL、测试和部署版本 | [M6](../spec/06_ACCELERATOR_CONTROL.md) |
| ADR-014 / 基线确认 | 不承诺固定 RTF、倍数、频率、阵列尺寸或资源；先正确性，再完整路径性能结论 | 若无法满足目标应报告事实并重做分区；不能只展示理想 MAC 吞吐 | [Benchmark](../verification/PERFORMANCE_BENCHMARK.md) |
| ADR-015 / v0.2 行为约定 | 采用 pre/post 边沿、明确 write_commit、同拍 reset/error/cancel/done 优先级；M6 故障先可见，终态待停机 | 保证独立 Agent 能实现同一时序；额外级间握手可能增加延迟，尚未测量 | [公共接口第 9 节](../spec/00_INTERFACE_CONTRACT.md)、[M6](../spec/06_ACCELERATOR_CONTROL.md) |
| ADR-016 / v0.2 行为约定 | M7/M8 固定为 tile_req、配对 mac 向量、result、slice_rsp；第一版单缓冲顺序执行，fault/quiescent 独立 | 不强制物理阵列宽度；后续双缓冲必须保持外部行为并更新容量/回归 | [M7](../spec/07_DATAFLOW_BUFFER.md)、[M8](../spec/08_COMPUTE_ENGINE.md) |
| ADR-017 / v0.2 行为约定 | 段表起始按 stream beat 对齐；A=[Mt,Kt]、B=[Kt,Nt] row-major，输出仅有效 M/N；参数段显式类型/offset | 限定 V1 layout；具体尺寸/数值仍 TBD；新布局必须新 ID，不能静默换 pack | [M3](../spec/03_MODEL_PREPARATION.md) |
| ADR-018 / v0.2 行为约定 | WAIT_EXPIRED 与作业 TIMEOUT 区分；恢复先封闭新编程，再停 DMA/同步回调/reset；结果发布为最终线性化点 | 回收必须保留引用；不能以 wait 返回即 free；不改变 coherent 内存基线 | [M5](../spec/05_SHARED_MEMORY_DMA.md) |
| ADR-019 / v0.2 行为约定 | 音频缺口使旧 epoch 未消费数据全部失效；独立 RESET 通道和 ACK；默认关闭自动 endpoint reset | 已消费旧段保留并标中断；endpoint 要验证音频保留/切分后才启用，不猜库 reset 语义 | [M1](../spec/01_AUDIO_CAPTURE.md)、[M2](../spec/02_AUDIO_PREPROCESSING.md)、[M4](../spec/04_ASR_RUNTIME.md) |

## 3. TBD 唯一登记表

“责任”是后续实现角色，不虚构具体人员；“最晚关闭”是依赖门槛，不是日历承诺。

| ID | 待确认内容 | 责任 | 关闭所需证据 | 最晚关闭 / 影响 |
|---|---|---|---|---|
| TBD-01 | 原模型 revision、大小和哈希已固定。PC I/O、Fbank 与实际状态见 P1-002。首个 block、跨平台验证、候选量化数学和静态 work/pack 表待定 | M3，M4/M7/M8 协作 | ARM32 profiling、候选量化推导、Reference/pack 对比、联合 manifest | G0；阻塞部署数据格式及计算 RTL 冻结 |
| TBD-02 | sherpa v1.12.40/ORT 1.24.4 注册与 Windows 会话已验证，Vivado 2025.2 GCC 13.4 Cortex-A9 交叉构建已通过。目标 rootfs 的符号版本及运行待验证 | M4 | 实板原图和最小 Custom Op 日志，目标版本/ABI 与补丁清单。[P1-003](../verification/P1_003_RUNTIME_SMOKE.md) | G0；阻塞 ARM32 运行时基线 |
| TBD-03 | 板卡 revision、原理图/MIC 通道、I²C 主体/地址、增益、时钟主从、slot/W、采样率误差、XDC | M1/板级集成 | 原厂资料与例程比对、时钟测量、MIC WAV 与格式测试 | G1；阻塞正式采集配置 |
| TBD-04 | Vivado/IP/kernel/provider 版本、DMA Simple/SG 支持、GP/HP 端口、DMA mask/DRE/stream width/传输上限、地址窗、IRQ/reset domain | M5/PL 集成 | BD/DT/版本清单、DMA Loopback、provider 模式验证及 reset 范围测试 | G2；阻塞实际驱动/IP 合同 |
| TBD-05 | Linux 可用内存、CMA、DMA pool/staging、period P/ring 深度、WaveBlock 队列、各对象峰值与对齐 | M5，M1/M2/M4 协作 | 分配压力、内存账本、最大 work 容量证明、并发音频/推理测试 | G2 初值，G4 稳定性确认；不可从 1 GB 直接推容量 |
| TBD-06 | Tile/阵列/本地接口宽度、accumulator、BRAM banking、clock/CDC、资源分配、实现时序 | M7/M8，M6/PL 集成 | 真实维度/量化范围证明、RTL/综合/实现报告、板级对齐 | G3；阻塞计算 IP 签核 |
| TBD-07 | manifest/UAPI 版本与编码、ioctl layout、error codes、寄存器草案冻结、build/config ID 映射及公共头文件 | M3/M4/M5/M6 | 接口评审记录、生成头文件与 RTL 同源常量、负例 ABI 测试 | G2 初始冻结；模型/硬件变更需新版本 |
| TBD-08 | 验收语料/许可/清单、文字规范化、浮点/近似容差、CER 门槛、音频质量与验证覆盖目标 | 验证负责人，M2/M3/M4/M8 | 测试前配置登记、Golden 与参考结果；阈值有依据且不事后放宽 | 对应用例执行前；G4 精度签核 |
| TBD-09 | 延迟/RTF/吞吐目标、支持的连续采集负载、测试时长/次数/warm-up、timeout/恢复期限、队列余量 | 系统/性能负责人，M4/M5 | 原始测量、统计口径、配对 Benchmark、长稳/故障注入数据 | 早期探索后设目标，正式验收前冻结；G5 结论 |
| TBD-10 | 是否有功耗/能耗要求、测量点/仪器、全板与 PL 功耗边界及预算 | 系统/板级负责人 | 测量协议与数据，或明确当前阶段不适用的决策 | 如纳入验收则 G5 前；否则保持 N/A 并说明 |

TBD 可以按子项逐步关闭，但必须附证据版本、日期、负责人角色和影响文档。尚未执行的测试不能用于关闭条目；公开产品说明仅能证明参考机制，不能证明本项目实际集成成功。

## 4. 主要风险与应对

| 风险 | 影响与当前判断 | 必须采取的行动 / 责任 |
|---|---|---|
| ARM32/Custom Op 不兼容 | 可行性门槛；尚未量化概率 | M4 先做最小注册执行 PoC，固定版本；失败时更新 ADR-003 |
| 真实 INT8 图与 MAC 假设不符 | 阻塞 RTL 数学边界 | M3 提交量化推导，M8 保留不支持路径在 CPU，不错误转换 dtype |
| DMA cache/生命周期错误 | 数据损坏、旧写、崩溃 | M5 使用 DMA API 和 ownership；故障/关闭/晚到回调测试 |
| MIC 路由/时钟错误 | 无音频、错位或低质量输入 | M1 核对实际资料与测量，不照抄环回配置 |
| DDR/BRAM/连续分配不足 | 无法部署或吞吐受限 | M5/M7 建工作集账本；按表减小工作块并重新验证 |
| PL 开销超过收益 | 正确但变慢 | 系统负责人比较完整调用与 B1；先减少固定提交/搬运再考虑阵列扩展 |
| 状态/前处理重复或跨线程竞争 | 文本错误、丢样、难复现 | M2/M4 单一 stream 所有者、清晰 epoch/EOF、跨 chunk 测试 |

本阶段没有证据支持概率/功耗/面积等数值评分，故不虚构风险分数或宣告风险关闭。上述可行性/正确性风险未完成验证前，不进行架构实施签核。

## 5. 与既有总体设计的衔接

根目录原始 `OVERALL_DESIGN.md` 保持原样；`docs/OVERALL_DESIGN.md` 保留原文并追加第 16 节作为新文档入口。原第 13 节目录属于历史建议，当前细化文档以本次目录为准，不为历史建议名另造内容重复的文件。

需要按本轮合同澄清的历史概念：

1. 原图中 FSM 与 DMA 的连接表示任务协调；V1 实际 DMA 编程权在 M5，M6 不需要输入/输出 DDR 地址寄存器。
2. 原 Audio Worker 的 Fbank 职责在实现上由 Inference Worker 内的 sherpa 统一执行，M2 仍拥有前处理参数/验证责任。
3. 原 32–64 MiB pool、100 MHz、4×4/8×8 MAC 和约 26 MB 模型大小均不作为已确认参数；对应真实值保持 TBD。
4. 原 `pl_submit/pl_wait` 和 C++ `PlAccelerator` 是职责草案；本轮接口按多 Tensor、版本/所有权、完整任务与错误恢复补全，仍需生成正式 UAPI。

## 6. 资料来源与范围

- 已有项目总体设计和引用会话中的八模块划分：作为需求/架构来源。
- [目标模型仓库](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01)：模型来源入口，尚未解析权重。
- [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)、[ORT Custom Op](https://onnxruntime.ai/docs/reference/operators/add-custom-op.html)：软件集成依据，部署版本 TBD。
- [Linux DMA API](https://docs.kernel.org/core-api/dma-api-howto.html)、[DMAEngine](https://docs.kernel.org/driver-api/dmaengine/client.html)、[AMD PG021](https://docs.amd.com/r/en-US/pg021_axi_dma)：DMA/协议机制来源，目标配置仍待测试。
- [ONNX MatMulInteger](https://onnx.ai/onnx/operators/onnx__MatMulInteger.html)、[QLinearMatMul](https://onnx.ai/onnx/operators/onnx__QLinearMatMul.html)：用于按实际 opset 核对算子语义。

以上在线资料于 2026-11-15 查阅；必须在实现清单中固定实际使用的发布版本。原厂板卡手册/原理图/XDC 本轮未读取，不伪造其寄存器、页码细节或时钟配置。

## 7. 本轮更改清单与后续维护

本轮新增 `docs/spec/00～08` 九份接口/模块 Specification、两份验证/性能文档和本 ADR；建立 `docs/OVERALL_DESIGN.md` 保留原总体设计并加导航与适用性说明。未生成模型产物、代码、bitstream 或实测报告；未移动/删除原文件，未创建 Git 仓库或提交。

后续修改模型、量化、DMA/内存策略、线程边界、work 表或 ABI 时：更新相关 ADR 和版本 → 更新公共接口与对应模块 → 生成匹配部署身份 → 补充测试 → 附关闭证据。修改寄存器常量必须同步驱动头文件与 RTL；不能靠手工复制保持一致。

## 8. v0.2 行为规范化记录

用户要求补足详细时序和逻辑后，将九份规格升级为 v0.2，新增状态转移、握手/优先级、内存生命周期、索引公式和确定性伪代码。ADR-015～019 是本次明确选择的默认实现合同，不是新发现的硬件事实；它们收敛了先前“可选择/后续确认”的行为分支。

TBD-01～10 不因文档变详细而自动关闭：实际模型/量化、时钟、DMA/provider、容量、ABI 编码、资源、精度容差和期限仍需相应证据。新增九项行为用例，开发计划同步分派。审查结论、剩余实现门槛和已消除的歧义见 [SPEC_REVIEW](../verification/SPEC_REVIEW.md)。

## 9. 子模块实现决策（v0.3）

以下为本次选择的可实现首版结构，状态均为**设计约定 / 未验证**，不冒充模型分析或硬件事实。行为合同沿用已有 IF-X 与 Mx-101 系列。

| ID | 选择和理由 | 成本 / 重新评估条件 | 规格与回归 |
|---|---|---|---|
| ADR-020 | M5 HAL 提前形成完整 job 输入 packets；内核唯一 executor 执行 work 并组装完整输出，内核发布最终成功 | 输入重复打包/常驻量较大；构建与提交前必须检查容量；内存不足或 copy 开销过大时评估按 work staging，新协议必须保持 pin/cancel 原子性 | [M5 实现](../spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md)；T-DMA-02/04、T-RUNTIME-03、T-INTEG-01 |
| ADR-021 | M7 单套 A/B、串行 byte parser、单 outstanding RAM read 配成向量；M8 一向量在途，P_LANES 按输出位置折叠，K 顺序 | 供数和运算间隔较长，先建立确定的参考实现；只有完整路径 profiling 证明瓶颈后再增加 banking/预取/重叠 | [M7 实现](../spec/implementation/07_DATAFLOW_BUFFER_IMPL.md)、[M8 实现](../spec/implementation/08_COMPUTE_ENGINE_IMPL.md)；T-DATA-01/03、T-COMPUTE-01/03、T-PERF-01 |
| ADR-022 | M2 先用有界对象池和 mutex/条件变量队列；M3 生成联合 profile/公共类型/表；53 个 S ID 作为交接单元 | 不追求首版 lock-free；profile 缺项不能部署；参数和接口变更需统一生成并回归 | [实现入口](../spec/implementation/00_IMPLEMENTATION_INDEX.md)；T-CONTRACT-01、T-PRE-03、T-MODEL-03 |

本次没有改变固定子图、单 job、共享 coherent DMA Buffer、CPU EP/Custom Op、双 Worker、ARM32/双核 A9 和板卡基线。P_LANES/Tile/RAM latency/频率等尚无实测数值；任何“最大吞吐”或“资源可装下”的结论仍需实际 profile 和报告。

公开 Linux DMAEngine 与 ORT 注册机制在本轮再次核对，支持的只是 API 机制说明；目标内核/provider/ARM32 构建仍为 TBD-02/04。RAM wrapper 与折叠执行的周期是本项目设计合同，未声称已由某厂商 IP 自动满足。

## 10. v0.4 审查决定与兼容性

| ID / 状态 | 修订原因与决定 | 影响 / 必须回归 |
|---|---|---|
| ADR-023 / Proposed Contract | 按TX packet、RX Tile、CPU aggregate区分lease；显式release BUSY与close延迟清理分开；唯一executor在内核 | M4/M5及UAPI；T-DMA-02/04；不能按“所有目标只能设备写”禁止合法内核组装 |
| ADR-024 / Proposed Contract | 独立deadline覆盖无IRQ与最后组装；恢复监督可报告OFFLINE但继续保留pin；START以tag/status读回见证 | M5/M6；T-DMA-04、T-CTRL-03、T-INTEG-01；不猜provider停止保证 |
| ADR-025 / Proposed Contract | 统一tagged AudioEvent、完整param_snapshot/work_origin、成功rsp与fault分离、末片写提交门槛 | M1～M8；生成schema/package前共同冻结；T-CONTRACT-01、T-PRE-03、T-DATA-03、T-COMPUTE-03 |
| ADR-026 / Proposed Contract | stream owner与ORT Compute工作线程分开；空输入直接空final；旧流ACK/停写和新stream READY后才能启动新epoch | M2/M4/M5；T-RUNTIME-02/03、T-PRE-03 |

以上是文档合同修订，没有已发布二进制需要兼容迁移。旧逻辑字段 first_sample_index_16k / end_of_input+discontinuity 组合被tagged事件替代，原实现若已在其他分支产生必须重新生成对应头并核对；不让新旧语义共享同一冻结ABI ID。

ADR-001/003/004/005/006 保留用户确认的架构事实。ADR-002 的原模型来源已通过 P1-001 验证。ADR-007～013/015～026 的具体接口或微架构属于 Proposed，对应合同/profile 达到验收后用于生产构建。TBD-01～10 按各自工作包和证据关闭。

本轮核对[Linux DMA一致性说明](https://docs.kernel.org/core-api/dma-api-howto.html)和[DMAEngine生命周期](https://docs.kernel.org/driver-api/dmaengine/client.html)：coherent不免除发布顺序和对象生命周期管理。数值依据继续按实际opset核对[MatMulInteger](https://onnx.ai/onnx/operators/onnx__MatMulInteger.html)与[QLinearMatMul](https://onnx.ai/onnx/operators/onnx__QLinearMatMul.html)，不能把不同边界统一猜成signed乘加。公开文档不是目标BSP/模型已通过证据。

## 11. 音频本机实施交接（2026-11-18）

| ID / 状态 | 决定 | 边界与回归 |
|---|---|---|
| ADR-027 / Proposed Contract | [音频实施合同](../spec/implementation/AUDIO_IMPLEMENTATION_HANDOFF.md) 固定源级接口；合成重采样使用 sherpa-onnx revision `5572246253d4ac994250d2e6686c9ffdbd72207a` 的 LinearResample，48000→16000 Hz、cutoff 7600 Hz、num_zeros 6；源码与许可证 hash 见合同 | 仅为 `deployable=false` 的可复现本机路径；生产模型兼容性、ARM32 性能和板卡采样 profile 仍待证据。T-PRE-02/03 覆盖切块、EOF、Reset、队列与恢复 |
| ADR-028 / Proposed Contract | 接收 FIFO 使用真实 XPM/XSim 路径；采样时钟统一为规范正沿域；诊断取消保持旧跨域请求直到见到 ack 高，再完成返回低的四相排空 | 不用行为 FIFO 冒充 XPM 或实板 CDC；BCLK 停止不报告清理已完成。T-AUDIO-01/03/04 覆盖 busy、停钟、迟到 ack、取消与新 epoch |

## 12. M9 应用层设计决定（2026-11-26）

权威规格为[M9 PS应用服务与外部接口](../spec/09_PS_APPLICATION_SERVICE.md)。以下为应用合同选择，均不代表功能/板测通过，不改变原TBD或Issue #1～4状态。

| ID / 状态 | 决定与理由 | 影响／验证 |
|---|---|---|
| ADR-029 / 用户需求与Proposed合同 | PS Linux服务承接ASR结果，Ethernet连接PC/第二块Zynq，外部异步总结；PL保留计算职责 | M9/P8；M4唯一stream owner、M5 ASR DMA所有权不变；APP Gate独立 |
| ADR-030 / Proposed Contract | 首版有限会话、EOF-only final；真实MIC按已验证finish_finite_window声明stop，不虚构即时停采 | M9 §2/4；T-APP-04/05/12；Issue #2/#4限制 |
| ADR-031 / Proposed Contract | HTTP控制+WebSocket事件；设备级journal序号、单primary、observer独立；64位字段十进制字符串 | T-APP-01/02/07/08；断线期间整场会话仍可发现 |
| ADR-032 / Proposed Contract | SQLite单写/WAL/FULL参考，final+ended事务、意图先存、持久ACK；UNKNOWN提交隔离回读，未ACK记录不覆盖 | T-APP-06/09/10；具体依赖/介质在P8-001/006冻结；不把进程故障测试等同断电证据 |
| ADR-033 / Proposed Contract | 有界内存/存储/连接，partial替换；模型任务在外部持久outbox异步执行；PC或新板复用文本合同 | T-APP-10/13/15；性能和持续采集另取证，不重置原CMA门槛 |

## 13. 串口原型优先（2026-11-27）

用户认为网口应用对原型阶段过重，选择先做串口上位应用。当前合同为 [M9 串口原型](../spec/09A_PS_SERIAL_PROTOTYPE.md)。ADR-029～033 保留为后续网络 profile；其 HTTP/WS、持久化和补传要求不作为串口前置。M4/M5 所有权、有限窗口与真实停止证据继续有效。

| 决策 | 当前选择 | 范围与证据 |
|---|---|---|
| ADR-034 / 用户优先级与 Proposed | 先用 PS Linux UART/JSONL 做单板单 PC 原型，PC 显示/保存/总结；不新写 PL 串口或网络栈 | P8-S01～S04，M09S，T-SER；实际串口端到端 NOT_RUN |
| ADR-035 / Proposed | 阶段 A 人工启动、被动接收与人工确认；阶段 B 必须隔离 getty/shell/kernel console 后启用简单控制 | 复用 COM3/ttyPS0 的已有记录，不假设第二 UART；端口移交/回退由 P8-S04 取证 |
| ADR-036 / Proposed | 省略板端数据库/ACK/自动补传，允许断线结果未知；有限会话安全完成，真实 final 才总结 | 不隐式降级原网络合同；沿用 Issue #2 的安全停止边界，无自动重启采集 |
