# ASR Accelerator 加速核心吞吐评估与实施计划

评估日期：2026年11月28日（Europe/Berlin）；仓库归档：2026年11月29日。

执行入口：[加速核心吞吐优化执行计划](../ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md)。本文保存评估、历史证据与推导；任务依赖、写入范围、状态和本轮验收以执行计划为准。

评审基准：`codex/ps-serial-prototype` 分支的 `f31900ec87253cde0116c096d45abaf54305257a`。默认分支 `main` 当时位于 `68fedf9817bde693e6ac3b7ded8fa589ce3e2e50`，尚未包含这轮 W4A8 提频实验。本计划以最新实验 RTL 和原始布局布线报告为准，以较早的实板 W8 数据解释完整系统瓶颈。

## 1 结论与实施方向

现有设计已经具备正确的分片累加、DSP 双路 W4 乘积、连续 K 向量流水和异常处理基础。下一轮应把工作重点放在三个地方：

1. **M8 时序：将集中式逐 MAC 校验到整个阵列累加器写使能的控制网络局部化。** 现阶段最慢路径主要是控制和布线，继续单独加深乘法流水或改比较器表达式的收益已接近耗尽。
2. **M7 吞吐：把串行装载改为可复用、可重叠的供数。** 首先将已经验证过的 8×8 双缓冲方法参数化用于 16×16；随后接通 16×32 W4 的真实 nibble 传输，再缓存 A panel。只增加阵列峰值或核心频率不会消除 64-bit 输入瓶颈。
3. **M5/M6 系统效率：减少实际逐 work 启动、等待和退休。** 已有 ioctl 批量化没有减少硬件 work 数与三路中断，不能代替硬件按组执行及 DMA 描述符链。

建议保留 **16×16 W8A8、100 MHz 的已板测配置**作为系统对照，推进 **16×32 W4A8 的独立候选**。W4 引入新的量化结果，不能把 W8 与 W4 的速度差直接当作等精度 RTL 优化收益。短期先争取同频下的有效吞吐改善；150 MHz 可作为实现检查点，160 MHz 作为明确的完整实现目标。200 MHz 的 OOC 综合结果不作为发布承诺。

当前需要的是一轮有边界的结构调整：局部控制、缓冲复用和批量执行。无需先改成更大的阵列，也无需建立动态算子调度器。

## 2 当前设计和证据边界

| 对象 | 结构与配置 | 已有证据 |
|---|---|---|
| 已上板 W8 基线 | 16×16；U8 激活减标量 Za，S8 权重；INT32 累加；K64；64-bit AXIS；100 MHz | 两个固定投影的真实 DMA、完整回放与实麦联合验证 |
| 当前 W4 候选 | 16×32 广播阵列；12 行 DSP、4 行 LUT；每 DSP 两路 W4 乘积；192 DSP；每列独立 fabric 累加 | 独立整数 Golden、流水和故障仿真、OOC 综合与布局布线 |
| 高频配置 | `WEIGHT_MODE=2`，`W4_EXTRA_PIPELINE=1`，`W4_TILE_PIPELINE=1`；D=3；K64；总 K≤4096 | 160 MHz 路由后仍有 setup 违例 |
| W4 系统接入 | M8 每权重仍收一个符号扩展字节；紧凑权重包已做主机打包/回读 | M7 nibble 解包、完整参数贯穿、DMA/运行时和流式质量仍需验收 |

16×32 W4 配置已不是传统的逐 PE 传递 A/B 的空间脉动数据通路。它使用广播操作数和并行输出驻留累加，因此不应继续用“阵列行数+列数”的波前延迟直接解释其片内行为。

证据：[W4 算术及接口合同](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/docs/spec/implementation/M8_W4A8_BROADCAST_CANDIDATE.md)、[W4 阵列 RTL](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/pl/rtl/compute/m8_w4_broadcast_array.sv)、[16×16 系统合同](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/docs/spec/implementation/M5_NAVIGATOR_16X16_REPLAY_CANDIDATE.md)、[16×16 实麦联合验证](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-006/20261126-mic16-hybrid/summary.md)。

## 3 提频失败的直接原因

### 3.1 原始布局布线结果

以下均为同一器件 `xc7z020clg400-2`、6.250 ns 内部时钟约束下的不同候选网表。

