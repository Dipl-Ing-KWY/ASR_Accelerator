# ASR Accelerator v0.5 — INT8 系统级集成与性能突破

**日期：** 2026-12-02（Europe/Berlin）  
**状态：** ACTIVE / 任务待领取；本文为当前 P4/P7 加速优化唯一排程入口，替代旧 U0～U8 的重复领取。  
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
| V05-01 | P0 | 无 | 集成/P3-001/P7-001；部署、clock、测试工具 | 合并后可重现 T5 与三路基线；#20 按关闭判据；全模型 profile 初版 |
| V05-02 | P0 | 01 冻结合同/基线 | M5/M6/M7、M3、P4-005/P7-002；单集成 owner | BTT19 四组整机 route、48 work、物理 IRQ 各4、全 job 原子发布及实板负例 |
| V05-03 | P0 | 01；02 接口冻结，最终验收依赖02 | M3/M4 pack、M5 staging/HAL | Group 热路径降低；精确槽、静态池和安全验证，不回退 |
| V05-06a | P0 | 01 | P3-001/P7-001；独立带宽测试 | HP0 真实方向/并发矩阵，周期与字节闭合 |
| V05-04 | P1 | 02 稳定合同，06a 提供带宽 | M3/M7/P4-003 | A/B 双复用完整候选；独立 byte/INT32、route/板测及收益取舍 |
| V05-05 | P1 | 02；04 候选可测 | M7/M8/P4-001/P4-003 | U5/U6 单因素与组合 A/B；择优保留 |
| V05-06b | P2/CONDITIONAL | 04/05、06a | P3/P4/P7 集成 | 带宽扩展有实测收益或有证据 DEFERRED |
| V05-07 | P1 | 01 profile 可并行；启用依赖02/03 局部净收益 | M3/M4/M5/P7 | 有收益的静态白名单及独立新节点数值/系统配对 |
| V05-08 | P0 发布门 | 已选候选；所有影响的门 | 独立验证/P7-003/集成 | 多语料净加速、G0～G5 影响项、PPA、实麦、恢复；未通过不得 release |

全部 V05 任务初始 NOT_STARTED；旧 U 项分范围继承证据，不重置为未开发。V05-06b 可明确 NOT_NEEDED，V05-04/05 可记录 FAIL/DEFERRED 并保留更优候选，不为了完成表格而把无收益实验纳入生产。V05-07 分析可以先做，实际扩展仅在基础完整路径安全且具备净收益后启用。

## 4. V05-01：合并后基线、实际 FCLK0 与全模型 profile

- 固定 develop 的源 SHA 和本文 blob，核对 PR #21 合并后 T1～T5、U1～U6 opt-in 参数实际取值、BD 生成入口、M5 ioctl dispatch、HAL profile、M3 生成常量和相关测试清单；确认 `CONTINUOUS_K` 默认关闭及 W4 历史功能未被生产启用。逐项写入候选启用矩阵，原板包证据只在身份匹配时复用。主机/ARM32 构建、现行 cloud checks、受影响 RTL 和冻结 Golden 回归；合并修改影响过的路径必须复跑。
- 解决 #20：发布镜像/overlay/启动和恢复生命周期明确由 Linux 时钟框架配置 100 MHz；DMA/provider 绑定后读实际父钟、分频及速率，核验 100 MHz 名义值及实现约束，允许已核实的整数舍入 99,999,999 Hz，拒绝 50 MHz/未知/不匹配。测试冷启动、重载、错误时钟拒绝、恢复与重启；不能只打印目标 XDC 时钟。恢复原已签核安全状态；#10 overlay 警告单独核对。
- 原图 CPU_ONLY、同改图 CPU_CUSTOM、T5 HYBRID 使用同音频/线程/频率/优化图与 warm-up，分别记录冷启动、稳态以及各节点/完整 Custom Op。trace 开关不能改变 ORT thread 配置（已有失败记录）；核验实际配置、线程池/affinity、CPU governor/频率、温度和后台负载。CPU_CUSTOM 区分量化 A/Za→INT32 小图和包含量化/反量化/重排的完整调用；内外 session 线程池独立列出，避免误归因。
- Profile 全模型：节点名/op/shape/调用次数、核耗时/完整图 wall/线程重叠、激活/权重/输出字节、尾 tile 和潜在融合。以固定输入、ORT 优化图/映射和非重叠时间账本建立原图临界路径占比；若 profiler 无法可靠取得归因，标区间/TBD 并用受控消融估计。提交候选排序及 Amdahl 预算，说明当前双投影和全整数 GEMM 上限、是否必须迁移其他 CPU 热点。
- 出口：合并后 baseline_manifest、配置开关矩阵、回归记录、CPU profile/候选账本、trace-off 配对和 clock 原始寄存器/日志。无板时只完成 HOST/RTL 等，板门 BLOCKED，禁止宣称 #20 关闭或 E2E PASS。

