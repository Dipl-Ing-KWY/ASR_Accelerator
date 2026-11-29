# 下一阶段 INT4 加速核优化设计与执行计划

**版本：** 1.0  
**日期：** 2026-11-29（Europe/Berlin）  
**目标：** 以 W4A8 为主线，降低端侧资源与权重搬运压力，并使完整 ASR 路径相对优化后的 CPU 获得可验证的净加速。  
**状态：** 设计交付；I0～I7 为 NOT_STARTED，新增实现、综合、布线、板测、精度与性能验收均为 NOT_RUN。

导航：[主开发计划](AGENT_DEVELOPMENT_PLAN.md) · [前一轮吞吐计划](ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md) · [历史微架构评估](reviews/ACCELERATOR_THROUGHPUT_REVIEW_20261128.md) · [性能测量合同](verification/PERFORMANCE_BENCHMARK.md) · [项目约定](../AGENTS.md)

## 1. 本次决策与版本边界

用户最新要求把后续重点放在 INT4，更符合端侧硬件约束。本计划据此调整前一轮计划的执行优先级：

1. **W4A8 是本轮主线。** W 表示权重，A 表示激活；权重以 4 bit 保存和传输，激活继续使用当前 8 bit 及动态零点。W4A4 另设候选，不把激活直接截位。
2. **先比较 16×16 与 16×32 两种 W4A8 配置。** 推荐先集成资源较小的 16×16，再以现有 16×32 候选作吞吐对照；最终依据整机收益、完整资源和时序选择。
3. **INT4 必须贯穿权重产物、运行时、DMA、M7 存储与 M8 运算。** 只缩小乘法器而继续传输、复制和常驻完整 S8 权重，不能算本轮端侧目标完成。
4. **固定工作表的组执行、操作数复用与结果通路进入主线。** 它们与 INT4 集成共同解决逐 tile 软件往返及压缩后显露的输出瓶颈。
5. 保留原模型优化 CPU、等价 W4 CPU、已有 W8 PL 作为不同用途的对照。**不要求先把 W8 PL 优化到胜过 CPU，才开始 W4 工作。**
6. 提频依资源和收益推进。先在 100 MHz 的完整系统约束下比较候选，再试 150/160 MHz；既有 OOC 综合数字不作为工作频率。

本次发布前重新查询到最新实现分支 **codex/throughput-t5-20261128T235649Z**，复核快照为 **53c3208664c4cd798eaae8079f2c6589ed9feb2d**，已在 f319 之后完成 T0a、T3、T5 及真实流式配对。main 的 **991af3d7bc8865ea46f7a1d227a4ef09f8a557be** 是上一轮计划提交。**本轮实现入口采用 53c 的 T5 系统基线；f319 保留为 W4 独立核及历史证据锚点。** 下文严格区分新板测、历史测量、设计推导和目标。[实现提交][E0][最新配对][E20]

后续 agent 开始时重新读取分支尖端，检查 53c 到新候选的差异，冻结 source_commit。若有新报告，先更新 I0 账本，保留旧报告身份；不在旧 main 上重做已完成的 T3 双缓冲、T5 A 复用或 M5/HAL 优化。plan_commit / plan_blob 与 source_commit 分别记录，从固定计划版本读取本文件即可，不必合入整个 main。

## 2. 最新可见设计：哪些提升成立，哪些还没有进入系统

| 层次 | 已有证据 | 下一阶段含义 |
|---|---|---|
| W8 T3/T5 系统 | 16×16、100 MHz；T3 重叠装载与 T5 A panel 缓存、变长 HAL 已实板验证，4 FILL/44 HIT，双投影 TX 2,359,680→1,278,336 B | 直接继承并扩展到 W4，不重新实现一套未复用 A 的系统 |
| T5 完整路径 | 最新同源码配对中，两投影完整 Custom Op 2.244→1.253 s，30 次 Decode 28.304→27.234 s；CPU 为 26.095 s | 已有大幅改善；剩余差距约 1.140 s，需要继续降低完整调用开销 |
| T5 W8 整机时序 | R2 的 100 MHz 完整实现 WNS +0.077 ns、WHS +0.020 ns、TNS/THS=0；15,130 LUT、11,027 FF、20 RAMB36、4 RAMB18、192 DSP | 这是新的 W8 系统资源对照；R3 宽 key 候选时序失败后已退回 R2，不能重新误选 |
| W4 M8 | 计算核与 f319 相同；16×32 双路 DSP、D=3/描述符预检，4 个真实 work 共 9,151 仿真拍 | 配对乘法和已有流水不重做；内部 24 bit、W4 参数贯通、完整系统尚待完成 |
| W4 时序 | 160 MHz 最佳独立路由 WNS −0.310 ns、288 个失败端点 | T5 W8 的 100 MHz PASS 不替代 W4 时序；控制局部化与联合实现仍必要 |
| W4 集成 | T5 feeder 当前限定 W8 16×16 OUT/FFN3；m7_projection_work 尚未透传 WEIGHT_MODE / W4_EXTRA_PIPELINE / W4_TILE_PIPELINE | 复用 T5 机制和判据，扩展 nibble、N32/Conv1 能力时新建 profile，不直接打开旧开关 |
| 模型覆盖 | 现役主路径仍为 OUT/FFN3；173 节点候选已有离线证据，尚非 Linux 全量支持 | 以新的完整调用成本与质量决定静态 W4 白名单 |
| 已消除的软件开销 | T5 HAL 直接提交连续变长 TX；重复 TX 初始化与高频明细日志已优化 | 最新 HAL 提交前检查仅 0.191 ms/30 Decode，不能再把 gather 当作主要待解决瓶颈 |
| 仍逐 work 执行 | T3/T5 每轮三路物理 IRQ 仍各 1,440；M5 保留逐 work 三方等待、完整校验和 ACK | 固定组执行及相关正确性合同仍是下一阶段任务 |