| 候选 | 路由后 WNS | 关键路径 |
|---|---:|---|
| 原两拍实现 | −2.012 ns | 配置寄存器 → 合法性判断 → 累加器 CE |
| 三拍贡献流水、描述符预检、配对权重预打包 | −0.578 ns | 序号/计数判断 → 冲刷逻辑 → 累加器 CE |
| 当前第五轮，仅拆分序号比较 | **−0.310 ns** | tag → 身份检查 → 冲刷逻辑 → 累加器 CE |
| 第六轮，64 位身份比较均拆 LUT | −0.332 ns | slice → 身份检查 → 累加器 CE |

当前候选 TNS 为 −22.151 ns，失败端点 288 个，WHS 为 +0.098 ns。最慢数据路径长 6.349 ns，其中逻辑 1.700 ns、布线 4.649 ns，布线占 **73.2%**。tag 源网本身只有两个负载；延时主要出现在比较与冲刷后的跨阵列分发，末段两个网的扇出为 114 和 32，分别贡献约 1.421 ns、1.429 ns。

第六轮虽然去掉该类比较进位链，关键路径布线反而占到 85.7%，失败端点升至 776。该轮还出现从某列的 `col_mask` 经 W4 合法性检查影响另一列累加器 CE 的路径。这说明问题是**集中检查后的全局控制网络**，不能仅归结为一个 tag 比较运算。

证据：[当前原始关键路径](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-001/20261128-m8-clock160-pipeline/raw/lut205/routed160/routed_paths.rpt)、[当前原始时序汇总](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-001/20261128-m8-clock160-pipeline/raw/lut205/routed160/routed_timing.rpt)、[第六轮路径](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-001/20261128-m8-clock160-pipeline/raw/identity210/routed160/routed_paths.rpt)、[各轮实验总结](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-001/20261128-m8-clock160-pipeline/summary.md)。

### 3.2 当前 RTL 中的路径来源

`compute_engine_top.sv` 中：

- `bad_mac` 汇合 tag、slice、q 和有效 W4 lane 的合法性检查。
- `flush_mac = cancel || (mac_fire && bad_mac)`。
- W4 阵列的每个累加器又以 `!flush && accum_valid && row_mask && col_mask` 控制写入。
- 当前合同要求错误 MAC 或取消到达时，**同一个边沿到期的旧贡献也不得写入累加器**。

这将“对新输入的检查”接到了大量旧贡献写回寄存器的当前周期控制脚上。数据流水已经切分，并没有切断这条控制路径。

当前已完成的措施包括：W4 零点简化、首片寄存清零、计数器缩宽、末项索引、状态与 sticky fault 分离、描述符预检、三拍贡献流水、配对权重预打包和序号分组比较。后续计划应在这些成果上推进，不重复把它们当作新方案。

证据：[M8 控制 RTL](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/pl/rtl/compute/compute_engine_top.sv)、[M8 W4 数值及故障边沿](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/docs/spec/implementation/M8_W4A8_BROADCAST_CANDIDATE.md)。

### 3.3 频率结论的适用范围

对当前已布线检查点仅改变分析时钟约束，150 MHz WNS 为 +0.107 ns，152 MHz 为 +0.019 ns，153 MHz 为 −0.024 ns。它给出这份检查点的内部边界，不是新频率的系统实现或板上验证。

当前 OOC 报告有 730 个输入端口无 input delay、143 个输出端口无 output delay。内部端点有时钟约束，但 M7 输入、控制、输出和真实时钟网络的预算尚未全部纳入该独立报告。最终必须在实际集成设计中检查跨模块路径、setup、hold、恢复/移除和时钟约束。不能给有功能意义的单周期校验/冲刷路径添加 false path 或 multicycle 来消除报告。

证据：[路由后扫频](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-001/20261128-m8-clock160-pipeline/raw/lut205/routed_sweep/sweep.tsv)、[约束覆盖](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-001/20261128-m8-clock160-pipeline/raw/lut205/routed160/routed_timing.rpt)。