## 5. V05-02：BTT19 固定组生产候选（首要实现）

复用已通过的 `pl/rtl/dataflow/m7_u3_btt19_group_trial.sv`、独立四组 XSim 和 M3 r3 表；参照已冻结的 [BTT19 合同](../reports/P7-002/20261201-u3-int8/btt19-contract-draft.md)。不能直接把诊断 top 当生产驱动。以现有 `ps/driver/asr_m6_joint_probe.c`、`ps/driver/asr_projection_exec.c`、`ps/pl_hal/linux_projection_backend.cc` 和 M5 UAPI 为边界，先确认实际 dispatch/ownership，版本化合同再实施。

1. 生成同源 BTT19 profile/manifest、四组 selector、M6 ROM、M5/HAL 和独立 oracle；OUT 每个 panel TX 505,952 B，FFN3 133,216 B，各 RX 12,288 B；每个投影两组/24 work、每 Decode 四组/48 work。BTT19 max 524,287 B，核验 IP/DT/provider/BTT 实际参数、无 DRE 对齐、组实际长、guard、CMA 配额和组尾 TLAST；禁用不匹配旧 ABI。UAPI 固定大小及 ARM32 offset 静态断言。
2. 正式组路径：M5 受控输入快照/复用 buffer → S2MM arm → M6 START → MM2S issue → 三方完成、实际长度、tag/generation 与 ACK → 私有 job 聚合；M6 局部退休推进 12 work，只有组末外部 TLAST/DONE。每投影两组全部成功才发布整结果；组内 FILL/HIT 有明确身份，组失败 invalidate 缓存及未发布结果。保持 T5 兼容和原输出顺序。
3. 独立正负例：全部 48 work/12,288 INT32 对照 INT64；非法 selector/版本/长度/偏移/TKEEP/TLAST/尾拍额外数据；首/中/末 work fault、第二组失败、任意边沿 cancel、重复/迟到/前代事件、输出背压、复位及同 fd 重试；不得部分发布。实际 DMA 停写/回调和 IRQ 排空证明、缓存和 buffer 隔离，恢复失败进入 OFFLINE/quarantine。只有确证静止才回收。
4. 实施整机 100 MHz route（而非 OOC），编译实际 ARM32 driver/HAL、生成绑定的 bitstream/DT/profile、独立板测四组和故障。核对 30 Decode 下每路成功物理 IRQ 120 次（48→4/Decode，12×下降），实际 START、doorbell、内 work、TX/RX 和中断均由独立原始计数重算。不要用 ioctl 数或逻辑 BD 数代替物理 IRQ。
5. 同边界比较 T5 与 BTT19 的组热路径、单投影完整调用/原图系统结果，验证不因超长 DMA buffer、复制或排队回退。输出候选仍 deployable=false，直到 V05-08。

## 6. V05-03：Group-aware PS 热路径

在 V05-02 协议冻结后，由单 M5 owner 整合 U1 精确槽；另一 owner 可独立改 M3/M4 pack（`ps/ort_custom_op/fixed_projection_op.cc`），不并行写公共 UAPI/HAL。对当前 T5 与 BTT19 分别记录实际分项，先定位再改变。

