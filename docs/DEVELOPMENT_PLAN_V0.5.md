# ASR Accelerator v0.5 — INT8 系统级集成与性能突破

**日期：** 2026-12-02（Europe/Berlin）  
**状态：** ACTIVE / FAST_DEV（快速开发验证）；本文为当前 P4/P7 加速优化唯一排程入口。按用户 2026-12-02 决定，各任务只要求核心功能和性能的最小证据；全面验证集中到后续用户单独安排的 QUALIFICATION 阶段。开发板暂不可用，板级验证集中到后续同一批次。已冻结的离线接口、构建和独立验证可继续推进。

**实现基线：** `develop` 在 `67d6fb43106c9834177ffddaca436fcc656913f2`（[PR #21](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/pull/21)）。  
**项目里程碑：** v0.5 是项目阶段名，不是主计划文档修订号或 Git release tag。本文不重新命名历史阶段、不宣告版本已交付。

导航：[主开发计划](AGENT_DEVELOPMENT_PLAN.md) · [项目约定](../AGENTS.md) · [历史 U0～U8](ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md) · [接口合同](spec/00_INTERFACE_CONTRACT.md) · [测试计划](verification/TEST_PLAN.md) · [性能基准](verification/PERFORMANCE_BENCHMARK.md) · [需求追踪](verification/REQUIREMENTS_TRACEABILITY.md) · [架构决策](decisions/ARCHITECTURE_DECISIONS.md) · [证据索引](../reports/README.md)

## 1. 范围与执行原则

目标是在同一 Navigator XC7Z020、1 GB DDR3、ARM32 Linux、固定 Sherpa-ONNX Zipformer Small CTC INT8 模型上，取得可重复的完整 ASR CPU 净加速，而非孤立的 RTL 峰值。固定 16×16 输出驻留阵列、100 MHz 实测计算时钟、U8 A/动态 Za、S8 B/Zb=0、INT32 数值输出和原有量化规则；原模型/权重/输入/decoder/线程不因性能测试而变化。M5 独占 DMA 编程、M6 自主推进本地计算；固定工作表与静态节点白名单。保留 CPU_ONLY 和 T5 已验证回退路径。

不领取 INT4、W4A8/W4A4、扩大阵列、提高 M8 频率、通用动态 scheduler、换模型、TTS 或网口新功能。P8/P9 既有任务保持独立；原有语音采集和上层接口不得回退。U7 的独立数据时钟或 HP 通道仅在 V05-06 有实测依据并评审后才允许实施，不改变 M8 主频。合并历史实验不是重新启用它们。

PR #21 已合并 13 个远端及 5 个本地开发分支，保留 opt-in 候选及既有证据范围。**不再创建旧 codex 分支或以 53c3208 起新的长期实现分支。** 日常开发和集成只在 develop，独立实验/验证使用 detached worktree；develop 向 main 的 PR 与 release 发布遵循 AGENTS.md。合并后的源文件存在不等于某候选已启用，也不等于历史板测适用于新组合。

## 2. 当前事实与未完成门

以下链接均指向合并后 develop 已有的报告；报告记录的是其各自绑定的历史源码/工具/板包身份。不得将历史 PASS 扩大到 67d6fb4 的联合部署。

| 继承项 | 已有证据 | v0.5 剩余工作 |
|---|---|---|
| U0a/b | 固定双投影 INT64、48 work、18,874,368 MAC；ARM32 优化 CPU OUT p50 5.808 ms、FFN3 1.542 ms；CPU_CUSTOM 流式初步验证 | 合并后复跑、同边界成本归因、真实 HP0 方向/并发矩阵 |
| U1 | 全量 direct scan 15.51→54.17 ms/Decode 已撤回；opt-in 精确槽 15.554→9.597 ms（实测 50 MHz） | 组级缓冲合同、注入错误与同 fd 恢复、100 MHz 配对；不默认启用 |
| U2 | 构包 10.50→5.96 ms/Decode；完整 Custom Op 41.78→35.47 ms；独立 ORT/包字节与生命周期验证 | 组级持久 buffer、profile 身份、真实热路径复测；目标未达 |
| U3 BTT17 | 两 work 正向板测、三路物理 IRQ 各 1，实际 100 MHz，整机 WNS +0.233 ns | 保留为诊断参考，不作为四组/故障验收 |
| U3 BTT19 | 4×12 work、12,288 INT32、组 framing 和定向异常离线 PASS；OOC WNS +0.593 ns、WHS +0.179 ns | 正式组 UAPI/M5/HAL、BD/DT/provider、整机 route、实际 IRQ、全 job 发布及板上故障恢复 |
| U4 | N→M→K 独立 48 tile 算术；裸 TX 688,128 B；存储叶 46 RAMB36+2 RAMB18 | 完整 feeder、组表/重排、缓存退休和 PPA/板测 |
| U5 | drain 34,560→1,440 拍；T5 steady/stress 总窗口仍为 195,696/244,703 拍 | 在 U4 新供数布局评估增量收益；无收益维持关闭 |
| U6 | AXIS credit prefetch II=1；独立实测 100 MHz 的 48 work M6 422,361→402,294 拍（4.75%） | 合并后与 group/result 生命周期兼容；整链收益重测 |
| U7 | 暂缓扩带宽 | 真实供数与 DDR/HP 竞争证据后决定 |
| U8 | 最快 U1 精确槽+U2 仍慢于原图 CPU；净加速门 FAIL | 同精度多语料、实际净收益、实麦及发布门 |

证据：[推进汇总](../reports/P7-001/20261201-int8-campaign/summary.md)、[U0b](../reports/P7-001/20261201-u0b-int8/summary.md)、[CPU_CUSTOM](../reports/P7-001/20261201-u0b-int8/cpu-custom-board-result.md)、[U1 精确槽](../reports/P7-002/20261201-u1-exact/summary.md)、[BTT17 板测](../reports/P7-002/20261201-u3-independent/board-result.md)、[BTT19 合同](../reports/P7-002/20261201-u3-int8/btt19-contract-draft.md)、[BTT19 独立 RTL](../reports/P7-002/20261202-u3-btt19-verify/summary.md)、[BTT19 OOC](../reports/P7-002/20261202-u3-btt19-ooc/summary.md)、[U4](../reports/P4-003/20261201-u4-int8/summary.md)、[U5](../reports/P4-003/20261201-u5-int8/summary.md)、[100 MHz U8](../reports/P7-003/20261201-u8-int8-100mhz/summary.md)。

### 2.1 端到端基线与预算

最新历史 trace-off 筛选：19.114667 s PCM、30 Decode、31 个匹配转录事件、305,835 样本、ORT 双线程；临时 overlay 后回读 FCLK0 99,999,999 Hz。两轮反序配对中位时间：

| CPU_ONLY | T5 | U2 | U1 精确槽+U2 | U6 |
|---:|---:|---:|---:|---:|
| 28.193 s | 28.945 s | 28.770 s | 28.594 s | 28.857 s |

最佳历史 HYBRID / CPU 加速比为 0.9860×，HYBRID 回放至 final 的时间比音频长度约 1.496，仍多用 0.401 s；不是正式 BENCH-001 全语料 RTF 或实时 MIC 验收。此轮各 PL 路径三路物理 IRQ 各 1,440 次。旧 50 MHz 实测和 100 MHz 约束报告不得混为同一条件。[Issue #20](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/20) 尚未关闭。

原图 CPU 与测试用 CPU_CUSTOM 在另一个双序对照中分别约 27.64～27.69 s 和 28.93～29.54 s。CPU_CUSTOM 小图有独立 ORT session/thread pool，差值不是单纯改图 overhead 的已隔离值；需用真正相同边界归因。原图 CPU 始终是净加速分母，不以更慢的 CPU_CUSTOM 替代。

双投影固定 M=32、N=192、K=2432/640：16×16×100 MHz=25.6 GMAC/s（1 MAC=1 运算）；理想 73,728 向量拍=0.73728 ms。T5 TX 1,278,336 B、RX 49,152 B；64-bit/100 MHz 输入理论上限 0.8 GB/s，T5 TX 理想下界 1.59792 ms、纯输入 roofline 46.1% 峰值。U4 原始 A+B 688,128 B（保留 48×8 B PARAM 则 688,512 B；新协议额外计），理想输入 0.86016 ms、roofline 85.7%，不是实测。65% 的 M6 有效 MAC 利用率要求同工作量累计窗口≤113,427 拍（约1.1343 ms），必须在真实布局、组边界和足够重叠下验证。若 U4 单 B bank 串行装载/计算，裸数据理想下界已为 1.59744 ms，不能假设可达65%。

**关键预算：** 若以同历史 CPU 28.193 s 为例，1.05×需≤26.850 s（相对当前最佳再节省约1.744 s）；1.2×需≤23.494 s；2×需≤14.097 s。仅两投影的历史累计 CPU kernel 占比约1.32%，全部218个整数矩阵乘约22.45%（不是端到端临界路径占比）。因此 1.05×也不能仅靠假定双投影优化保证。须在 V05-01 即开始全模型时间预算，不能等全部 RTL 改完才发现覆盖率不足。Amdahl 分析用实际非重叠临界路径占比 p；理想 S=1/(1-p+p/s)，10×局部加速要实现2×系统至少 p=55.56%。不得把重叠 kernel 时间相加代替 p。

## 3. 工作包与验收顺序

| ID | 优先级 | 依赖 | 主要负责人/写域 | 退出证据 |
|---|---|---|---|---|
| V05-01 | P0 | 无 | 集成/P3-001/P7-001；部署、clock、测试工具 | 可重现 T5 核心路径、实际 100 MHz 及三路代表性基线；全模型 profile 初版；#20 全部关闭条件留待专项 |
| V05-02 | P0 | 01 冻结合同/离线基线；板基线随统一板验 | M5/M6/M7、M3、P4-005/P7-002；单集成 owner | BTT19 四组 Golden、整机可用及物理 IRQ 各4、核心发布/停机检查、简短 A/B |
| V05-03 | P0 | 01；02 接口冻结，最终验收依赖02 | M3/M4 pack、M5 staging/HAL | Group 热路径降低；精确槽、静态池和安全验证，不回退 |
| V05-06a | P0 | 01 | P3-001/P7-001；独立带宽测试 | HP0 代表性 MM2S/S2MM 与必要双向/并发测量、有效 bytes/s |
| V05-04 | P1 | 02 稳定合同，06a 提供带宽 | M3/M7/P4-003 | A/B 双复用完整候选；独立 byte/INT32、route/板测及收益取舍 |
| V05-05 | P1 | 02；04 候选可测 | M7/M8/P4-001/P4-003 | U5/U6 单因素与组合 A/B；择优保留 |
| V05-06b | P2/CONDITIONAL | 04/05、06a | P3/P4/P7 集成 | 带宽扩展有实测收益或有证据 DEFERRED |
| V05-07 | P1 | 01 profile 可并行；启用依赖02/03 局部净收益 | M3/M4/M5/P7 | 有收益的静态白名单及独立新节点数值/系统配对 |
| V05-08 | P0 开发阶段出口 | 已选候选；核心集成证据 | 独立验证/P7-003/集成 | 最佳组合代表性 ASR smoke + 性能筛选、部署/PPA 检查、集中验证 backlog；不等于发布门 |

全部 V05 任务初始 NOT_STARTED；旧 U 项分范围继承证据，不重置为未开发。V05-06b 可明确 NOT_NEEDED，V05-04/05 可记录 FAIL/DEFERRED 并保留更优候选，不为了完成表格而把无收益实验纳入生产。V05-07 分析可以先做，实际扩展仅在基础完整路径安全且具备净收益后启用。

| 首批任务 | 2026-12-02 当前状态 | 剩余门与风险 |
|---|---|---|
| V05-01 | IN_PROGRESS，板级基线 BLOCKED。合并开关、T5 时钟配置与主机定向验证、全模型 profile 初版已记录。 | 取得匹配部署身份及可访问 Navigator，验证实际 FCLK0、三路物理 IRQ、正常退出/恢复和同录音配对。[基线报告](../reports/P7-001/20261202-v05-01-baseline/summary.md) · [#20](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/20) |
| V05-02 | IN_PROGRESS。固定组开发接口 v1.0 已冻结，独立四组 RTL 回放、100 MHz 整机实现和离线 ARM32 Kbuild 对象编译通过。 | 目标 PetaLinux `.ko` 仍需匹配的 `Module.symvers`。四组板级联调、正常停机、物理 IRQ 与 T5 配对随统一板验。[离线报告](../reports/P7-002/20261202-v05-02-offline/summary.md) · [ARM32 Kbuild](../reports/P7-001/20261202-v05-03-kbuild/summary.md) · [#22](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/22) |
| V05-03 | IN_PROGRESS。M5 添加默认关闭的 BTT19 FFN3 精确 TX 槽。直接写有效 A 的构包候选通过独立字节核对，Windows x64 筛选较长两组慢 10.0% 和 11.3%，保留现有 U2 生产路径。 | 统一板验复测完整 Custom Op、pack、verify、CMA/RSS/PSS 与 CPU 净收益，另配对验证共享槽和精确槽的错误处理。[主机构包](../reports/P7-001/20261202-v05-03-pack/summary.md) · [精确 TX 槽](../reports/P7-001/20261202-v05-03-kbuild/summary.md) · [#22](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/22) |
| V05-04 | IN_PROGRESS。冻结独立 U4 v1 N-major 组接口，完成单 B bank 供数、跨组 A 所有权及停机排空，记录独立双投影核验和 XC7Z020 叶综合。 | V05-06a HP0 实测和整机 BRAM、100 MHz route 后评估双 B/K-slice 重叠。M6/M5/HAL、S2MM 帧与原子发布、物理 IRQ 和完整 CPU 净收益待验证。[离线报告](../reports/P4-003/20261202-v05-04-u4/summary.md) · [#23](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/23) |
| V05-05 | IN_PROGRESS。保持 U3 默认 K64。U3 连续 K 未缩短 M6 窗口，U4 单 B 的离线接缝周期减少 16.9%，保留 U4+U5 进入后续集成筛选。当前 U6 叶复测 II=1。 | U4 M6/M5/HAL、S2MM 与整机 100 MHz route 后测实际 HP0、IRQ 和同边界 CPU 净收益，再决定联合配置。U6 跨 work 结果重叠待验证。[单因素回放](../reports/P4-003/20261202-v05-05-pipeline/summary.md) · [#23](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/23) |
| V05-07 | 分析已启动。原图 profile 已给出静态候选初排。 | 节点启用依赖 V05-02/03 的完整调用净收益。 |

### 3.1 当前验证模式：FAST_DEV（所有 V05 任务适用）

用户要求加速开发，当前阶段追求可工作的功能和实际优化收益，不追求产品级 coverage。此节及各任务精简验收覆盖主计划 §15.3 和 TEST_PLAN 的日常执行范围；规格中的数值、协议、所有权、DMA 停写后回收、边界/超时和原子发布等设计硬约束不变。完整 Test ID、历史证据、G0～G5、质量与发布门保留，仅调整何时执行。

**每个任务的默认最小测试包（通常 1～3 个复用用例，不以数量作硬上限）：**

1. CORE_FUNCTIONAL：使用一个真实代表性输入或一组已有固定向量跑通修改后的关键路径；INT32 与独立 Golden 精确对照，检查与变更有关的关键状态/字节/握手。不重复建设 oracle，不重跑所有历史用例；如变更涉及两个不同 shape 或完整 job 的两组，主用例必须涵盖真实工作量和全部输出，不用单 tile 代替整 job。
2. CRITICAL_GUARD：仅当修改直接触及 DMA/内存所有权、发布、复位、CDC、协议或缓存生命周期时，选择一个最能证明新边界的定向检查（必要时少量补充）。例如末组失败不发布且停写后回收；若发现真实越界、错误输出、无法停写或恢复不安全，立即阻止该路径上板/继续启用，保持 CPU/T5 安全回退。不是要求每项都测试异常矩阵。未经验证的故障场景不主动在真实板上注入。
3. PERF_SCREEN：用固定代表性 workload 做旧/新同边界 A/B，功能一致后测关键指标（如 cycles、bytes、IRQ、pack/verify、完整调用或系统 wall），沿用旧有效基线与脚本。确定性 RTL cycle/byte 比较通常一次即可；真实板端性能默认同一 19.114667 s 录音或同一真实算子输入，预热后两轮反序配对 A→B/B→A，保存各轮原始值，主结果 trace-off；仅当方向不一致/收益接近波动时增加少量重复或标 INCONCLUSIVE，不追求 p95/p99、显著性或全套报告。无合理性能指标的纯功能任务记 N/A，缺板则相关实测 NOT_RUN/BLOCKED，不伪造收益。

最小相关构建：PS 改动编译受影响目标（涉及 ARM32/ABI 则实际 ARM32 build）；RTL 改动复用相关 TB 跑定向仿真，OOC 仅在需要判断资源/可行性时做；无需每次小改动都运行综合、实现或上板。准备加载新 bitstream 时，必须有对应的整机实现、基本 DRC/时序/资源和部署身份检查（不能用未验证时序的 bitstream 实测性能）；不变的硬件复用同身份已验证包。独立验证者可复核已有 Golden、简短结果和原始日志，不必重复整个测试套件。只在新增失败、接口风险或性能差异无法判断时扩大测试。

**开发状态与正式门分离：** V05 任务可记 DEV_DONE（核心功能及适用性能筛选完成，记录目标达成/未达），或 DEV_DEFERRED（候选被拒绝/暂缓，有原因及证据）。DEV_DONE 可释放下一任务依赖，但不等于任一完整 Test ID、G0～G5、Issue 或发布门 PASS。必需的真实集成/性能证据缺失则相应子项 BLOCKED，其他工作继续；严禁把 RTL 估算写作 BOARD/PERF PASS。对无收益候选保留开关关闭，不反复优化只为达成全部局部预算。

**后续集中验证（QUALIFICATION_BACKLOG，默认不领取，等待用户另行安排）：** 将每次未跑的需求/Test ID、相关模块/源码、场景和已知风险登记在任务简报的 deferred_tests；统一汇总到 V05-08 的 qualification_backlog.md。后续对冻结的最佳集成快照执行：随机/边界组合、完整协议/AXI/CDC/复位、首中末故障与迟到事件、DMA 超时/取消/同 fd/重启/泄漏、真实 MIC/HP0+HP1 并发与长时稳定、全语料 CER/logits/state、双线程矩阵、多轮正式 BENCH、跨模块全回归与覆盖率。未执行状态 NOT_RUN，不关闭未满足判据的 Issue、不签 release、不将实验包改为 deployable=true。集中阶段由用户启动，不自动追加到本轮任务。

## 4. V05-01：合并后基线、实际 FCLK0 与全模型 profile

- 固定 develop 的源 SHA 和本文 blob，核对 PR #21 合并后 T1～T5、U1～U6 opt-in 参数实际取值、BD 生成入口、M5 ioctl dispatch、HAL profile、M3 生成常量和相关测试清单；确认 `CONTINUOUS_K` 默认关闭及 W4 历史功能未被生产启用。逐项写入候选启用矩阵，原板包证据只在身份匹配时复用。复用现有 cloud checks 与 Golden，仅编译/运行合并后受影响的核心路径；无关大回归留待集中验证。
- 解决 #20：发布镜像/overlay/启动和恢复生命周期明确由 Linux 时钟框架配置 100 MHz；DMA/provider 绑定后读实际父钟、分频及速率，核验 100 MHz 名义值及实现约束，允许已核实的整数舍入 99,999,999 Hz，拒绝 50 MHz/未知/不匹配。当前只做实际加载后回读、错误时钟拒绝的定向检查和一次正常退出/恢复；冷启动、反复重载/重启、#10 overlay 专项进入 backlog。不能只打印目标 XDC 时钟。#20 未满足完整关闭判据则保留 open。
- 原图 CPU_ONLY、同改图 CPU_CUSTOM、T5 HYBRID 使用同音频/线程/频率/优化图与 warm-up，分别记录冷启动、稳态以及各节点/完整 Custom Op。trace 开关不能改变 ORT thread 配置（已有失败记录）；核验实际配置、线程池/affinity、CPU governor/频率、温度和后台负载。CPU_CUSTOM 区分量化 A/Za→INT32 小图和包含量化/反量化/重排的完整调用；内外 session 线程池独立列出，避免误归因。
- Profile 全模型：节点名/op/shape/调用次数、核耗时/完整图 wall/线程重叠、激活/权重/输出字节、尾 tile 和潜在融合。以固定输入、ORT 优化图/映射和非重叠时间账本建立原图临界路径占比；若 profiler 无法可靠取得归因，标区间/TBD 并用受控消融估计。提交候选排序及 Amdahl 预算，说明当前双投影和全整数 GEMM 上限、是否必须迁移其他 CPU 热点。
- 出口：合并后 baseline_manifest、配置开关矩阵、回归记录、CPU profile/候选账本、trace-off 配对和 clock 原始寄存器/日志。无板时只完成 HOST/RTL 等，板门 BLOCKED，禁止宣称 #20 关闭或 E2E PASS；真实时钟不匹配不得启用该 PL 路径。

## 5. V05-02：BTT19 固定组生产候选（首要实现）

复用已通过的 `pl/rtl/dataflow/m7_u3_btt19_group_trial.sv`、独立四组 XSim 和 M3 r3 表；参照已冻结的 [BTT19 合同](../reports/P7-002/20261201-u3-int8/btt19-contract-draft.md)。不能直接把诊断 top 当生产驱动。以现有 `ps/driver/asr_m6_joint_probe.c`、`ps/driver/asr_projection_exec.c`、`ps/pl_hal/linux_projection_backend.cc` 和 M5 UAPI 为边界，先确认实际 dispatch/ownership，版本化合同再实施。

1. 生成同源 BTT19 profile/manifest、四组 selector、M6 ROM、M5/HAL 和独立 oracle；OUT 每个 panel TX 505,952 B，FFN3 133,216 B，各 RX 12,288 B；每个投影两组/24 work、每 Decode 四组/48 work。BTT19 max 524,287 B，核验 IP/DT/provider/BTT 实际参数、无 DRE 对齐、组实际长、guard、CMA 配额和组尾 TLAST；禁用不匹配旧 ABI。UAPI 固定大小及 ARM32 offset 静态断言。
2. 正式组路径：M5 受控输入快照/复用 buffer → S2MM arm → M6 START → MM2S issue → 三方完成、实际长度、tag/generation 与 ACK → 私有 job 聚合；M6 局部退休推进 12 work，只有组末外部 TLAST/DONE。每投影两组全部成功才发布整结果；组内 FILL/HIT 有明确身份，组失败 invalidate 缓存及未发布结果。保持 T5 兼容和原输出顺序。
3. 精简功能测试：复用四组 XSim/板测真实固定向量，核对全部 48 work/12,288 INT32、组尾 TLAST、实际长度、tag/generation 和整 job 输出。新增发布/停写边界用一个受控末组失败或取消用例验证无部分发布、无提前回收（优先 mock/RTL；真实板异常注入仅在具备安全停机能力且为当前集成所必需时做）。实际正常退出须完成 DMA 静止/回调同步与 IRQ 清理。全面非法字段、首中末故障、所有取消时序、迟到/重复事件、背压与同 fd 恢复矩阵进入 backlog；设计合同与 OFFLINE/quarantine 规则不变。
4. 实施整机 100 MHz route（而非 OOC），编译实际 ARM32 driver/HAL、生成绑定的 bitstream/DT/profile、板测四组正向功能及一次正常停机，按 §3.1 做关键保护检查。核对 30 Decode 下每路成功物理 IRQ 120 次（48→4/Decode，12×下降），实际 START、doorbell、内 work、TX/RX 和中断均由独立原始计数重算。不要用 ioctl 数或逻辑 BD 数代替物理 IRQ。
5. 同边界比较 T5 与 BTT19 的组热路径、单投影完整调用/原图系统结果，验证不因超长 DMA buffer、复制或排队回退。输出候选仍 deployable=false，V05-08 也不签 release；待后续集中验证。

## 6. V05-03：Group-aware PS 热路径

在 V05-02 协议冻结后，由单 M5 owner 整合 U1 精确槽；另一 owner 可独立改 M3/M4 pack（`ps/ort_custom_op/fixed_projection_op.cc`），不并行写公共 UAPI/HAL。对当前 T5 与 BTT19 分别记录实际分项，先定位再改变。

- 复用已验证 U2 权重身份与持久 slot；模型初始化冻结节点/shape/hash/布局/scale，静态权重模板只初始化一次，仅更新动态 A/Za 与必要元数据。比较精确容量、模板复用、常驻 cacheable CPU buffer、受控 coherent staging；记录 copy 数、字节和实际缓存属性、读写性能、冷启动/RSS/PSS/CMA。避免 U1 direct scan 的历史回退；DDR 预打包不等于 PL cache，不能把 CPU copy 减少算作 AXIS 流量下降。
- 保留必要 payload/guard/实际长度校验、输入快照、隔离、错误恢复。只有明确诊断/性能模式合同并证明替代措施满足全部安全要求后，才可移除冗余重读。不得直接信任用户虚拟地址或把 CPU cacheable 内存未经 DMA mapping/sync 交 PL。持久 buffer handle、映射、引用计数、所有权、barrier、取消/迟到、DMA 完成后归还均为设计约束；当前定向检查实际被修改的核心生命周期，异常组合后移。
- 对完整 OUT+FFN3 每 Decode（不含冷启动，边界同旧计数）校验目标≤1.55 ms，pack≤2.10 ms，完整 Custom Op 第一预算≤10 ms，最终低于同边界 CPU；历史 50 MHz 旧数字仅供定位，不作新条件的百分比验收分母。分别报告已达到/未达到，不删安全功能凑数字。若某目标不可行，记录保留必要检查的实际成本与替代方案；采用配置依据为完整路径净收益。
- 精简验收：用真实 OUT/FFN3 或直接受影响的 shape，复用独立 bytes/INT64；一次不同动态 A/Za 的 buffer 复用（必要时同形异节点），核对完整 job 结果、当前关键所有权/guard 检查和真实 ARM32 pack/verify/full-op A/B。错长度/guard 组合、低内存、全部取消/迟到、反复分配与泄漏进入 backlog。

## 7. V05-04：A/B 双复用及资源控制

复用 U4 数学 oracle 和已综合存储叶，而非重复研究 A/B 方案。候选以两个 A panel 驻留、一个 B panel 逐 N tile 复用两 M tile 为首选，按 N→M→K；每 tile 累加完整 K。OUT 单 B 原始工作集 116,736 B（114 KiB），双 B 155,648 B（152 KiB）；叶实测 OOC 46 RAMB36+2 RAMB18，器件完整资源预算以实际利用率与完整 route 为准，不能简单加总叶和旧 T5 资源（有替换、复用和物理碎片）。

- 冻结 U4 新表、组包语法、A/B key（节点/shape/权重/输入 generation/M/N/K/Za）、bank credit、读写口、退休/invalidate、N-major→原行优先重排及故障边界。原 BTT19 M-panel 合同不能直接套用 N-major。若需跨组保留 A、分割 B 或改变 group count，版本化身份和原子 job 语义，重新核对每组 BTT19 max、容量、偏移、跨组 cache lifetime；禁止缓存跨 job 未授权复用。四组 IRQ 是旧布局目标，新布局尽力保持≤4；若容量/复用需要更多组，先独立预算总成本、评审并记录例外，不以破坏正确性换数字。
- 单 B bank 先跑功能；结合 V05-06a 及 bank 深度/端口/BRAM 分配/route，比较双 B bank 或 K-slice ping-pong。K 外循环必须明示部分和数量/容量/读写和次序，不接受静默覆盖。考虑 loader 与 compute 完整并行所需的真实 beat/credit；片上每有效拍 16 B A + 16 B B，要求3.2 GB/s 内部供数。比较面积和动态时序，不把叶 OOC 当系统 Fmax。
- 精简验收：一个真实双投影 fixture 核对全部 48 tile/两完整投影 INT64、TX/RX 字节、组与 hit 数、重排及关键缓存换 bank/失效。目标 688,128 B 有效 A+B（旧 PARAM 另加384 B、新 header/padding 单列）；OOC 先筛选 BRAM 可行性，最终采用的配置在实际 100 MHz/HP0 下测 M6、PS、系统 wall 和 PPA。错包/cancel/reset/迟到 RAM、长短 K/尾 tile 全组合进入 backlog；不必为明显无收益的布局做整机 route/板测。

## 8. V05-05：U5/U6 条件联合流水

U5 的连续 K 只在最后有效 K 排空，保留 K64 bank 预取及完整 work 累加语义；U6 保留 credit 结果预读、常 ready 时 AXIS II=1 和 stall 稳定性，评估跨 work result store/计算 overlap。先验证与 V05-02 的组内退休、末 TLAST、tag、cancel、generation 一致；U5 只在新的 feeder 有足够数据时预期收益。若 U4 被阻塞，先测 U3+U6 或 U3+U5 局部对照，不等待无关任务。

按同一快照 feature flags 和真实双投影 fixture 做最小增量 A/B：U3 基线→U3+U4，随后只对有希望的 U5 或 U6 单独开关，必要时测最终组合；已明显无收益的组合不强制运行。核心功能检查完整 Golden、一次相关 bank 边界或 AXIS stall（U5/U6 对应）；记录有效 K fire、drain/供数等待、TX/RX 及 M6 cycles，只有最终可获利组合再做整机 route/板测。K=1/63/64/65/4096 全矩阵、随机背压/取消/末组故障与穷举组合进入 backlog。U5 排空减少、U6 局部改善均不等于系统加速；只启用有可复核增量收益的配置。

## 9. V05-06：带宽诊断与有条件扩展

06a 可与组开发并行，仅使用受控微基准和独立测试工具。用真实组大小或一个代表性大包测 HP0 MM2S、S2MM，再测一次双向；仅当结论依赖并发时补一个代表性 CPU/HP1 负载，不做全 burst/包长/压力矩阵。记录实际 FCLK0、payload bytes、传输时间和有效 GB/s；M6 窗口 TX+RX/时间不等于 HP0 峰值，计数重叠不重复相加。完整并发、p95/p99、频率和 burst 扫描进入 backlog。

06b 仅当已选 U3/U4/U5/U6 在实测中仍由 ready_without_valid 或传输瓶颈主导，且真实 DDR/HP 有余量时，才对独立 150/200 MHz 数据时钟或多 HP 进行最小实验；先评审 CDC、reset/credit、AXI width、DDR 仲裁与实际音频并发，当前仅验证新路径的核心数据传输、真实时钟/CDC 基本约束和采用配置的整机 route、正常停机；完整跨时钟/恢复组合后移。双 HP 共享 DDR，不假定两倍带宽。若系统仍由 CPU/调度/结果回收支配或无实质收益，标 DEFERRED/NOT_NEEDED，保留 64-bit 100 MHz。不得改变 M8 时钟、阵列或 INT8 格式。

## 10. V05-07：全模型可获利节点扩展

V05-01 立即启动排序，实际启用须 V05-02/03 有安全且同边界完整路径净收益。对于每个节点记录原图优化 kernel 和 graph context、完整 CPU / PL 边界，M/N/K、MAC、调用次数、有效 lane 比率、tile padding、量化/反量化、复用收益、TX/RX/组数、PS 复制/调度、资源和模型状态依赖。建立用非重叠临界路径估计的全链收益区间；优先可共享已验证接口的其他 FFN / projection，按实际成本筛选 Conv1（历史 [#11](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/11) 回退）；小 M、小 K、低复用、高输出流量保留 CPU。对剩余非 GEMM 热点先分析 CPU 图/线程/融合开销，不自动开发新核。若覆盖不足，即使现有核心优化完成也不宣称 2×可达。

每次只加入一个节点或一个同构集合；固定生成表、白名单、ABI/manifest，复用独立 INT64 对照代表性真实节点输入及全部输出，并用一段固定录音核对 partial/final、样本边界和完整路径 A/B。新节点完整调用目标≥1.25×同边界优化 CPU，且原图端到端筛选不回退；不满足则不启用。CPU_CUSTOM 用于必要归因，不要求每轮全部三路复跑。全量 logits/state、CER、多语料/线程/质量与异常矩阵进入 backlog。更新实际白名单、收益预算、失败/排除清单，不改模型权重/精度，不引入运行时动态分区。

## 11. V05-08：快速开发阶段出口（非正式发布验收）

**以下为本轮工程门槛/目标而非已有实测。** 固定双投影诊断指标与扩大白名单后的全模型指标分别报告，不能将两个 workload 的 MAC/bytes/IRQ 混用。

| 指标 | v0.5 判据 |
|---|---|
| 部署身份 | 实际 100 MHz，driver/bitstream/DT/profile/model hash 匹配；实际时钟及身份匹配的核心检查；#20 完整关闭条件另验 |
| BTT19 T5 布局 | 48 内 work、4 外 START、各路物理成功 IRQ 4/Decode；完整 job 正确 |
| U4 布局（如采用） | 裸 TX 688,128 B；实际 PARAM/header/padding 单列；组数与新表一致 |
| PS 热路径 | verify≤1.55 ms/Decode、pack≤2.10 ms/Decode、完整 Custom Op≤10 ms 第一预算；最终同边界净收益，保留安全，未达需取舍报告 |
| M6 有效利用率 | ≥65% 为 U4/流水优化目标，不是无条件发布门；同双投影实际 MAC/(256×M6 cycles)；group 间 wall 另列 |
| 局部净收益 | 同边界完整 CPU/PL cost，超过配对噪声；新节点目标≥1.25× |
| 系统性能筛选目标 | 原图 CPU_ONLY / HYBRID 同边界时间比≥1.05×，两轮方向一致；1.2× 为进阶目标；不等于正式统计签核 |
| 长期目标 | 完整 ASR 2×、离线 RTF≤1、实时 MIC 无持续积压；未达不虚报 |
| 数值/功能 | 代表性真实输入全部 INT32 零错误，固定录音转录/样本边界一致；完整 FP32/logits/state/token/CER 质量门后移 |
| PPA | XC7Z020 整机实际资源合法，DSP 不增加（192），100 MHz WNS/WHS≥0，TNS/THS=0，无未约束功能路径；记录 LUT/FF/BRAM/CDC/DRC |
| 故障与资源 | 基本正常停机、关键保护与无明显资源异常；完整故障恢复、CMA/RSS/PSS、实麦零丢样门后移，原 #1～#4/#10/#11 判据不降低 |

**本轮出口测试：** 对最佳集成快照，用一段已知 19.114667 s 录音（如确有必要，加一段短录音）做 CPU_ONLY 与 HYBRID 两轮反序配对，预热、同模型/线程/时钟、trace-off，记录时间、转录/样本边界、RTF 筛选值和实际 IRQ；CPU_CUSTOM/trace-on 仅用于必要归因。核对采用 bitstream 的整机资源与时序、正常启动/退出；不强制在本轮执行全部 G0～G5、多语料/长时 MIC 或完整故障回归。若收益小于波动，标 INCONCLUSIVE 并记录，不用不断扩大统计实验拖慢开发。1.05×仍是阶段技术目标，未达到时如实记录实际收益和瓶颈；功能可用但性能未达的候选可交付 develop，但不作为已达标性能版本。V05-08 完成即交接最佳候选和集中验证 backlog；不自动进入 QUALIFICATION。

**后续正式验证（保留原门）：** 冻结集成版本、至少三段固定录音、每输入/配置至少五轮交错配对，按 BENCH-001～006 及现有 1/2 线程、TBD-08/09、G0～G5、完整质量与实际 MIC 稳定性验收；正式统计与收益超噪声判据预先冻结。测试计划和需求追踪均保持原义，只有各完整门实际满足时才标 PASS/关闭 Issue。发布前必须完成适用的全量功能、故障恢复、PPA、资源、精度与性能签核。用户未安排集中验证前，不将候选置为 deployable=true、不移动 release；不因目标未达自动切换 INT4。

## 12. Agent 开工、证据与交接

先读 AGENTS、本文、任务直依赖的规格和报告。在干净工作区固定当前 develop 的 plan/source，若有后续提交则审阅差异、重新冻结受影响基线，不从 main 的旧计划领取。以下命令只用于读取与独立验证，不创建新长期分支：

~~~bash
git fetch origin main develop
plan_commit=$(git rev-parse origin/develop)
source_commit=$plan_commit
git merge-base --is-ancestor 67d6fb43106c9834177ffddaca436fcc656913f2 "$source_commit" || exit 1
git show "$plan_commit:docs/DEVELOPMENT_PLAN_V0.5.md"
git rev-parse "$plan_commit:docs/DEVELOPMENT_PLAN_V0.5.md"
git status --short
# 独立验证；先选不冲突的路径，并确认已有工作区不被覆盖
git worktree add --detach "../ASR-v05-verify-$(date -u +%Y%m%dT%H%M%SZ)" "$source_commit"
~~~

主 Agent 管任务 ledger、单一共享写域 owner、集成及技术裁决；通常最多两个子 Agent，开发/独立验证分开。首批领取：V05-01（集成与 profile）和 02 合同审阅；01 冻结后启动 02 实现/03 pack 或 06a 独立测量（同一时刻最多两名子 Agent，硬件测试串行独占板卡）。03 driver 和 02 共享写域串行，04/05 同样由唯一 owner 集成。功能与独立 oracle 分开，不能用被测 packer 作为唯一参考。后续只在 develop 经过审查顺序提交；不自动重置/强推或创建 codex/*；main PR/release 另经门签收。

每个任务在 `reports/<既有P工作包>/<YYYYMMDD>-v05-<任务号>-<run_id>/` 只需一份精简 summary.md + manifest.json（复用脚本输出，不重复撰写评审报告）：source/plan SHA、相关输入/Golden/部署身份、改动、复跑命令、核心用例结果、A/B 原始数字、已知问题、deferred_tests（Test ID/场景/理由/后续集中验证）、下一步。HOST_FUNCTIONAL/RTL/SYNTH/ROUTE/BOARD/PERF/QUALITY 仅记录实际范围的 PASS/FAIL/NOT_RUN/BLOCKED/N/A；未跑的完整 Test ID 仍 NOT_RUN，任务单独 DEV_DONE/DEV_DEFERRED。原始日志及现有 checker 留存，不重复人工整理大篇幅报告。主 Agent 更新任务 ledger，V05-08 汇总 backlog；不改历史报告、不因精简测试关闭未满足门的 Issue。连续两轮无增量证据、关键合同冲突或性能差异无法判断才升级裁决。

**交付定义：** v0.5 FAST_DEV 以核心功能可用、实际性能结果和最小证据为开发交付，后续 QUALIFICATION_BACKLOG 等待用户安排。本次只修改测试排程与门的执行时机，不改变架构/设计硬约束，不新增测试 PASS 或发布状态。
