# INT4 下一阶段设计发布记录

日期：2026-11-29（Europe/Berlin）  
性质：文档设计与历史证据复核，deployable=false。

## 请求与评估范围

用户要求重新查看最新加速核，规划超过纯 CPU 的下一阶段，并明确将 INT4 作为端侧优化重点。前一轮用户已要求把计划放在 GitHub 供 agent 执行。

本次读取全部可见分支及关键 RTL、Linux/HAL/Custom Op、板测与模型 profile。发布前发现并复核最新实现分支 53c3208664c4cd798eaae8079f2c6589ed9feb2d（f319 后 48 个提交）；main 的父基线为 991af3d7bc8865ea46f7a1d227a4ef09f8a557be（前一轮计划）。已将 T0a/T3/T5、最新同源码流式配对和 R2 时序纳入最终计划，撤销初稿的“暂无新进展”判断，不要求重做已完成工作。历史报告内部的源文件哈希/实验身份仍是其测量依据。

## 交付与设计决策

- 新增 [INT4 设计与 I0～I7 执行计划](../../../docs/ACCELERATOR_INT4_NEXT_PHASE_PLAN.md)。
- 同步 README、主开发计划 §17/26/27、目录入口及前一轮吞吐计划，消除 T1/T3 优先与当前 W4 主线的冲突。
- 当前 W8 系统基线是 53c 的 T5：完整 Custom Op 2.244→1.253 s、TX少45.8%，最新CPU/T5 Decode为26.095/27.234 s，仍差约1.140 s；仅M6窗口为64.152 ms，HAL gather已消除。
- W4A8 为主线；16×16/16×32 以约 96/192 个配对乘法 DSP 预算比较端侧资源与完整调用；W4A4 另立数值与质量门。
- W4首个系统继承T5 A复用；16×16无复用候选反而比当前W8多传491,520 B，不能当作唯一系统对照。T5全64位generation、匹配退休、独立STOPPING失效以及provider启动顺序保留并按组合同扩展。
- 紧凑权重必须贯穿部署产物、常驻内存、DMA、M7 和 M8；24 bit 仅为受约束的内部累加，外部结果维持显式符号扩展的 INT32。
- 引入有界固定组执行、作业内复用和结果流水；优先评估 Simple 组合包，必要时再选择 SG。19-bit BTT 是新 profile 的试验设计，不是已部署能力。
- 对照原模型优化 CPU、同一 W4 优化 CPU 与真实 PL W4；CER 退化门与后端等价门独立，按完整调用与原图端到端结果决定白名单。
- 对全张量动态量化和 912 KiB 中间激活的限制明确约束，不把小面板缓存当成已解决精确融合。

## 独立评审与修订

asr_architecture（gpt-6.2-astra / high）复核资源预算、字节数、组次数、Amdahl 口径、W4 质量与 Conv2 全张量依赖。结论：无架构阻断；要求补齐同一 W4 后端的 logits、全部流式状态、token、partial/final 和样本边界比较，以及质量统计样本量的限制。均已加入。

asr_technical_review（gpt-6.2-sol / high）独立读取实际驱动、HAL、工作表、M6/M7/M8 和历史计时，复算紧凑输入与结果阶段。结论：无数值阻断；要求显式 W4 signed/Zb=0、内部累加与公共结果宽度分离、组合包 TKEEP/奇数尾部合同、实际 RX 长度与接收容量区分，以及 packed initializer schema。均已加入。

两位评审随后再次检查53c增量、最新原始配对、RTL/PS差异，确认W4计算核未变、T5复用和HAL直接提交已完成；补入FP64量化次序、缓存局部退休与整个job发布的区别。

[预算复算 JSON](performance_budget.json) 保存固定 shape、公式、两种阵列、分组字节、结果阶段、累加界与历史诊断；其中数字标记 DERIVED_NOT_MEASURED。没有产生新的硬件性能数值。

## 验证范围

本轮完成文档来源核对、独立评审、Python 整数预算复算、Markdown 路径和不可变源码链接核验。具体检查结果及文件哈希见 [manifest.json](manifest.json)。

没有改动 RTL、驱动、模型、运行时、BD 或设备树。新候选的 HOST_FUNCTIONAL、RTL、SYNTH、ROUTE、BOARD、PERF、QUALITY 均为 NOT_RUN。文档评审通过不构成任何新候选的部署或性能通过。

关联已有 [#17](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/17)、[#18](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/18)、[#11](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/11)、[#3](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/3)，本次不改变其状态。