- 复用已验证 U2 权重身份与持久 slot；模型初始化冻结节点/shape/hash/布局/scale，静态权重模板只初始化一次，仅更新动态 A/Za 与必要元数据。比较精确容量、模板复用、常驻 cacheable CPU buffer、受控 coherent staging；记录 copy 数、字节和实际缓存属性、读写性能、冷启动/RSS/PSS/CMA。避免 U1 direct scan 的历史回退；DDR 预打包不等于 PL cache，不能把 CPU copy 减少算作 AXIS 流量下降。
- 保留必要 payload/guard/实际长度校验、输入快照、隔离、错误恢复。只有明确诊断/性能模式合同并证明替代措施满足全部安全要求后，才可移除冗余重读。不得直接信任用户虚拟地址或把 CPU cacheable 内存未经 DMA mapping/sync 交 PL。持久 buffer handle、映射、引用计数、所有权、barrier、取消/迟到、DMA 完成后归还全部验证。
- 对完整 OUT+FFN3 每 Decode（不含冷启动，边界同旧计数）校验目标≤1.55 ms，pack≤2.10 ms，完整 Custom Op 第一预算≤10 ms，最终低于同边界 CPU；历史 50 MHz 旧数字仅供定位，不作新条件的百分比验收分母。分别报告已达到/未达到，不删安全功能凑数字。若某目标不可行，记录保留必要检查的实际成本与替代方案；采用配置依据为完整路径净收益。
- 验收：独立 bytes/INT64、交替输入及同形异节点、取消失败、同 fd 重试、错长度/guard 注入、低内存/分配失败、缓存同步和泄漏；ARM32 真实模型 trace-off/trace-on 配对，实测 PS 热路径、内存余量及完整 job 发布。

## 7. V05-04：A/B 双复用及资源控制

复用 U4 数学 oracle 和已综合存储叶，而非重复研究 A/B 方案。候选以两个 A panel 驻留、一个 B panel 逐 N tile 复用两 M tile 为首选，按 N→M→K；每 tile 累加完整 K。OUT 单 B 原始工作集 116,736 B（114 KiB），双 B 155,648 B（152 KiB）；叶实测 OOC 46 RAMB36+2 RAMB18，器件完整资源预算以实际利用率与完整 route 为准，不能简单加总叶和旧 T5 资源（有替换、复用和物理碎片）。

- 冻结 U4 新表、组包语法、A/B key（节点/shape/权重/输入 generation/M/N/K/Za）、bank credit、读写口、退休/invalidate、N-major→原行优先重排及故障边界。原 BTT19 M-panel 合同不能直接套用 N-major。若需跨组保留 A、分割 B 或改变 group count，版本化身份和原子 job 语义，重新核对每组 BTT19 max、容量、偏移、跨组 cache lifetime；禁止缓存跨 job 未授权复用。四组 IRQ 是旧布局目标，新布局尽力保持≤4；若容量/复用需要更多组，先独立预算总成本、评审并记录例外，不以破坏正确性换数字。
- 单 B bank 先跑功能；结合 V05-06a 及 bank 深度/端口/BRAM 分配/route，比较双 B bank 或 K-slice ping-pong。K 外循环必须明示部分和数量/容量/读写和次序，不接受静默覆盖。考虑 loader 与 compute 完整并行所需的真实 beat/credit；片上每有效拍 16 B A + 16 B B，要求3.2 GB/s 内部供数。比较面积和动态时序，不把叶 OOC 当系统 Fmax。
- 验收：48 tile/两完整投影逐值 INT64，实际 TX/RX 字节、组与 hit 数、重排、错包/cancel/reset/迟到 RAM、长短 K/尾 tile；保持原输出和数值精度。目标 688,128 B 有效 A+B（旧 PARAM 另加384 B、新 header/padding 单列）；在真实 HP0 与实际 100 MHz 下测完整 M6、PS、系统 wall 和 PPA。优选能提供净收益且资源可路由的方案；达不到则回退 T5/U3 并记录原因。

## 8. V05-05：U5/U6 条件联合流水

U5 的连续 K 只在最后有效 K 排空，保留 K64 bank 预取及完整 work 累加语义；U6 保留 credit 结果预读、常 ready 时 AXIS II=1 和 stall 稳定性，评估跨 work result store/计算 overlap。先验证与 V05-02 的组内退休、末 TLAST、tag、cancel、generation 一致；U5 只在新的 feeder 有足够数据时预期收益。若 U4 被阻塞，先测 U3+U6 或 U3+U5 局部对照，不等待无关任务。