来源：[最新流式配对][E20][原始数据][E21]、[T5 整机与 R2/R3 选择][E22]、[T3][E24]、[T5 缓存][E25]、[M5 热路径优化][E26]、[W4 历史报告][E2]、[当前 M7 集成][E4]。

### 2.1 核心变快仍不能抵消哪些开销

最新同一份 19.114667 s PCM、双线程、30 次 Decode 的同源码配对 02：

| 指标 | CPU_ONLY | T3 W8 | T5 W8 |
|---|---:|---:|---:|
| Decode 累计 | 26.094596 s | 28.304014 s | 27.234301 s |
| 首条非空结果 | 1.807 s | 1.921 s | 1.886 s |
| 输入结束至 final | 8.560 s | 10.829 s | 9.738 s |
| 两投影完整 Custom Op | 未按相同原生边界单测 | 2.244176 s | 1.253411 s |
| M6 窗口累计 | 不适用 | 104.754 ms | 64.152 ms |
| DMA TX 累计 | 不适用 | 70,790,400 B | 38,350,080 B |
| 每路物理 IRQ | 无 PL 作业 | 1,440 | 1,440 |

T5 完整调用比 T3 少 44.15%，Decode 少 1.069713 s，但仍比 CPU 多 **1.139705 s（约 4.37%，37.99 ms/Decode）**。M6 只有 **2.138 ms/Decode**，完整两投影却是 **41.780 ms/Decode**；把 M6 理想化为零、其他区间完全不变，也只能弥补差距的 **5.63%**。[E20][E21]

最新 T5 的两投影累计计时为：M5 ioctl 0.893011 s，其中完整守卫/缓冲比较 0.464901 s、等待/状态 0.204732 s；Custom Op 构包 0.314492 s，其中初始化 0.199216 s、查表 0.068655 s、权重比较 0.030842 s；HAL 提交前连续性检查仅 0.000191 s。**这些层次嵌套，不能相加。** 已经完成的直接提交、保护区初始化和日志优化保留；重点转向真正 packed 权重、减少重复模板/快照和每组核对，不能直接删除正确性检查。[E21][E26]

另一个反事实检查是：若 T5 两个 Custom Op 以外的 Decode 时间完全固定，要跨过当前 CPU 时间，两者总时间需从 1.253411 s 降至约 0.113706 s，即每 Decode 约 3.790 ms。这不是原生 CPU 两节点的测量值，也不是给新设计的孤立硬指标；它说明必须加入同边界优化 CPU 路径、保存 ORT 优化图，分离改图/融合和其余节点的变化，不能把全部差距归因于 M8。

该结果是一个固定录音的一轮同源码配对；01 轮混用旧 T3 软件，仅作链路核验。诊断模块约 3.1 ms 的 M6 窗口、quiet ioctl 约 2.154 ms、流式约 2.138 ms 分属不同测量条件，不能交叉选分母。正式多语料、无细分测点配对和实麦并发仍待 I0/I7。[E20][E22][E26]

两个现役节点只占另一份历史 CPU 累计 kernel 时间 **1.32%**；173 节点候选占约 **15.82%**；所有 218 个可对应整数边界的节点占 **22.45%**。即使完全消除这些 kernel，理想覆盖上界分别约为 1.013×、1.188×、1.289×。这些都是该 trace 的 kernel 上界，不能当成 ASR 墙钟上界或收益承诺。[映射审计][E7][E5]

## 3. W4A8 微架构：同时比较资源与吞吐

### 3.1 两个固定配置

沿用当前 12 个 DSP 行、其余 4 行 LUT 的映射，保留 8 bit 激活和外部 INT32 结果。先保持相同 100 MHz 系统时钟、继承 T5 A 复用、K64、最大累计 K=4096 和相同量化权重，再比较配置。

| 项目 | W4A8 16×16：首个完整系统候选 | W4A8 16×32：吞吐候选 |
|---|---:|---:|
| 每 K 向量逻辑 MAC | 256 | 512 |
| 配对乘法 DSP 预算 | 96 | 192 |
| LUT 乘法 lane 数 | 64 | 128 |
| 内部 24 bit 累加器逻辑位数 | 6,144 | 12,288 |
| 100 MHz 理论峰值 | 25.6 GMAC/s | 51.2 GMAC/s |
| 双投影 work/Decode | 48 | 24 |
| Conv1 work/调用 | 912 | 456 |
| 当前来源 | 基于已存在参数化 W4 阵列的新集成配置 | f319 高频独立核的延续 |

DSP 数是 **12×N/2 的乘法映射预算**，不是新综合或完整系统实测。当前 16×32 一版独立路由已占 192/220 个 DSP；换成 W4 并扩大到 32 列，并没有自然降低 DSP 占用。W4 配对后的两列累加在 fabric 中独立进行，不能把 DSP 乘法节省误写成所有加法也免费。LUT、FF、BRAM、布线与音频/控制资源需整机重测。[阵列 RTL][E8][旧路由资源][E9]

推荐 16×16 的原因是先释放乘法资源并减小累加及控制扇出规模。若 16×32 在相同输入、量化、软件和完整时序下取得明确净收益且满足资源预算，再选 16×32。不能只按峰值选较大配置。

### 3.2 内部累加宽度与时序

W4A8 最坏有效项满足：

`|A−Za|≤255，|W4|≤8，累计 K≤4096`

`255×8×4096 = 8,355,840 < 2^23`

因此在 **无内部 bias、无额外残差、累计 K 上限成立** 的 W4 profile，全部前缀和都可由有符号 24 bit 保存；输出逐项符号扩展到 INT32。当前外层 result_value 端口随 ACC_WIDTH 变化，因此不能只把现有外层 ACC_WIDTH 改成 24；应分离 W4 内部累加宽度和公共 32 bit 结果宽度，显式验证负数、极值及高 8 bit 的符号扩展。保留 32 bit 独立参考与通用配置，不把 W8 或其他 K/bias profile 一并缩窄。计数证明覆盖整 work 所有 K 片，不能使用每片归零的 committed_count 冒充累计 K。[E3][E8]