AMD 的方法学也建议对高扇出网络检查实际负载与布局，优先使用局部复制和恰当流水，并检查 DSP 寄存级的映射；这些方法需要通过实际布局布线验证，而不是仅靠 RTL 语法判断。[UG949 高扇出路径](https://docs.amd.com/r/2025.2-English/ug949-vivado-design-methodology/High-Fanouts-in-Critical-Paths?contentId=Nmm7DcgD5cOBuOMFr7V9nQ)、[UG949 驱动复制](https://docs.amd.com/r/en-US/ug949-vivado-design-methodology/Replicate-High-Fanout-Net-Drivers)、[DSP48E1 UG479](https://docs.amd.com/api/khub/documents/gu4oRPFEh_Pm2uaAlfY6Kg/content)。

## 4 吞吐应分三层计算

统一单位：**1 MAC 指一次乘加**；若换成将乘和加分开计数的 GOPS，数值为 GMAC/s 的两倍。

### 4.1 独立 M8 的片内能力和完整 work 效率

16×32 有 512 个逻辑 MAC，连续合法 K 向量的接收间隔已经是 II=1。其理论峰值为：

- 100 MHz：51.2 GMAC/s。
- 150 MHz：76.8 GMAC/s。
- 160 MHz：81.92 GMAC/s。

四个真实代表 work 的稳定仿真共 9,151 拍，包含两次 K=2432 和两次 K=640，共 6,144 个有效 K 向量和 2,048 个结果。有效运算数为 3,145,728 MAC，故：

- 有效 K 接收拍占比：6144/9151 = **67.14%**。
- 按 100 MHz 折算：**34.38 GMAC/s**。
- 假设能实际运行于 160 MHz：**55.00 GMAC/s**。

这里是仿真周期乘以指定频率，不是板测吞吐。其余 3,007 拍包括 2,048 拍标量结果输出和 959 拍片边界/回放余量。FFN3 的 K=640，结果输出占单 work 总周期约 41%；OUT 的同一占比约 15%。新增的贡献流水与描述符预检总共多了 192 拍，约为原 8,959 拍的 2.14%。

因此应优化“工作包完成时间”，不能只看片内 II 和 PE 数量。新增流水如果改善频率但增加边界周期，应比较 `cycles/frequency` 的净收益。

证据：[实际 work 周期及流水对照](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-001/20261128-m8-clock160-pipeline/summary.md)。

### 4.2 M7 和输入带宽上限

下表为**无跨输出 tile 复用**、满 tile、64-bit AXIS 每拍成功输入、AXIS 与核心均按 100 MHz 的理想模型。带宽上限是 0.8 GB/s，仅针对 MM2S 有效输入；尚未扣除 DDR 等待、输出和协议开销。

| 配置 | 每个 K64 片输入量 | 片内有效计算拍 | 阵列峰值 | 输入带宽限制的上限 |
|---|---:|---:|---:|---:|
| 16×16 W8A8 | A 1024 B + B 1024 B；256 拍 | 64 | 25.6 GMAC/s | 6.40 GMAC/s |
| 16×32 W4A8，B 仍按字节传 | A 1024 B + B 2048 B；384 拍 | 64 | 51.2 GMAC/s | 8.53 GMAC/s |
| 16×32 W4A8，B 按 nibble 传 | A 1024 B + B 1024 B；256 拍 | 64 | 51.2 GMAC/s | 12.80 GMAC/s |

公式为 `P_input ≤ B_axis × tile_MAC / tile_input_bytes`。这只是输入上限，即使完全隐藏计算，实际吞吐仍不能超过它。

如果只将核心提到 160 MHz，而 AXIS 仍是 100 MHz，紧凑 W4 输入上限仍为 12.8 GMAC/s，只占 81.92 GMAC/s 峰值的 15.625%。若两个域一起提频，输入上限也随之变化，但 DMA、互连与 M7 的完整时序必须共同通过；若改为异频，需实现 CDC 和跨域复位/取消，不能直接连线。

现有 M7 标准 feeder 分阶段装载、供数、等待片响应；已有 overlap feeder 仍硬编码 8×8 的向量和地址宽度。W4 DSP 打包与 DDR/MM2S 半字节打包是两件不同的事。

证据：[标准 feeder](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/pl/rtl/dataflow/m7_projection_feed.sv)、[8×8 overlap feeder](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/pl/rtl/dataflow/m7_projection_feed_overlap.sv)、[operand reader](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/pl/rtl/dataflow/operand_reader.sv)、[tile RAM](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/pl/rtl/dataflow/tile_ram.sv)、[W4 传输合同](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/docs/spec/implementation/M8_W4A8_BROADCAST_CANDIDATE.md)。

### 4.3 已上板 W8 路径

两个固定投影都是 M=32、N=192，K 分别为 2432、640。每次 Decode 共 18,874,368 MAC，16×16 下共 48 个 work，TX 为 2,359,680 B，RX 为 49,152 B。

按当前串行 RTL 的主要阶段估算：

| 阶段 | 一次双投影的大致周期 |
|---|---:|
| 输入装载，包括 PARAM | 294,960 |
| 有效 K 向量 | 73,728 |
| 16×16 脉动片尾排空 | 34,560 |
| 标量结果收集 | 12,288 |
| 当前 packer 读回并发送结果 | 18,432 |
| 合计，未含全部固定握手和停顿 | **433,968** |

100 MHz 下为约 4.340 ms。已有板测 M6 总窗口是 0.137 s/30 次 Decode，即约 **4.567 ms/次、4.13 GMAC/s**，为 25.6 GMAC/s 峰值的约 16.1%。这一近似模型能解释绝大多数差距，说明供数与阶段串行化是重要瓶颈。

同一较早配对中，CPU_ONLY 的 Decode 累计为 26.097 s，16×16 HYBRID 为 29.184 s，差 3.087 s；整个 M6 窗口才 0.137 s。即使这个硬件窗口减半，直接可减少的时间也只有约 68.5 ms。该对照不能代替最新软件的重新基线，但它证明系统调度/搬运需要与 M8 并行优化。

证据：[流式配对实板报告](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-006/20261126-issue9-streaming/summary.md)。其中 DMA 等待、M6 窗口与上层 HAL 时间存在嵌套，不能相加。

## 5 M8 微架构改进

### 5.1 第一选择是局部控制和物理分区

将阵列拆成局部 PE bank，先对照 4×8 或 4×16 子块的控制与放置。沿用原有提交时序，为各 bank 提供局部 valid、首片 clear、行列 mask 和有界的控制扇出。检查 Vivado 是否将复制寄存器重新合并，检查实际位置与关键网长度；DSP 行和 LUT 行分别统计路径。

第一版保留同边沿故障行为，目标是减短组合链后半段的控制分发，不立即改握手合同。只有局部证据支持时才使用定向复制/保留属性及布局约束。固定整个阵列的激进 Pblock 或全局 DONT_TOUCH 可能限制实现工具，需单独对照。

输出按 `ctrl→CE/R`、`A/B→DSP`、`product→contribution`、`acc feedback`、`result mux` 和跨 M7/M8 路径分组。某一类退出前十之后，再优化新瓶颈。

### 5.2 注册隔离需要明确故障合同

若局部分发仍不能达到目标，新增一个版本化的固定直连 profile：

- 在 M7 reader/FIFO 入口完成上下文和数据检查，携带已验证的分片身份或代际信息。
- 中央控制仍在约定边沿锁存 fault、封闭后续握手和对外结果。
- 各 bank 使用本地寄存的提交/失效控制，减少新输入校验对所有旧贡献写回的组合依赖。
- 在 `quiescent` 和下个 work 重用前，证明旧 FIFO、RAM 在途返回、乘积、贡献及部分和均已隔离或排空。

现行合同明确要求坏 MAC 同拍禁止旧贡献累加。直接给 `flush` 加一个寄存器、让旧贡献继续写但声称最终不输出，属于行为变化。必须同步更新候选规格、独立判据和接口版本，保留通用检查配置。

Issue #18 的关闭逐 MAC tag 检查可作为固定直连候选中的一项简化：M7 确实用同一 `tag_q` 驱动 descriptor 与 MAC tag，但应先证明背压、取消、复位、残留返回和下一个不同 tag 工作的隔离。单删 tag 后，slice、q、W4 lane 与 cancel 的控制路径仍可能成为最慢路径。

关联：[Issue #17](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/17)、[Issue #18](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/18)。

### 5.3 独立试验 24 位内部累加

当前 W4 合同无 bias，A 中心化范围为 [-255,255]，W4 为 [-8,7]，K≤4096。所有累加前缀都满足：

`|sum| ≤ 255 × 8 × 4096 = 8,355,840 < 2^23 = 8,388,608`。

因此该固定 profile 可以使用 **24 位有符号内部累加，最终符号扩展回外部 INT32**，保持整数结果精确一致。512 个 PE 理论上少 4,096 个累加寄存器位，局部 CE 负载、加法器和结果选择网络也可减小。该估算不等于实际综合 FF 节省或已提高频率。

实现时保持外部接口宽度，单独设置内部宽度；通用 W8、较大 K、加入 bias 和不同参数范围分别处理。读出 mux 应在最终一级之前保持窄位宽，才有机会减少实际选择网络。

验证包含 K=4096 的全正/全负和中途换号前缀、非零 Za、signed/unsigned A、跨片累加、DSP/LUT 行、奇数尾列及取消/复位。可用 `|partial_sum|≤2040×committed_work_K` 作为归纳不变量，其中 `committed_work_K` 是同一输出 work 自首片清零以来、包含此前所有 K 片的累计有效贡献数；现有每片重置的 `committed_count` 不能直接代替它。逐 PE 证明时按该 PE 真正使能的贡献计数。若反馈加法真的成为最慢路径，再评估交错部分和；不能在累加反馈上直接增加延迟而仍假设每拍读到最新和。

本次独立软件数学核对穷举了 511×16×16=130,816 种 A、W0、W1 组合，配对乘积拆分与两个独立整数乘积均一致。该核对验证打包算术，不替代 RTL 的流水与有效位验证。

### 5.4 输出优化按收益排序

当前最多 512 个 32 位累加器通过可变索引选择一个标量结果，末片进入 OUTPUT 后阻塞下一 work。第一步是将选择网络分层并加弹性寄存，维持每拍一项以及背压稳定性。

需要降低周期时，再联合 M7 result store 改为每拍两项 INT32，与 64-bit AXIS 对齐。四个满 tile 在其余开销不变时可少 1,024 拍，9,151→8,127，理论约 1.126×。这项收益不能直接乘到系统加速比上。

当前 AXIS packer 还采用一个在途读请求；持续 ready 时约三拍输出一个 beat。信用控制的顺序预读可以将它推进到每拍一个 beat。对历史 W8 双投影估算，单改 packer 最多节省约 0.123 ms/Decode，低于 A 复用与按组执行的优先级。

更进一步可用两组 accumulator/output bank 重叠下一 work 与结果排空，但必须先确认计数器显示输出阶段仍为主要瓶颈，并纳入 bank 所有权、故障和面积代价。

证据：[M8 输出与状态机](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/pl/rtl/compute/compute_engine_top.sv)、[result store](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/pl/rtl/dataflow/result_store.sv)、[AXIS packer](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/pl/rtl/dataflow/axis_tx_packer.sv)。

## 6 M7 数据流改进

### 6.1 参数化已存在的双缓冲

8×8 overlap 试验已将 OUT 的 8,151 拍降到 5,117 拍，FFN3 的 2,271 拍降到 1,533 拍；该轮 OOC 增加 41 LUT、26 FF，DSP/BRAM 数保持不变，100 MHz 布线通过。这是可复用的项目证据。

16×16 不能直接打开当前 overlap 参数，因为候选中向量宽度、字地址和段长仍含 8×8 常量。应参数化尺寸、地址宽度与 RAM 端口，并验证 bank 从 FILL、READY、COMPUTE 到 FREE 的唯一所有权。两个 K64 的 W8 A/B bank 原始容量合计 4 KiB，物理 BRAM 用量取决于端口组织和读出宽度。

参考：[8×8 双缓冲实测](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-003/20261125-gemm-overlap-eval/summary.md)。

### 6.2 W4 必须贯穿完整输入路径

W4 候选需同步更新 M3 pack/work 表、M7 包解析、RAM 布局、operand reader、M8 参数实例化和发布身份。一个 16×32、K64 满片应严格接收 128 个 A beat、128 个紧凑 B beat，再每 K 输出 16 个 A 字节及 32 个符号扩展 W4 权重。

必须覆盖尾 K、奇数有效列、最后 nibble、屏蔽列、错 TLAST/TKEEP、缺字节、重复包、取消后残留 RAM 返回。量化 INT64 Golden 与 pack/unpack Golden 独立生成，不能由 RTL 输出反向产生参考。

现有 16×32 高频仿真只证明 M8 的相应工作；不得提前将该配置标为可部署。

### 6.3 先缓存 A panel

当前两投影 M=32、N=192。16×16 时每个 16 行 A panel 在 12 个 N tile 间重复搬运；16×32 时重复六次。B 因两个 M tile 重复两次。优先缓存 A 的收益更大，而且能保留现有每个输出 tile 的完整 K 累加方式。

- OUT 的一个 A panel：16×2432 = **38 KiB**。
- FFN3 的一个 A panel：16×640 = **10 KiB**。

下表保持原 work 数和每 work 8 B PARAM；缓存命令或新增协议头需在实施时另算。

| 一次 Decode 的两投影 | 当前模板 TX | A panel 只装载一次后的 TX | 降幅 |
|---|---:|---:|---:|
| W8 16×16 | 2,359,680 B | **1,278,336 B** | 约 45.8% |
| W4 16×32 紧凑传输 | 1,179,840 B | **688,320 B** | 约 41.7% |

进一步让 A、B 各只读一次，其原始操作数下界为 W8 **688,128 B**、W4 **393,216 B**，未计头部和输出。W4 的独立权重是 294,912 B，独立 A 是 98,304 B。达到该下界需要改变循环顺序并保存更多输出 tile 的部分和，不能仅加一块缓存便宣称实现。按 K 片外循环时，每个 16 行 M panel 的全 N INT32 部分和原始容量为 12 KiB；若跨两个 M panel 复用 B，同时保留两组部分和需 24 KiB，或采用等价的 B 保留与重排。其读写带宽、银行冲突和保存/恢复周期必须计入。

## 7 M5 和 M6 按组执行

历史 Conv1 实验中，单纯将 ioctl 从 1,140 减到 30，三路物理中断仍各 28,800 次，音频结束至 final 由 16.186 s 变为 16.226 s，未获得端到端改善。此前整缓冲检查的优化已做过，不应重复把 22.821 s 的旧开销当成当前未修复项。

建议由 M5 维护有限长度的 DMA 描述符链，M6 依据固定表推进一组 work。M6 仍只控制本地计算，M5 继续独占 DMA 编程。第一步做 2–4 work/组，再增加组长：

1. S2MM 预置、MM2S 长度、包边界、每 work tag、实际接收长度和错误证据保留。
2. 成功路径合并通知，错误及时报告；组完成仅退休到 job 私有聚合缓冲。该投影的所有组都成功后，才能向 HAL/ORT 发布完整 job；任一后续组失败不得暴露此前组的部分结果。
3. 保留取消点、超时后的安全停写证据、旧 IRQ/回调隔离及重试。
4. 分别记录实际物理 IRQ、逻辑 work 和用户态完成次数，不能用 ioctl 次数代替它们。

当前 17-bit BTT 的单次长度上限是 131,071 B；两个 OUT W8 work 共 155,664 B，不能拼成一次 Simple DMA 传输。需要有包边界合同的多 BD 或分段链，并同步 DMA IP、设备树、provider、驱动和测试；当前路径还会拒绝 SG 状态，切换需要完整集成。

历史 W8 30 次 Decode 每路 IRQ 为 1,440。若最终每投影一个成功完成组，逻辑目标可降到每路约 60 次，但 DMA IP/provider 的物理中断合并需独立验证。先测 2–4 work/组的实际收益再扩大。

证据：[Conv1 批量及计时](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P7-002/20261126-conv1-batch/summary.md)、[板级 DMA 合同](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/docs/spec/implementation/M5_NAVIGATOR_16X16_REPLAY_CANDIDATE.md)、[M6 work sequencer](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/pl/rtl/control/work_sequencer.sv)、[实际驱动实现](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/ps/driver/asr_m6_joint_probe.c)。

## 8 分阶段任务与验收

T0–T8 是本计划的建议工作包编号，后续归入现有 P4/P7 任务，不表示这些任务已实施。

| 工作包 | 主要文件与范围 | 核心产物 | 通过条件 |
|---|---|---|---|
| T0 基线与计数器 | benchmark、M6 counters、M7 状态、M8 接收/提交；限定读回接口 | W8 板级与 W4 独立核的分层基线 | 字节、K 向量、work、结果、IRQ 账本一致；阶段重叠明确；记录完整配置 hash；预先冻结 W4 多语料及 CER 允许退化门槛，未定项标 TBD |
| T1 M8 控制局部化 | compute_engine_top、W4 array；局部约束 | bank 控制候选及原结构 A/B 报告 | II=1、整数/事件行为一致；同约束 OOC route 的 ctrl→CE 改善；完整系统签核在 T8 完成 |
| T2 W4 内部 24 位 | W4 array、结果扩展、参数断言 | 24/32 位等价与 PPA 对照 | 全合法范围证明及极值测试；外部 INT32 精确一致；资源/路径收益真实测量 |
| T3 参数化双缓冲 | M7 overlap、tile_ram、operand_reader、M7 integration | 可用于16×16的双 bank feeder | 全48个work Golden；错包/背压/取消；同100MHz完整窗口下降 |
| T4 W4 紧凑入口 | M3 pack、M7 parser/RAM/reader、顶层参数与身份 | 16×32 W4完整传输候选 | 每满K64片256输入beat；两投影TX=1,179,840B；W4 INT64精确一致；相对原W8的冻结多语料CER门槛通过；完整100MHz通过 |
| T5 A panel 复用 | M3 work表、M6 cache命令、M7 A bank | 带身份与生命周期的panel缓存 | 实际字节符合版本化模型；尾tile/换work/reset不读旧A；完整节点墙钟改善 |
| T6 固定work组执行 | M5驱动/UAPI、DMA配置、M6 sequencer | 从2–4 work起步的组提交/退休 | 真实减少启动与IRQ；每work长度身份可追溯；整job成功才向HAL/ORT发布；错误/取消/恢复通过；完整发布更快 |
| T7 输出流水 | M8 result mux、M7 store/packer | 单beat每拍预读；必要时双INT32入口 | 背压稳定、尾项TKEEP、提交原子性；周期收益与面积成本实测 |
| T8 集成和频率验收 | 时钟/CDC、联合镜像、运行时、基准 | 成套profile与配对结果 | 完整route与板测、同PCM/线程精度、全路径延迟与ASR积压改善 |

执行依赖：

- T0 先完成。
- T1 与 T3 可以并行；T2 在冻结的 M8 接口下作为单因素候选。
- T4 在 M7 尺寸/存储合同明确后实施；T5 可先在 W8 上验证，再移植 W4。
- T6 可与 M8 优化并行设计，其实际集成依赖固定工作组合同和 DMA 能力。
- T7 由 T0 的周期占比决定优先级。
- T8 对每个准备交付的候选执行，不等待所有优化同时完成。

遵守项目的单文件单写入者和独立验证职责。常规并发以两个子 agent 为限：可让一条工作流负责 M8、另一条负责 M7/M5；代码冻结后安排独立验证。共享 UAPI、M3 常量、工作表、顶层、BD/DT/XDC 和 manifest 由同一整合负责人维护。

## 9 工程目标

以下是建议冻结的目标，不是本次已经取得的结果。

### 第一阶段目标

- 基线解释：周期/字节/完成账本能解释主要耗时，不混用 M8、M6 和 HAL 时间。
- 同频优化：以已测 W8 两投影约 4.567 ms 的 M6 窗口为对照，设 **100 MHz 下≤3.0 ms** 为 T3 双缓冲加 T5 A 复用后的工程目标；新板测若基线不同，按新冻结基线同样要求至少约 1.5×。T3 单独验收只要求同频窗口下降：现行字节量的理想输入已需 2.9496 ms，若 work 仍独占，串行结果收集/打包另需约 0.3072 ms，单靠双缓冲不能承诺≤3.0 ms。
- 核心能力：连续合法输入保持 II=1。额外边界周期必须计入工作包时间。
- 频率目标：先在实际联合设计中建立 150 MHz 可行性，再验 160 MHz。最低门槛为 WNS≥0、TNS=0、WHS≥0、THS=0、功能路径约束完整；可把 +0.2 ns setup 余量作为推荐目标，而不是替代完整时序检查。
- 完整节点：先达到每个候选 full Custom Op 的配对墙钟低于其 CPU 对照，再扩大映射。

### 第二阶段目标

- W4 真实输入字节压缩和工作数减半都反映在 DMA 统计中。
- A panel 命中/未命中计数与预期调度一致，减少的 TX 可从原始日志复算。
- work 分组减少的是物理启动、等待和成功 IRQ，而不只是用户态调用次数。
- 报告 median/P95/最大值、首条输出、音频结束至 final、队列积压、数据正确性及精度；短语音与长语音分列。
- W4 的整数实现必须精确匹配自己的独立数学 Golden；相对 W8 原模型的识别质量另外按 T0 预先冻结的多语料、转录归一化和 CER 允许退化门槛评估。质量门槛仍为 TBD 或未通过时，只报告候选实验性能，不启用该 W4 部署配置。
- 150/160 MHz 的改进以相同模型、输入、线程和明确的时钟域配置测量，DMA和核心异频时单列带宽及CDC影响。

## 10 必要验证与交接格式

### 数值与 RTL

- 连续 K 无空拍；K=1、63、64、65、4096；部分 M/N 和奇数尾列。
- 跨 K 分片累加；首个 MAC 与 clear 同拍；DSP 与 LUT 行提交一致。
- tag、slice、q 的完整位宽错误分别注入，包含仅高位不同。
- W4 有效列非法符号扩展与屏蔽列；两拍/三拍配置分别核对。
- fault/cancel 与旧贡献、最后结果、背压 response 同拍；随后立即执行不同标签 work。
- M7 两 bank 满、释放边沿、错 TLAST/TKEEP、残留 RAM 返回及 reset/cancel。
- 缩宽版本全极值和前缀不变量、外部 INT32、参数范围。

### 实现与实板

- 同一 part、工具、XDC 和显式参数对照，分别保留 synthesis、place、route。
- 原始 top paths、clock、约束覆盖、high fanout、控制集合、利用率、路由状态。
- 不将仅 OOC 通过、仅扫频或未生成 bitstream 的工程标为板级 PASS。
- 真实 MM2S/S2MM 长度、M6 工作身份、DMA/M6 完成、负向恢复与输出发布。
- 音频并行时核对 HP1 连续性，防止 HP0 优化影响现有采集。
- 新候选的所有板上文件与 RTL/模型/表绑定到同一 manifest。

每个工作包保存 `reports/<task_id>/<run_id>/summary.md`、输入版本/哈希、原始结果和复跑入口。性能栏分别标为“板测”“RTL仿真周期”“分析估算”“目标”。将 Issue #17/#18 的新证据追加到原问题，完成其真实关闭条件后再关闭；新增不同问题单独记录。

## 11 全链 2× 目标的范围

仓库原双线程 profile 中，目前两个投影仅占 kernel 时间约 1.32%，全部 218 个整数矩阵乘约占 22.45%。在该 profile 中，即使把这些融合 kernel 全部消除，kernel 累计时间的理想加速上界也分别只有约 1.013× 和 1.289×。这不是板上墙钟预测，但足以说明“两个投影提频”无法单独支撑全链 2×。

本轮吞吐工作应先让加速路径本身盈利，再根据新的真实 profile 扩展能获益的固定节点与融合边界。卷积、逐元素和未迁移 CPU 部分另按覆盖率规划，避免通过扩大低效卸载范围增加系统负担。

证据：[GEMM 映射与 CPU profile 审计](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P7-002/20261126-gemm-mapping-audit/summary.md)、[性能口径](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/docs/verification/PERFORMANCE_BENCHMARK.md)。

## 12 本次完成的核对

完成指定提交的微架构与 RTL 静态评审、原始 setup/hold/路径报告复核、工作包周期和字节重算，以及 130,816 种双路打包乘法的独立软件数学核对。上述新架构方案尚待按本计划进行 RTL 实现、综合、布线和板级验收；历史实测与当前分析估算已在对应段落分开标记。

最先执行 T0，然后并行推进 T1 和 T3。第一轮评审重点是 **控制到 CE 的真实路径是否缩短，以及同频工作包是否更快完成**；接着用 T5/T6 将局部提升转化为完整加速路径的收益。