按同一快照 feature flags（不改变数值/shape/模型/频率）比较：A=U3；B=U3+U4；C=B+U5；D=B+U6；E=B+U5+U6；另测 U3+U6 必要的隔离收益。报告 K=1/63/64/65/4096、尾 tile、连续 II/银行边界、随机背压/取消/最后组故障与全 work Golden。统计 73,728 有效 K fire、drain/空闲/ready_without_valid、RAM inflight、TX/RX fire/stall、真实 M6/完整调用/route/系统收益。U5 排空减少不等于 wall 改善；U6 局部减少约4.75% 不等于端到端加速。只有增量收益超过噪声且无功能/PPA 回退才启用；保留开关与拒绝结果。

## 9. V05-06：带宽诊断与有条件扩展

06a 可与组开发并行，仅使用受控微基准和独立测试工具。实测 HP0 MM2S、S2MM、双向、不同 BTT/包长/burst、连续大包，空载和 CPU/实际音频 HP1 并发；记录 payload/beat、有效带宽、DDR 争用、p50/p95/样本数、音频 discontinuity、温度及实读时钟。M6 总窗口中的 TX+RX/时间不是 HP0 峰值；主机计时与 PL cycle 分开，观测重叠区间不重复相加。明确 U0 计数器 64-bit 原子快照、清零/wrap 与 work/group/job 相位账本。

06b 仅当已选 U3/U4/U5/U6 在实测中仍由 ready_without_valid 或传输瓶颈主导，且真实 DDR/HP 有余量时，才对独立 150/200 MHz 数据时钟或多 HP 进行最小实验；先评审 CDC、reset/credit、AXI width、DDR 仲裁与实际音频并发，所有相应 BD/DT/provider/route/恢复重验。双 HP 共享 DDR，不假定两倍带宽。若系统仍由 CPU/调度/结果回收支配或无实质收益，标 DEFERRED/NOT_NEEDED，保留 64-bit 100 MHz。不得改变 M8 时钟、阵列或 INT8 格式。

## 10. V05-07：全模型可获利节点扩展