RTL 工作包括：

- 显式贯通 W4 模式、D=2/D=3、预检、累加宽度参数及配置身份；禁止依赖默认参数误跑 W8。
- 对 16×16/16×32 分别评估局部控制 bank，优先缩短 tag/slice/q 校验到累加器 CE 的布线。保留当前同边沿 cancel/非法 MAC 抑制到期贡献的语义。
- 不在累加反馈中随意插拍造成跨 K 读旧值；保持合法输入 II=1。
- 不用 false path/multicycle 隐藏真实单周期路径。Issue #17/#18 的关闭仍依其原有验证条件。
- 先建立 100 MHz 完整实现；100/150/160 MHz 分别保存实现范围、约束和完整路由报告。没有板测时不宣布板上频率或能耗降低。

## 4. 真正的 INT4 数据通路

### 4.1 权重产物、数值与常驻内存

首先沿用现有逐输出列、完整 K 的 W4 合同：对冻结的 S8 权重取 max(abs(B))/7，最近整数、平手远离零，裁剪到 [-7,7]；硬件算术测试仍覆盖 [-8,7]。全零列 scale=1。W4 权重必须为有符号，Zb=0；其他 B signedness/zero-point 配置保持拒绝。与原权重 scale 的组合及反量化乘加顺序逐项冻结。T0a 已冻结实际 FP64 求值次序；改用纯有理数数学平局会改变 OUT/FFN3 的 260/65 个量化值，因此独立 oracle 必须保持该 FP64 语义，任何新舍入/裁剪方案单列版本，不能把差异记成 RTL 错误。[E3][E23]

新增的部署产物必须包含模型/节点 ID、shape、原 initializer 身份、量化方案、scale 轴、packed layout、pack hash 与工作表 hash。两个 nibble 对应的列顺序、符号扩展、奇数 N、K 尾片与填充都有独立 fixture。FixedMatMulInteger 的 packed initializer / 已核验 sidecar 绑定须版本化；不能在仍消费完整 S8 B 的旧 schema 旁加一个 sidecar，就声称已经消除 S8 常驻副本。

**常驻收益不能只看压缩文件。** 发布包和进程应以一个可验证的 packed 权重 backing 为主；原 W8 模型留作离线参考或独立对照进程，避免生产进程同时保留完整 W8 initializer、完整展开 W4、每 work 重复 B 模板和额外快照。确需静态 W8 例外的权重单独计入账本。报告权重本体、scale/metadata、模板重复量、模型加载峰值、稳态 RSS/PSS、CMA 和 DMA 暂存。

针对固定 initializer，可评估 ORT CreateKernel 的 KernelInfoGetConstantInput_tensor；在目标 ARM32 ORT 构建上先核实可用性。会被运行时覆盖的输入不能按常量处理，指针相同或 shape 相同不能代替内容身份。加载时核验后由明确 owner 保持不可变快照；原图绑定与 packed sidecar 必须可追溯。已有逐调用 B 比较不能在缺少此绑定证明时直接删除。[运行时源码][E10][ORT API][X1]

### 4.2 M7 nibble 存储与复用

- A 继续按 8 bit 存储；中心化后进入 M8 为 9 bit。B 在 DDR、DMA 和片上 RAM 中保持 4 bit，**在 M8 边界局部展开**为现有带符号字节接口。
- 16 列每 K 消费 8 B packed B；32 列每 K 消费 16 B。对应 64/128 bit 的 packed RAM 读口及 128/256 bit 展开向量需独立检查，不照搬旧 byte-lane 选择器。
- 复用已通过 T3/T5 验证的双 bank、reader credit、A panel 存储和全 64 bit generation；新 W4 profile 重新核验格式及 bank 端口，不重做旧 W8 验收成果。A/B 双缓冲、RAM 返回 valid 和 bank owner 随 job/group/epoch 绑定；取消后排空旧返回，再复用 bank。尾 lane 用 Za/零权重和 mask 的既有语义。
- 第一个版本只在一次 job 内保留 B；reset、abort、fault、rebind、job 结束明确失效。跨 job 常驻作为测得收益后的增量。
- 实际 wire bytes、padding、控制头、RAM读量与命中次数均记录；“数学原始字节下界”不得标成已实现传输。

### 4.3 两类固定存储调度

**Conv1：固定 B，逐 M panel 流入 A。** 形状 608×128×384；完整 W4 B 为 24 KiB，每 16 行 A 为 2 KiB。A 可从连续行布局直接写入按行分 bank 的 RAM，读取时提供一个 K 向量。跨 N tile 重用 A，跨 38 个 M panel 重用 B；B 按 N tile/K 预排，避免 PS 每 work 重新拼装。必要时采用 24 KiB 的输出行块重排 RAM，容量和端口由实现验证。[点卷积合同][E11]

**OUT/FFN3：继承已完成的 A 复用，再评估 A/B 都只读一次。** 当前 T5 已按每个 16 行 A panel FILL 一次、其余 N tile HIT。W4 第一版保留该机制；T5 当前固定 W8/16 列和两节点，其 key、范围检查和 pack 表必须按新 profile 扩展。更进一步，OUT 可保留两个 A panel（76 KiB）和一个 W4 的 16 列 B panel（19 KiB），按 N→M→K 顺序运行；16×32 的 B panel 为 38 KiB。这样 B 可跨两个 M panel 复用，每个输出 tile 仍完成全部 K 后再切换，无需同时保留全 N 的部分和。FFN3 对应 A 总量 20 KiB，B panel 为 5/10 KiB。该方案与 K 外循环/部分和缓存方案分别预算，不能混用其字节收益。

| 推导账本，8 B PARAM/work | W4 16×16 | W4 16×32 |
|---|---:|---:|
| 双投影旧分片紧凑 TX | 1,769,856 B | 1,179,840 B |
| 双投影 A panel 只装一次后的 TX | 688,512 B | 688,320 B |
| 双投影原始 A+B 各读一次下界，不含头 | 393,216 B | 393,216 B |
| 双投影 INT32 RX | 49,152 B | 49,152 B |
| Conv1 旧分片紧凑 TX | 2,808,960 B | 1,871,424 B |
| Conv1 原始 A+B 各读一次下界，不含头 | 102,400 B | 102,400 B |
| Conv1 INT32 RX | 933,888 B | 933,888 B |

**必须与当前 T5 比较增量：** W8 T5 已是 1,278,336 B/Decode。16×16 W4 若不复用 A，1,769,856 B 反而多传 491,520 B；保留 A 复用后的 688,512 B 才比 T5 再少 46.14%，16×32 对应 688,320 B、再少 46.15%。因此首个完整 W4 系统必须继承 T5 复用，无复用配置只作为受控 debug 对照。

数值由固定 M/K/N、W4 nibble、MT=16 和尾 tile规则推导，见本次报告的 [performance_budget.json](../reports/P7-002/20261129-int4-next-phase-plan/performance_budget.json)。A 复用后，两种阵列的双投影 TX 仅差 192 B 的旧参数头，继续增宽的价值取决于内部 work 周期及完整系统资源，不能继续按最初重复传输量宣称带宽收益。

### 4.4 压缩以后，结果通路升为重点

W4 不会自动缩小 INT32 结果。Conv1 仍有 233,472 个结果；100 MHz 下，现有 M8 单结果/拍的发送量需 233,472 拍，即 2.33472 ms。64 bit AXIS 有 116,736 个有效输出 beat，理想连续发送需 1.16736 ms；现有 packer 的 RAM请求/返回/发送节奏约需三拍/beat。相比之下，W4 16×32 的纯 K 向量接收量只有 456×128=58,368 拍，即 0.58368 ms。[计算结果接口][E19]、[packer RTL][E12]

这些是单个阶段的推导，不是完整 job 测量；有重叠时不能直接相加。I3 先增加结果等待、RAM读等待、AXIS背压计数，再做：

1. 带 credit 的顺序 RAM 预读，持续 ready 时目标一拍一个 64 bit beat。
2. 评估 M8 每拍两个 INT32 的 bank 局部读出，避免一个跨整个阵列的大 mux；尾奇数项与结果坐标/last 必须可追溯。
3. 用片上行块重排或受控一次 CPU scatter 减少 tile→中间vector→最终tensor 的重复复制。输出发布仍遵守整个逻辑 job 的原子边界。
4. 精确 INT32 模式先通过；把反量化、bias 或 requant 移到 PL 必须另立数值合同，不能为了输出带宽把结果直接截成 INT4。

## 5. M5/M6：把逐 tile 往返变成固定组执行

### 5.1 控制与数据职责

```mermaid
flowchart TB
  O["ORT 固定算子"] --> H["M5 有界分组与私有输出"]
  H -->|"组 START / 状态"| C["M6 固定工作表"]
  H -->|"MM2S / S2MM"| D["M7 包界与操作数缓存"]
  C -->|"内部 work"| D
  D -->|"K 向量"| A["M8 W4A8 阵列"]
  A -->|"结果"| D
  D -->|"本地完成"| C
```

M5 继续独占 DMA；M6 只推进已验证的固定表，不成为 DDR DMA master，不引入任意动态算子队列。定义三个层级：

- **job：** 一次 ORT 逻辑输出，只有全部 group 成功才可发布。
- **group：** 一次有界输入/输出组合包，M5 arm RX→M6 START→启动 TX，三方完成后退休到 job 私有输出。
- **work：** 阵列内部输出 tile，M6 自主推进，正常路径不再逐 work 唤醒 PS。

现有 driver/控制器逐 work 的准备、三方等待、状态读回、同步和 ACK 是本轮修改点；既有 Conv1 batch 仍执行这一循环。[驱动][E13][M6 状态机][E14]

### 5.2 首个有界 profile 与 DMA 选择

首个低风险 proof 可选择 W4 16×16 的 T5 FILL+3 HIT 组：OUT TX=116,768 B、RX=4,096 B，保留现有 BTT17 即容纳得下；同样 4-work 的 W4 16×32 冷组 TX=194,592 B，已超 BTT17。两者都必须新建包界和组协议，不能仅拼接旧包。也可先验证 Conv1 一个 M panel 的真实组执行；W4 两种阵列均可在现有 17-bit BTT 容量内完成该 panel 的 TX/RX，但仍需新的包界和组合同。再评估同时覆盖两个阵列的 **19-bit BTT 分组候选**（最大 524,287 B），固定容量、无 DRE、64 bit AXIS；以下仍用旧 8 B PARAM/work 的紧凑 W4 格式：

| group 上限 | W4 16×16 TX / RX | W4 16×32 TX / RX |
|---|---:|---:|
| OUT：4 个内部 work | 233,504 / 4,096 B | 311,328 / 8,192 B |
| FFN3：4 个内部 work | 61,472 / 4,096 B | 81,952 / 8,192 B |
| Conv1：4 个 M panel | 295,680 / 98,304 B | 196,992 / 98,304 B |

RX 表内是有效输出，不含原 +32 B 诊断接收余量、两侧守卫及分配对齐。实际最大组长度由 M3 同源生成并校验，不因寄存器支持更大长度就分配其最大容量。

上述分组下，每次 Decode 的 OUT+FFN3 组数为 12/6；若同时运行 Conv1，再加 10 组，合计 22/16。这是针对各自 960/480 个旧逻辑 work 的**目标通知数量**：每路 DMA/M6 正常完成应随 group，内部数学 work 数保持可核对。实际物理 IRQ、doorbell、M6 START、descriptor 数分别测量，不以日志条数或 ioctl 数代替。