V05-01 立即启动排序，实际启用须 V05-02/03 有安全且同边界完整路径净收益。对于每个节点记录原图优化 kernel 和 graph context、完整 CPU / PL 边界，M/N/K、MAC、调用次数、有效 lane 比率、tile padding、量化/反量化、复用收益、TX/RX/组数、PS 复制/调度、资源和模型状态依赖。建立用非重叠临界路径估计的全链收益区间；优先可共享已验证接口的其他 FFN / projection，按实际成本筛选 Conv1（历史 [#11](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/11) 回退）；小 M、小 K、低复用、高输出流量保留 CPU。对剩余非 GEMM 热点先分析 CPU 图/线程/融合开销，不自动开发新核。若覆盖不足，即使现有核心优化完成也不宣称 2×可达。

每次只加入一个节点或一个同构集合；固定生成表、白名单、ABI/manifest、独立 INT64、FP32 量化/反量化规则、logits/state/token/partial/final 与样本边界等价。新节点完整调用目标≥1.25×同边界优化 CPU，且原图端到端不能回退；不满足则不启用。对原图/CPU_CUSTOM/HYBRID 做相同线程和输入的配对，区分图融合/内外线程池影响。更新实际白名单、收益预算、失败/排除清单和原有需求追踪，不改模型权重/精度，不引入运行时动态分区。

## 11. V05-08：阶段性能及发布验收

**以下为本轮工程门槛/目标而非已有实测。** 固定双投影诊断指标与扩大白名单后的全模型指标分别报告，不能将两个 workload 的 MAC/bytes/IRQ 混用。

| 指标 | v0.5 判据 |
|---|---|
| 部署身份 | 实际 100 MHz，driver/bitstream/DT/profile/model hash 匹配；#20 关闭条件全满足 |
| BTT19 T5 布局 | 48 内 work、4 外 START、各路物理成功 IRQ 4/Decode；完整 job 正确 |
| U4 布局（如采用） | 裸 TX 688,128 B；实际 PARAM/header/padding 单列；组数与新表一致 |
| PS 热路径 | verify≤1.55 ms/Decode、pack≤2.10 ms/Decode、完整 Custom Op≤10 ms 第一预算；最终同边界净收益，保留安全，未达需取舍报告 |
| M6 有效利用率 | ≥65% 为 U4/流水优化目标，不是无条件发布门；同双投影实际 MAC/(256×M6 cycles)；group 间 wall 另列 |
| 局部净收益 | 同边界完整 CPU/PL cost，超过配对噪声；新节点目标≥1.25× |
| 最低系统性能门 | 原图 CPU_ONLY / HYBRID 配对总服务时间 ≥1.05× 且收益稳定；1.2× 为进阶目标 |
| 长期目标 | 完整 ASR 2×、离线 RTF≤1、实时 MIC 无持续积压；未达不虚报 |
| 数值/功能 | 独立 INT32 零错误，约定 FP32/logits/state/token/转录/样本边界与质量门无回退 |
| PPA | XC7Z020 整机实际资源合法，DSP 不增加（192），100 MHz WNS/WHS≥0，TNS/THS=0，无未约束功能路径；记录 LUT/FF/BRAM/CDC/DRC |
| 故障与资源 | 真 DMA 停写、隔离和恢复，CMA/RSS/PSS/音频零丢样按既有门；不得降低 #1～#4/#10/#11 门槛 |

正式性能：至少三段固定录音（应包含已知 19.115 s 与不同长度、含静音/尾处理），每输入每配置至少五轮交错配对（先冻结语料哈希、运行顺序与统计方法；1/2线程各按现行 BENCH 规定报告，双线程作为主目标且不能与单线程分母混用）；trace-off 主结果、trace-on 归因。按 BENCH-001/004 计算总服务时间比与加权 RTF，记录每条、配对比/差、均值/中位及范围，p95/p99 样本不足明确标注；按预先声明的配对 bootstrap 或保守重复判据验证收益超噪声（例如配对收益区间下界>1），必要时增加 N。报告全图质量、首/末结果、队列/backlog、内存、实际 IRQ、温度与频率。实际 MIC 运行时长、声源、延迟/丢样、CMA 阈值必须按已有 G0～G5/TBD 在正式测试前冻结，不能拿录音回放代替 MIC 真实实时。通过受影响的 T-ARCH/DMA/CTRL/DATA/COMPUTE/INTEG/RUNTIME/E2E/PERF、BENCH-001～006 及相关音频/串口/TTS 共用资源回归；保留原门和 traceability。

v0.5 最低性能门≥1.05×是新增建议工程门，不降低已有 G0～G5 或质量/恢复门；1.2×和65%均为进阶优化预算。若只得到可重复的 1.00～1.05×、或局部净收益但系统不达标，记录真实结果、仍标 PERF 门未达/待裁定，保留最佳安全候选与 CPU 回退，报告覆盖率及下一步（不自动启用 INT4）。功能通过但性能失败仍可提交 develop；不得把实验候选置为 deployable=true 或移动 release。仅由用户/发布责任人按 AGENTS.md 签收后推进 release。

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

每个任务在 `reports/<既有P工作包>/<YYYYMMDD>-v05-<任务号>-<run_id>/` 写 summary.md、manifest.json、复跑命令、原始测试/计数/时间/日志/资源/route/board/quality、独立 checker、source/plan/spec/model/pack/table/input/Golden/driver/DT/bitstream/tool hash 和配置开关。单独列 HOST_FUNCTIONAL/RTL/SYNTH/ROUTE/BOARD/PERF/QUALITY 的 PASS/FAIL/NOT_RUN/BLOCKED/N/A；未执行不得填 PASS。记录为何启用/拒绝候选、Issue 链接、剩余门、后续 owner；更新 reports/README.md、需求追踪与本文任务 ledger（不改历史报告）。发现新风险登记 Issue，#20 优先，#3/#11/#1/#2/#4/#10 继续按原判据，#17/#18 历史任务不领取。连续两轮无增量证据、数值/接口冲突或性能预算不闭合时交技术/架构裁决。无板或 Vivado 仅阻塞对应门，继续 HOST、独立参考和可执行 RTL，不模拟宣称板测。

**交付定义：** 本次文档提交只改变排程与入口，未执行新 RTL/驱动/板测、未更改发布状态。下一阶段以 V05-01 的冻结报告和 V05-02 的完整 group 实现为首个交付包；保留旧 U0～U8 作为详细设计和证据参考。