BTT 改动必须一起更新生成 profile、BD/IP、DT、driver 上限、build/config ID 和部署校验。当前构建只支持既有 16/17-bit fixture，不能仅改软件常量。AMD PG021 规定长度宽度作用于 Simple 模式的 LENGTH 寄存器；Simple 模式忽略 SG 的 IRQ threshold，不能靠写阈值实现本方案。[构建][E15][DMA 参数][X2][DMA 中断][X3]

**先选有界 Simple 组合包。** 19 bit 是本计划的首选试验点，不是现有板卡能力。仅当实际连续内存预算、窗口吞吐或队列需求证明有必要时再选 20/23 bit 或有限 SG 链。SG 需独立 provider、包界、每 BD 实际长度与恢复合同；不将跨平台 SG 改造设为 W4 首次集成的必需前置。已有音频 SG 路径与加速 DMA 分开。

### 5.3 新包界与失败语义必须先写进规格

- 输入组合包只有 group 末端的外部 TLAST；M7 根据固定表及字节计数产生内部 work-end。输出同理。不能简单屏蔽 TLAST 而不重建每 work 长度和错误检测。首批满 tile 的 OUT/FFN3/Conv1 逐 beat TKEEP=8'hff，TLAST 仅在规定的最后 beat；后续奇数结果 work 不能未经处理把 8'h0f 放在组合包中间，必须采用字节拼接或显式 padding profile，并区分数学结果字节和物理包字节。S2MM actual length 必须等于协议期待 payload，独立于接收容量和守卫余量。
- 冻结 model/profile、device_epoch、job_seq、group_seq、work ordinal、期待输入/输出字节和累计计数；外部 AXIS 不带 tag/坐标，外部 checker 按固定顺序解码，内部另监控 tag/坐标。
- 每个 work 算术与界限在硬件本地核对；组内错误立即封闭新 work，并报告首错位置。不得在 IRQ 合并后删除错误可观察性。
- 继承 T5 FILL 的有效位发布、全 64 bit generation 和匹配身份。当前发布依赖逐 work 的 M6 done_set；组执行必须区分内部 work 的合格缓存退休、group DMA 完成和整个 job 发布。组内复用只能消费已验证的本地 FILL；后续组 DMA 错误使同 job 缓存全部失效，不得用提前本地退休绕过 ORT 原子提交。保留独立 STOPPING/失效通路，避免响应→cancel→响应的组合环。
- group 成功仅提交到 job 私有 staging。最后组失败、最后结果与 cancel 同时发生、copy_to_user 部分失败，都不得发布部分 ORT tensor。成功/取消提交点在锁或所有权交接下线性化。
- 回调上下文保存不可变 device_epoch/job/group/channel/cookie，不能复用一个可变全局 context 再仅改日志 tag。旧 IRQ/回调不能完成新组。
- 当前用户取消字节不会自动唤醒内核等待。新合同需有测得上界的取消检查，或独立可唤醒的 CANCEL(token) 路径，不能被正在等待的提交锁阻塞。
- M6 quiescent、DMA 已停止旧读写、回调/IRQ 引用排空分别取证；未证明停止时 OFFLINE 并保留缓冲，继续跟踪 #3，不把超时响应当作物理安全回收。
- 错误、显式取消、deadline、联合成功的优先级沿用公共合同；已呈现但被背压的 AXIS beat 按承诺规则处理，不能在握手前改写。
- 固定 Xilinx provider 的 IRQ 可能启动已挂入 pending 的描述符；保留 S2MM arm→M6 START→MM2S prepare/submit/issue，不能以提前 dmaengine_submit 改变启动顺序。[E26]
- 板测同时核对 HP1 音频连续性与既有资源恢复，正常性能路径不靠关闭必要的长度、身份、守卫或完成检查取得收益。

## 6. 模型精度与公平 CPU 对照

### 6.1 三条基本路径与一条归因路径

| 路径 | 量化/算子边界 | 用途 |
|---|---|---|
| CPU_ORIGINAL | 原 Zipformer INT8 模型、原 ORT 优化 | 系统净加速的最终分母与精度基准 |
| CPU_W4 | 与候选完全相同的 W4 数值、scale、静态 W8 例外，使用目标机可用的优化 CPU kernel | 分离量化改变与硬件收益 |
| PL_W4 | 同一 W4 产物和边界，真实 M5/M6/M7/M8 | 完整 Custom Op 和端到端收益 |
| CPU_W4_CUSTOM | 必要时使用与 PL 完全相同改图边界的优化 CPU 实现 | 归因改图/融合破坏与包装成本 |

独立标量/INT64 oracle 只负责正确性，不作为性能分母。ARM32 若没有原生 packed INT4 CPU kernel，可在会话准备阶段把相同 W4 数值一次性符号扩展为 S8，交给现有优化整数 kernel；记录额外内存和冷启动，不能逐调用重复展开来故意放慢 CPU。CPU_ORIGINAL 始终保留，避免用弱化基线宣称加速。

另外，CPU_W4 与 PL_W4 必须验证同一量化模型的后端等价：整数逐项一致，logits 和全部流式状态输出按冻结的逐步 FP32 规则比较；要求逐位一致的路径保持逐位，仅在规格明确允许时使用预冻结浮点容差。逐帧预测、token、每个 chunk 的 partial/final 和样本边界一并核对。W4 相对原模型的 CER 容许退化不能掩盖 CPU_W4/PL_W4 后端偏差。

保存三条路径的 ORT 优化图，核对 DynamicQuantizeMatMul / MatMulIntegerToFloat 等融合、Cast/Mul/Add/Transpose 是否改变。完整比较边界从同一生产者输出就绪到同一消费者输入可用，包含动态量化、pack、DMA、反量化、bias、重排和输出发布；嵌套计时不能求和。

### 6.2 W4 质量门

1. 初始先量化现役 OUT/FFN3 及有代表性的 FFN 节点，逐节点测线性误差、logits、流式缓存推进、partial/final 和 CER；已有 173 节点离线候选不能自动全量改成 W4。
2. 校准和验收语料分离，包含首/中/尾 chunk、静音、长句、噪声及模型支持范围内的不同说话人。现有小语料用于冒烟，发布需扩展独立标注集并报告字符总数和原始错误计数。
3. 建议本阶段筛选目标为相对 CPU_ORIGINAL **CER 增量≤0.5 个百分点**；若项目已冻结更严门槛则遵守更严值。I0/I1 在正式运行前按 TBD-08 固定语料、归一化、质量阈值和样本量依据，不能看完结果再放宽。报告逐条配对的编辑计数、总参考字符数和差值的不确定性；既有 301 字的小样本不足以稳定判定 0.5 个百分点门槛，只能作为初筛，不能据此标记正式 QUALITY_ACCEPTED。
4. 敏感节点可保留静态 W8 CPU 路径；报告实际 W4 覆盖的权重字节、MAC 和 CPU 时间。混合精度不等于在一次失败的 chunk 中静默切后端，也不要求每节点重配 FPGA。
5. 优先保持当前完整 K 的逐输出列 scale。若引入 K-group scale，单个 INT32 总和不能再统一乘一次 scale；必须明确各组部分和及缩放/归约算法并重新预算。不得仅增加 scale 表却保留错误算术。
6. 对原图 FP32 Conv 改为 W4 是新的量化候选：明确从原 FP32 权重直接量化还是由冻结 W8 权重再量化，不能把两种方案的误差或性能混在一起。

### 6.3 W4A4 的进入条件

W4A4 只有在 W4A8 的测量显示激活带宽、A 存储或算术资源仍限制收益，且校准/质量证据可接受时进入。建立真实 4 bit 激活的 scale/zero-point、舍入、饱和、布局和尾部规则；绝不截去 A 的高 4 bit。若采用 U4/Za∈[0,15]，中心化范围为 ±15，K≤4096 的无 bias 累加界为 491,520，可评估有符号 20 bit 内部累加，但必须重做独立证明。不能照搬 W4A8 的 DSP 双路打包去宣称四路乘法吞吐。

W4A4 不缩小默认 INT32 输出，也不自动解决逐 work 往返。作为 I6 的单独 profile，质量未通过时主线继续使用 W4A8。

## 7. 有收益才扩大覆盖和融合

### 7.1 静态白名单选择

在新配对中，以完整调用时间和原图端到端变化决定节点是否进入 W4 PL 白名单。优先验证同形状不同权重身份，再加入不同 K/N 和尾 tile；按用户端侧目标分别比较资源较小与吞吐较大的候选。

历史 FFN3 out_proj_3 / _4 / _6 的 M/K/N 为 16/960/256、8/960/256、4/960/256。在 16 行阵列上行利用率分别为 100%/50%/25%；旧布局可能传输相同数量的填充与权重，CPU 成本却随 M 下降。缩成 INT4 不能消除这种几何低利用率。小 M 的列扩展、行打包或多上下文要有独立预算；初期允许这些节点留在 CPU。[逐节点形状与计时][E18]

### 7.2 Conv1 与 Conv2/激活边界

Conv1 具有较大的规则工作集和明确复用机会，可作为组执行与紧凑缓存的重要候选，但需要 W4 多语料质量和完整调用收益才启用。后续 Conv2 为 608×384×128，W4 B 同为 24 KiB；先复用已验证的控制/存储模式，单节点通过后才组合。[E11][Conv2 证据][E16]

历史 profile 中 Conv1、12 个 activation 节点、Conv2 分别约为 47.690、50.455、45.477 ms/Decode，总计占该 trace 的 12.13%。这是选择评估子图的依据，不是可直接消除的墙钟时间。[CPU profile][E17]

先比较保持算术顺序的 CPU 一次遍历后处理/激活，避免将贵重 PL 资源直接用于未经成本验证的浮点 Log/Exp。评估 Conv1→激活→Conv2 融合时，必须核对真实依赖、额外消费者、bias 与 FP32 残差顺序。

**关键限制：** 当前 Conv2 的动态量化对完整 [1,384,32,19] 激活求范围。完整中间张量为 233,472 个 FP32，即 912 KiB，超过 XC7Z020 总标称 630 KiB BRAM，尚未计其他资源。因此：
- 精确动态量化需私有 DDR 两遍处理或确定性重算，并把新增流量/时间计入完整调用；
- 每面板独立量化、静态量化或跨层重定点属于新数值 profile，需新的校准、CER 和状态验收；
- 不把 24 KiB 单面板缓存误当成已解决全张量量化依赖。[E11][E9][ONNX DQL][X4]

## 8. Agent 可执行任务包

所有编号是本轮新增任务，不重置或冒用既有 P4/P7 Gate。前一轮 T0～T8 的细项按下面映射复用，优先级以本文件为准。

| 任务 | 直接前置 / 负责人 | 交付与主要可写范围 | 退出条件 |
|---|---|---|---|
| I0 版本、预算、配对与质量口径 | 53c/T0a 和同源码配对可读；集成+独立验证 | scripts/benchmark、configs/verification、reports；复用 T0a 独立判据和最新 T5 配对，冻结新增 W4/板包身份、质量与正式测量协议 | 主机判据和公式可复算；板级子项单列，缺板不阻塞 I1/I2 |
| I1 W4 模型与部署产物 | I0 主机部分；M3/M4 | model_preparation 量化/pack、manifest/schema、固定节点绑定、CPU_W4 路径 | 独立 INT64/pack 对照；初筛及正式质量分列；实际常驻 packed 产物及例外清单 |
| I2 W4 16×16/32 微架构 | I0；M8 | compute_engine_top、m8_w4_broadcast_array；24/32 bit 对照、控制 bank、流水参数；复用 T1/T2 | 数学/故障边沿/II=1 全部通过；两个尺寸同约束 PPA，集成前不宣布部署频率 |
| I3 紧凑 M7、复用与输出 | I1 的格式合同、I2 接口；M7/M3 | m7_a_panel_cache、tile_ram、operand_reader、feed/work、result_store、axis_tx_packer、生成表；复用 T3/T4/T5/T7 | 整包与每 work 计数/Golden 一致；真实 bytes/命中/停顿；无旧 bank 污染；100 MHz 联合仿真 |
| I4 固定组执行和 M5 合同 | I0，I1 包格式；合同可与 I2 并行，集成与 I3 串行 | M5 UAPI/driver/HAL、M6 work_sequencer/寄存器/计数器、BD/DT/顶层；细化旧 T6 的 DMA 选择 | 实际 START/三路 IRQ 随组减少，短包/末组错误/取消/迟到完成及重试通过，整个 job 原子发布 |
| I5 全路径 break-even 与白名单 | I1 质量范围，I2/I3/I4 对应候选通过 | 固定模型路由、Linux 后端、完整调用测点、节点成本表 | 以优化 CPU 比较完整 W4 调用及原图系统；收益节点才启用，记录小 M/低收益例外 |
| I6 子图融合 / W4A4 | I5 的瓶颈证据；架构裁定后独立 profile | 先 CPU reference/质量/内存模型，再划定 M3/M4/M7/M8 写域 | 无未解决的全张量依赖；新增精度与性能各自通过；未通过不阻塞 W4A8 |
| I7 完整系统验收和发布 | 所选 I1～I5 候选；I6 如启用则需其 Gate | 实现、部署包、同条件原始证据与发布说明；复用 T8 | 完整 route/board/quality/perf/资源门分列，满足所选 profile 必要门才 release |

I3/I4 都触及 M7、顶层和生成表，同一文件一个 owner；允许分别完成独立设计/验证包，然后串行整合。沿用主计划 §14 的角色模型及通常最多两个子 agent，功能与验证分离。推荐第一批并行 I1 数值/产物与 I2 算术/资源候选；I4 先交合同，I3/I4 实现统一整合者。

**任务报告目录：** `reports/P4-001/<date>-int4-i2-<run_id>/`；I3 用 P4-003；I1/I4/I5/I6 用 P7-002 并关联对应 M3/M5 工作包；I0/I7 的正式测量用 P7-001，发布用 P7-003。每次用新 run ID，保留 plan/source/spec/model/golden/toolchain/board 全部身份。

### 8.1 每个任务的独立判据

- 数学：直接 INT64/逐步 FP32 oracle，与被测 packer/RTL 不共用实现；符号、零点、极值、奇数列、M/N/K 尾、跨片 K 累计和 24/32 bit 等价。
- 数据：独立字节模型检查每个输入、结果坐标、外部顺序、TKEEP、TLAST、实际 RX 长度；未出现过的节点/权重身份必须拒绝。
- 时间：错误/取消与旧贡献同拍；BRAM 返回未排空、AXIS 背压、最后结果/END 同拍故障、counter 溢出与 epoch 复用。
- 系统：预取消、在途取消、组首/中/末 work 故障、最后组失败、迟到/重复 IRQ、close/进程退出、恢复后的新 job，停机未证实则隔离。
- 性能：trace-on 只用于归因；trace-off 用于接受。原始记录由独立脚本重算，组数、IRQ、字节、频率和完整调用必须对应同一快照。

## 9. 验收目标与停止条件

### 9.1 分阶段目标

| 维度 | 本阶段目标 / 决策 |
|---|---|
| 精确性 | W4 PL 整数结果与同一 W4 INT64 oracle 完全一致；现有错误/取消/恢复合同不弱化 |
| 模型质量 | 依 §6.2 在测量前冻结的 CER/流式质量门；W4A4 单独验收 |
| 端侧权重 | 指定 W4 权重本体约为原 S8 的一半，实际 scale/padding/例外/重复驻留全部计账；不承诺全模型或 RSS 减半 |
| 资源 | 16×16 候选先验证 96 个配对乘法 DSP 预算与 24 bit 累加；完整设计含音频/控制/缓存重新报告，不给虚构 FF/LUT/功耗收益 |
| 同频收益 | 先在 100 MHz 核对完整调用、实际字节与通知下降；较大阵列和提频各做独立 A/B |
| 节点准入 | 建议完整 PL_W4 调用时间≤最快可用等价优化 CPU 路径的 80%（局部≥1.25×），同时不得让原图系统回退；不是 MAC-only 指标 |
| 系统第一里程碑 | 同条件 trace-off 的 CPU_ORIGINAL / PL_W4 配对中 S_e2e>1，给多轮结果、变异范围和统计方法；未超过测量噪声不得宣称净加速 |
| 后续工程目标 | 在已测覆盖率支持时争取至少 5% 整机降时，再扩大收益白名单；原项目全链 2× 目标保留其独立验收，不用本阶段小幅获益替代 |
| 实时与能耗 | 离线 RTF、配速回放积压、实麦连续性分别测；能耗仅在有真实测量手段时报告 J/音频秒，不能用 DSP 数推定功耗 |

若新配对中的可替代 CPU 墙钟比例为 p、完整替代路径局部加速为 s、新增外围开销归一化为 h，则规划模型为：

`T_new / T_cpu = (1−p) + p/s + h`

局部仅 1.25× 时，理想降时为 0.2p；即使覆盖 22.45% 且 h=0，也仅降时 4.49%。本例用历史 kernel 比例演示公式，正式决策必须换成新配对的可比墙钟分区，不能承诺两节点就获得 5% 或 2× 整机收益。

### 9.2 运行协议与停止条件

I0 预冻结 warm-up、语料、ORT 线程、CPU/PL 实际频率、顺序、温度/后台负载、日志开关和统计方法。候选筛选可用固定同 PCM 快速对照；正式结论至少进行 5 轮交错配对并报告每轮结果，使用既有冻结语料及必要扩充，独立于校准集。尾分位样本不足时明确限制，不能把单次最快结果当稳定收益。

- W4 精度不达标：缩小静态 W4 范围、改校准/量化候选并重新测；不靠更换对照音频掩盖退化。
- 16×32 只有峰值优势、完整调用无收益或资源/route 不满足：交付 16×16，并保留较大配置的失败证据。
- 组执行/复用后完整调用仍亏损：检查改图边界和节点覆盖，低收益节点留在 CPU；不要继续仅增加 MHz。
- 150/160 MHz 不闭合：先使用已通过完整实现和板测的较低频点，不把时序失败当可接受噪声。
- 工具/板卡不可用：继续主机量化、独立 Golden、可运行 RTL、公式/包界/故障 checker；相关实现/板测/性能门标 BLOCKED/NOT_RUN。

## 10. 与旧计划及现有 Issues 的关系

前一轮 T1/T2 的控制与累加优化并入 I2；T3/T4/T5/T7 并入 I3；T6 按 I4 的有界 Simple/必要时 SG 选择修订；T0/T8 并入 I0/I7。旧任务已有真实报告时复用并核验身份，不能把它们重置为未完成；T0a 已完成主机冻结，T3/T5 已有主机/RTL/综合、R2 系统时序、板级和流式配对证据；T5 实验 profile 仍为 deployable=false，正式多语料/并发/发布门不能据此自动关闭。新 I0～I7 仅表示 INT4 增量未开始。

Issue #17/#18 继续管理 W4 时序与标签校验；#11 管完整 Conv1 路径回退；#3 管加速 DMA 恢复。新协议风险先去重，具体复现缺陷再登记；本设计提交不关闭这些问题。公共接口、模块规格与测试合同必须在各实现任务开始前按评审结论版本化，本文件没有直接改变现行 RTL 行为。

## 11. 交给执行 agent 的起始指令

> 读取 main 的 ACCELERATOR_INT4_NEXT_PHASE_PLAN.md 和 AGENTS.md，分别固定 plan_commit/plan_blob 与最新经审阅的 source_commit；以 53c3208664c4cd798eaae8079f2c6589ed9feb2d 的 T5 系统为实现锚点，先检查是否有更新后代；f319 仅保留 W4 独立核历史身份。完成 I0 主机部分，随后并行推进 I1 W4 数值/紧凑产物和 I2 16×16/16×32 W4A8、24/32 bit 的独立候选。W8 保留对照，不把 W8 系统先获胜作为 W4 开工条件。I3/I4 先冻结格式、group、身份、取消和整 job 发布合同，指定同一集成 owner，再串行把紧凑 W4 接入已验证的 T5 A 复用、结果流水与固定组执行；不得退回重复传 A 的旧系统作为唯一对照。先比较 100 MHz 完整系统；只有同量化优化 CPU、原图 CPU、多语料质量和实际资源的证据支持时，才扩大白名单、选择 16×32 或提频。按 I0～I7 逐项记录 PASS/FAIL/NOT_RUN/BLOCKED，不以仿真或文档审查代替板测，不以 MAC 峰值代替 ASR 净加速。

## 证据索引

当前系统证据固定到 53c；W4 独立核和较早模型/板测证据固定到 f319。历史报告内部另有其原始实验快照；归档文件所在提交不表示实验使用了该提交全部源码。E20/E21 是当前性能基线，E22～E26 说明已完成优化，不与早期报告的 BLOCKED/NOT_RUN 状态混淆。

[E0]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/commit/53c3208664c4cd798eaae8079f2c6589ed9feb2d
[E1]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-006/20261126-issue9-streaming/summary.md
[E2]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-001/20261128-m8-clock160-pipeline/summary.md
[E3]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/docs/spec/implementation/M8_W4A8_BROADCAST_CANDIDATE.md
[E4]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/pl/rtl/dataflow/m7_projection_work.sv
[E5]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P7-002/20261126-linear-pos-gemm/summary.md
[E6]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P7-002/20261126-conv1-batch/summary.md
[E7]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P7-002/20261126-gemm-mapping-audit/summary.md
[E8]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/pl/rtl/compute/m8_w4_broadcast_array.sv
[E9]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-001/20261128-m8-clock-validation/raw/routed/routed_utilization.rpt
[E10]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/ps/ort_custom_op/fixed_projection_op.cc
[E11]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/docs/spec/implementation/M3_POINTWISE_CONV_GEMM_CANDIDATE.md
[E12]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/pl/rtl/dataflow/axis_tx_packer.sv
[E13]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/ps/driver/asr_m6_joint_probe.c
[E14]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/pl/rtl/control/work_sequencer.sv
[E15]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/scripts/build/build_navigator_m6_joint_probe.tcl
[E16]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P7-002/20261126-pointwise-conv2/summary.md
[E17]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P1-004/20261122-navigator-b1/profile-intra2-summary.json
[E18]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P7-002/20261126-gemm-mapping-audit/inventory.json
[E19]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/pl/rtl/compute/compute_engine_top.sv
[X1]: https://onnxruntime.ai/docs/api/c/struct_ort_api.html
[X2]: https://docs.amd.com/r/en-US/pg021_axi_dma/Field-Descriptions
[X3]: https://docs.amd.com/r/en-US/pg021_axi_dma/MM2S_DMACR-MM2S-DMA-Control-Register-Offset-00h
[X4]: https://onnx.ai/onnx/operators/onnx__DynamicQuantizeLinear.html


[E20]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/reports/P7-001/20261129-t5-streaming-profile/summary.md
[E21]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/reports/P7-001/20261129-t5-streaming-profile/raw/paired-profile-02.json
[E22]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/reports/P7-001/20261129-t5-board-integration/summary.md
[E23]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/reports/P4-001/20261129-throughput-t0a-20261128T235649Z/summary.md
[E24]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/reports/P4-003/20261129-throughput-t3-20261128T235649Z/summary.md
[E25]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/reports/P4-003/20261129-throughput-t5-20261128T235649Z/summary.md
[E26]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/reports/P7-002/20261129-t5-m5-tx-init/summary.md
