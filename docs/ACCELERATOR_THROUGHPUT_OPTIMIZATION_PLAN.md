# 加速核心吞吐优化执行计划

**版本：** 1.1  
**发布日期：** 2026-11-29（Europe/Berlin）  
**范围：** M8 时序与计算、M7 供数和复用、M5/M6 固定 work 执行、完整加速路径验收。  
**任务状态：** 本计划 v1.0 发布后的最新 53c 分支已完成 T0a 主机冻结、T3/T5 及对应 W8 系统/板测增量。分层进展见 §1.3；其余工作按实际证据判断，新 INT4 任务仍未开始。

导航：[主开发计划](AGENT_DEVELOPMENT_PLAN.md) · [微架构与 RTL 评估依据](reviews/ACCELERATOR_THROUGHPUT_REVIEW_20261128.md) · [性能口径](verification/PERFORMANCE_BENCHMARK.md) · [项目约定](../AGENTS.md)

**当前排程：** 用户已明确下一阶段重点为 INT4。[INT4 优化设计与执行计划](ACCELERATOR_INT4_NEXT_PHASE_PLAN.md) 的 I0～I7 为当前执行入口。本文件保留 T0～T8 的详细技术判据，按新计划映射复用；W8 是对照，不再作为 W4 开发必须先取得系统加速的前置。

## 1 执行入口与版本边界

### 1.1 先确认计划和实现分别来自哪里

本计划发布在默认分支 `main`。**当前实现基准更新为 `codex/throughput-t5-20261128T235649Z` 的 `53c3208664c4cd798eaae8079f2c6589ed9feb2d`，或经差异审阅的后代提交。** 初版从 `f31900ec87253cde0116c096d45abaf54305257a` 开始；53c 已包含 T3/T5 及 M5/HAL 和板测进展。 初版发布前的 main 为 `68fedf9817bde693e6ac3b7ded8fa589ce3e2e50`，不包含最新 W4A8 提频实现。不要直接在旧 main 上重做已经完成的流水优化，也不要把计划提交当作 RTL 基线。

允许新建隔离分支/worktree；保留用户和其他 agent 的工作区。计划、源码、模型和验证结果分别记录身份：

- `plan_commit`、`plan_blob`：实际领取的本文件版本。
- `source_commit`、补丁/源文件 SHA-256：本轮实现与验证快照。
- `spec_hashes`、`profile_hash`、`model/input/golden_hashes`。
- 工具版本、器件、时钟、显式参数、约束、生成表和 bitstream/driver 身份。

从实现分支建立的 worktree 可能没有这份新计划。始终可以从已固定的 plan_commit 用 `git show` 读取；无需为取得计划而合入整个 main。以下是 Bash 领取示例，在现有仓库中运行；不同 shell 使用等价命令：

```bash
(
set -eu
git status --short
git fetch origin refs/heads/main:refs/remotes/origin/main refs/heads/codex/throughput-t5-20261128T235649Z:refs/remotes/origin/codex/throughput-t5-20261128T235649Z
asr_plan_commit=$(git rev-parse origin/main)
asr_plan_blob=$(git rev-parse "$asr_plan_commit:docs/ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md")
asr_impl_base=53c3208664c4cd798eaae8079f2c6589ed9feb2d
git cat-file -e "$asr_impl_base^{commit}"
git merge-base --is-ancestor "$asr_impl_base" origin/codex/throughput-t5-20261128T235649Z
git show "$asr_plan_commit:docs/ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md"
printf '%s\n' "plan_commit=$asr_plan_commit" "plan_blob=$asr_plan_blob" "source_commit=$asr_impl_base"
asr_run_id=$(date -u +%Y%m%dT%H%M%SZ)
git worktree add -b "codex/throughput-$asr_run_id" "../ASR_Accelerator-throughput-$asr_run_id" "$asr_impl_base"
)
```

脚本默认使用精确 53c 基线，并在任一步失败时退出子 shell。若祖先检查失败，先解析真实来源。若要采用更新后代，先单独审阅 53c 到候选的差异、冻结具体 source SHA，再将脚本中的 asr_impl_base 改为已核对的 SHA，并重建受影响基线；不要自动选择未审阅的分支尖端。保存输出的计划和源码身份，切换到新 worktree 后重新读取该源码版本的 AGENTS、角色配置和相关规格。分支/目录已存在时使用新的 run ID，禁止覆盖。

### 1.2 先做什么

按 [INT4 计划](ACCELERATOR_INT4_NEXT_PHASE_PLAN.md) 完成 I0 主机部分，随后并行 I1 数值/紧凑产物与 I2 W4A8 微架构。T1/T2 归入 I2；T3/T4/T5/T7 归入 I3；T6 按 I4 的包界、DMA 能力和有界组合同细化；T0/T8 对应 I0/I7。先冻结共享规格，再由单一当前 owner 整合 M7、生成表和顶层。

没有 Vivado 或开发板时，继续完成可运行的量化、数学模型、独立 Golden、RTL、字节模型、checker 和故障场景；依赖缺失环境的门分别标 BLOCKED/NOT_RUN，不阻塞无依赖的工作。

### 1.3 53c 分支的已完成增量

- T0a：独立主机/INT64/FP64 W4 及字节判据已完成。
- T3：W8 16×16 overlap 已完成主机/RTL/综合，并作为后续板测对照。
- T5：4 FILL/44 HIT 的 A panel 复用、全64位generation、M6退休、M5/HAL变长输入已集成。R2 100 MHz 完整route WNS +0.077 ns / WHS +0.020 ns，真实板级恢复及流式同源码配对有证据。
- 最新流式CPU/T3/T5 Decode为26.095/28.304/27.234 s；T5仍未取得CPU净加速。其完整Custom Op为1.253 s、M6累计64.152 ms/30次Decode，三路IRQ仍各1440。
- 阶段性旧报告中的BLOCKED被后续相同范围证据补齐，正式质量/多语料/并发/发布门仍按合同；不能将W8结果直接升级为W4。

[当前系统与后续INT4安排](ACCELERATOR_INT4_NEXT_PHASE_PLAN.md) · [同源码配对](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/reports/P7-001/20261129-t5-streaming-profile/summary.md)

## 2 固定设计原则与目标

- 保持固定模型/子图/work 表架构，不建立动态算子调度器。
- M5 独占 DMA 编程，M6 控制本地计算；保持现有音频/推理所有权约定。
- 保留已板测 16×16 W8A8、100 MHz 配置作为系统对照；16×32 W4A8 为独立候选。
- W4 引入量化变化：整数实现与 W4 Golden 精确一致、识别质量相对 W8 的可接受退化是两个独立门。
- 当前 W4 核为 16×32、12 行 DSP/4 行 LUT、192 DSP、K64、总 K≤4096；新 INT4 计划同时比较 16×16 的资源候选与 16×32 的吞吐候选。
- 保留的 W8 对照实验目标（不是 W4 前置）：**T3+T5 后，W8 双投影 M6 窗口以≤3.0 ms@100 MHz 为工程目标**，对照历史约4.567 ms；若新基线不同，固定同条件目标约≥1.5×。这不是已测收益，也不要求 T3 单独达到。
- M8 保持连续合法向量 II=1；比较完整 work 的 cycles/frequency，不只看峰值或 WNS。
- 新 INT4 候选先以100 MHz完整系统对照，再按实际资源与收益评估150/160 MHz；200 MHz综合通过不等于部署通过。
- 所有候选最终以完整 Custom Op 与同 PCM/线程的系统配对收益判断，不把 MAC-only 加速比代替全链结果。

已有基础证据：

| 证据 | 数字与适用范围 | 来源 |
|---|---|---|
| 当前W4最佳160 MHz路由 | WNS −0.310 ns，TNS −22.151 ns，288个失败端点；关键路径73.2%为布线 | [原始时序](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-001/20261128-m8-clock160-pipeline/raw/lut205/routed160/routed_timing.rpt)、[路径](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-001/20261128-m8-clock160-pipeline/raw/lut205/routed160/routed_paths.rpt) |
| W4代表work | 4 work、6144个K向量、2048个结果、9151仿真拍；按100 MHz折算34.38 GMAC/s | [各轮报告](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-001/20261128-m8-clock160-pipeline/summary.md) |
| 历史W8两投影实板（T5之前） | 18,874,368 MAC/Decode；48 work；M6窗口约4.567 ms；完整HAL/ORT开销另外统计 | [配对报告](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-006/20261126-issue9-streaming/summary.md) |
| 既有8×8双缓冲 | OUT 8151→5117拍、FFN3 2271→1533拍；该配置100 MHz OOC通过 | [双缓冲报告](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P4-003/20261125-gemm-overlap-eval/summary.md) |
| 仅ioctl批量化 | 1140→30次ioctl，物理三路IRQ仍各28800，端到端未改善 | [Conv1批量报告](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P7-002/20261126-conv1-batch/summary.md) |

上述历史结果只能用于选择实验和检查账本；新源码必须取得与其身份相符的新证据。详细推导见评估依据。

## 3 状态、依赖和报告归属

T0～T8 是前一轮任务编号，与现有 P4/P7 任务对应；下表保留技术退出条件并更新已取得证据，不覆盖其他 Gate 的状态。

| 任务 | 直接前置 | 主归属 | 当前证据状态 | 主要退出条件 |
|---|---|---|---|---|
| T0a 主机基线 | 本计划、源码和输入可读 | P4-001；关联P7-001 | HOST_PASS（53c） | 冻结身份、判据、周期/字节模型和工具矩阵 |
| T0b 板级基线 | T0a、匹配板卡与部署包 | P7-001 | 单录音配对已取得；正式扩充待验 | 同条件CPU/W8板级基线与原始日志 |
| T1 控制局部化 | T0a | P4-001 | NOT_STARTED | 功能/事件回归；同约束OOC布局布线对照 |
| T2 24位累加 | T0a、冻结W4数值合同 | P4-001 | NOT_STARTED | 精确等价与24/32位PPA对照 |
| T3 双缓冲 | T0a、冻结W8/M7合同 | P4-003 | W8主机/RTL/综合及板测对照已取得 | 全work正确、恢复通过、同频周期下降 |
| T4 W4紧凑入口 | T0a、M7参数/布局合同；通常复用T3 | P4-003；关联P1-006/P4-004 | NOT_STARTED | 完整紧凑传输、W4 Golden、质量门分列 |
| T5 A panel复用 | T3、缓存/工作表合同 | P4-003；关联P1-006/P7-002 | W8系统/板测/流式证据已取得 | cache身份、实际字节及完整work收益 |
| T6 work分组 | T0a；实现前需组合同与DMA能力冻结 | P7-002；关联P3-004/P4-004 | NOT_STARTED | 组执行与整job原子发布、实际启动/IRQ减少 |
| T7 结果输出 | T0a计数证据、稳定M7/M8接口 | P4-003 | NOT_STARTED | 连续输出及外部AXIS判据、可量化收益 |
| T8 联合验收 | 相应候选已通过下层门；板级增益依赖T0b | P7-001/P7-002；发布关联P7-003 | W8部分门已有证据；W4/正式发布待验 | 完整route、板测、同条件完整路径收益 |

报告路径使用现有规则：`reports/<主归属task_id>/<YYYYMMDD>-throughput-t<编号>-<run_id>/`。T0a可使用`throughput-t0a`，T0b使用`throughput-t0b`。run ID不可复用，日期按Europe/Berlin记在报告中，单调计时和UTC运行标识另列。

## 4 写入范围与角色

遵循 AGENTS 和主计划§14～15的现行具名角色/模型。架构角色先确定新增合同，功能与验证分别负责；常规最多两个子agent，评审使用空槽。不要因每个任务都重读全仓库而浪费上下文，首先读本任务卡及直接依赖。

| 资源 | 实现负责人 | 验证负责人 | 集成负责人 |
|---|---|---|---|
| M8 RTL | T1/T2同一当前写入者，或独立A/B worktree后串行整合 | 独立算术、边沿谓词、TB/参考 | 统一参数和顶层接线 |
| M7 RAM/reader/feeder/store | T3/T4/T5/T7共享文件同一当前写入者 | 独立包/缓存/AXIS scoreboard | 顶层、工作表与共享filelist |
| M5 UAPI/driver/HAL | M5角色，T6限定具体文件 | mock/ARM32/物理完成与恢复验证 | ABI和部署包协调 |
| M3生成表/pack | M3角色维护源生成器 | 独立字节/数值参考，不能调用被测packer作oracle | 同源PS/RTL/验证常量与hash |
| BD、DT、XDC、公共头、manifest | 各模块提交具体需求 | 约束、兼容性与恢复审查 | 唯一整合写入者 |

任何任务的共享合同、顶层、生成器、BD/DT/XDC修改必须在派工包指定写入者。验证者不替功能方修改被测RTL。连续两轮同类修改无新增证据、合同歧义或越过写域时，把该局部问题交给技术裁决；存在架构取舍时再进入架构评审，独立任务继续。

## 5 T0 冻结基线与独立判据

### T0a 主机侧开工门

**实现/分析范围：** `scripts/benchmark/`、任务专属配置和报告；新增RTL计数器先明确可观察边界，由对应模块负责人实现。不得为诊断随意改变现行UAPI/寄存器偏移。

**验证范围：** 独立计数模型、事件账本和日志checker、输入/Golden身份核对。

至少固定三个profile：已板测W8系统对照、f319当前W4独立核、每轮新候选。记录阵列尺寸、DSP行数、K上限、signedness/zero point、流水开关、频率/时钟域、DMA宽度/模式/BTT、pack/layout和work表。

计数至少覆盖：

- AXIS输入有效字节/beat，`valid&&!ready`与`ready&&!valid`；参数、A、B分别统计。
- 合法MAC fire、提交、片边界、纯装载、装载与MAC重叠、结果收集、输出停顿。
- work启动/退休、缓存装载/命中/失效、结果字节。
- 软件构包、复制、提交、等待、组装；物理MM2S/S2MM/M6 IRQ分别统计。

把互斥状态周期和可重叠事件计数分开，不将嵌套时间相加。独立重算W8两投影18,874,368 MAC、48 work、TX 2,359,680 B、RX 49,152 B。保存W4四代表work及完整job两种口径，不能混用。

**Oracle：** 冻结ONNX/激活与独立INT64运算；冻结原规格的握手和故障谓词；字节模型从布局合同推导。旧RTL输出只作A/B诊断。

**退出：** 已保存source/plan/spec/input哈希、可复跑命令、工具缺口、独立预期和计数口径，即可放行T1/T3主机工作。W4质量评估需在运行前固定多语料、转录归一化、CER允许退化；未定阈值保留TBD，阻塞W4质量/部署门而不阻塞整数RTL工作。

### T0b 同版本板级基线

由板卡唯一操作者运行相同PCM、ORT线程和明确部署profile的CPU/W8配对，记录每个完整Custom Op、M6周期窗口、DMA实际长度、IRQ、积压/首条/final和内存恢复。重测历史报告已经优化过的软件路径，不能继续套用旧的整缓冲校验开销。

**退出：** 以当前真实配置取得原始板级数据和独立checker结果。未取得时，新候选只能报告host/RTL/route结果，不声称板级或端到端加速。

## 6 T1 M8控制局部化

**目标：** 缩短MAC合法性检查经flush到全阵列accumulator CE的关键路径，保持连续输入II=1。

**首读：** [M8 W4合同](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/docs/spec/implementation/M8_W4A8_BROADCAST_CANDIDATE.md)、[M8原型合同](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/docs/spec/implementation/M8_SYSTOLIC_PROTOTYPE.md)、当前路由top paths及Issue [#17](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/17)/[#18](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/18)。

**实现可写：** `pl/rtl/compute/compute_engine_top.sv`、`pl/rtl/compute/m8_w4_broadcast_array.sv`，及必要的新局部计算模块。共有约束/综合脚本由整合负责人维护。

**验证可写：** `pl/tb/compute/`的任务用例、`scripts/verification/`对应独立检查、任务报告。

**步骤：**

1. 以f319显式D3/descriptor pipeline参数重放，不重复实现已完成的预检、预打包和计数器缩宽。
2. 比较局部PE bank控制（优先4×8或4×16试验），使valid/clear/mask及CE末级驱动靠近负载；检查复制是否被合并。
3. 首轮保留同拍fault/cancel禁止旧贡献写入的行为。按ctrl→CE/R、A/B→DSP、贡献、反馈、输出mux分别报告路径。
4. 若仍受限，先由架构角色冻结“已校验输入/代际隔离/本地注册失效”的候选合同，再修改行为。中央结果屏蔽、旧RAM返回/乘积排空及quiescent必须被证明。
5. 逐MAC tag关闭仅限有身份和排空证明的固定直连profile；通用配置完整检查保留。单删tag不等于解决slice/q/W4 lane/cancel路径。

**Oracle/验收：** 独立INT64和逐拍事件谓词；首MAC与clear、续片、K=1/63/64/65、每字段高位错误、旧贡献与fault/cancel同拍、背压末结果/response、新tag立即重试。以同part/约束实际OOC route评估WNS/TNS/WHS/THS与周期；完整系统签核归T8。

**升级：** 改变故障边沿、ready/valid、提交延迟或quiescent须更新候选规格及验证判据。不得用false path/multicycle掩盖真实单周期逻辑，也不得仅凭综合扫频判PASS。

## 7 T2 W4内部24位累加

**目标：** 在W4固定范围内精确缩窄内部累加和选择网络，降低面积/布线负担。

**实现可写：** W4 array的内部宽度及最终符号扩展；与T1共享文件由同一写入者或独立A/B分支整合。外部INT32与通用W8接口保持原合同。

**验证可写：** 独立极值/前缀证明、24/32位结果比较和PPA汇总。

**前提与判据：** A中心化范围[-255,255]、W4[-8,7]、无bias、累计K≤4096，故所有前缀绝对值≤8,355,840<2^23。使用24位有符号内部值，最后一级扩展到INT32；不得把通用ACC_WIDTH、较大K或新bias配置静默套用同一宽度。

证明量`committed_work_K`是自本work首片清零以来、含所有前片的有效贡献累计数；现有每片重置的`committed_count`不能直接作为该不变量。

**验收：** K=4096全正/全负、中途换号、非零Za、signed/unsigned A、跨片、DSP/LUT行、奇数/无效lane、新work与取消；所有合法输出精确相等。比较真实24/32位LUT/FF、CE负载、反馈和mux路径。4096个理论寄存器位减少只是估算，报告实际工具结果。

若缩宽后反馈成为已证瓶颈，再评估交错部分和；普通插拍不能破坏逐K依赖和II=1。

## 8 T3 参数化16×16双缓冲

**目标：** 将已验证8×8的装载/计算重叠扩展到W8 16×16，同100 MHz降低完整work周期。

**实现可写：** `m7_projection_feed_overlap.sv`、`tile_ram.sv`、`operand_reader.sv`；`m7_projection_work.sv`中的接入由整合负责人统一。标准feeder保留作A/B参考。

**验证可写：** `pl/tb/dataflow/`与对应集成TB、独立包/向量/结果scoreboard及回放脚本。不存在的任务测试文件按既有目录归属创建。

**步骤/判据：**

- 参数化向量宽度、写地址、每段长度、端口与bank位；不能仅打开当前8×8专用OVERLAP_LOAD。
- 两个K64片的A/B原始总容量为4 KiB，物理RAM资源按实际端口映射确认。
- 明确FREE→FILL→READY→COMPUTE→FREE与两个状态机各自片号；计算消费完成之前不得重写bank。
- 独立oracle覆盖48个冻结work、源/汇背压、两bank满后第三片等待、释放边沿、响应错误与输入同拍、取消和在途RAM返回。
- 与串行版本相同包字节、Golden和频率；报告输入/MAC重叠与完整work周期，要求有效下降，不能只缩短TB等待。

T3单独不承诺≤3.0 ms：当前TX的理想输入时间已2.9496 ms，保持独占work时结果收集/发送还约0.3072 ms。该目标在T5复用后考核。

## 9 T4 W4紧凑传输与完整接入

**目标：** 让W4的权重字节节省体现到MM2S/M7，完成16×32真实数据路径。

**实现可写：** M3 pack/work表的源生成器（M3负责人）；M7 parser、RAM和reader（M7负责人）。顶层W4/D3/预检参数贯穿、共享常量、身份与配置由整合负责人维护。

**验证可写：** 独立pack/unpack、INT64参考、M7/M8/完整core TB、host图一致性和质量评估。Oracle不得调用本轮被测packer。

**固定合同：**

- 每字节低nibble对应较小列号；解包后符号扩展到M8的每权重字节。
- 16×32/K64满片为A 128 beat+B 128 beat；PARAM另计。
- 两投影M=32,N=192,K=2432/640，共24 work；原模板含8 B PARAM/work时TX=1,179,840 B，RX=49,152 B。
- 检查尾K、奇数有效列、最后nibble、屏蔽列、TKEEP/TLAST、缺字节/重复数据和取消后残留。
- 新配置完整绑定M3表、M6身份、M7布局、M8参数、DMA长度与manifest。

**退出分层：** W4整数/字节Golden精确一致；完整100 MHz route/板级验收交T8；相对原W8的流式CER按T0预冻结门槛验收。门槛仍TBD或未通过时，保留实验性能，不启用W4部署。不得将较低精度带来的收益计入同精度硬件A/B结论。

## 10 T5 A panel复用

本节的 W8 双投影复用已由 53c 完成并上板；新任务继承其 FILL/HIT 与 generation/退休合同，按 INT4 I3 扩展，最新系统对照见 §1.3。

**目标：** 在相同M tile的多个N tile间复用A，减少DDR输入，先在W8验证再移植W4。

**实现可写：** M7 A缓存/reader（M7负责人）；M3工作表源生成器（M3负责人）；缓存命令/身份及M6推进合同由整合负责人协调。

**验证可写：** 从冻结输入独立构造装载/命中/失效序列和预期字节，覆盖不同work、节点、M坐标与Za的交错访问。

**合同先定：** 缓存key至少能区分模型/节点或明确绑定的job、输入代际、M panel、K范围及必要量化上下文；容量、覆盖、reset/cancel/fault失效、请求完成与所有权均明确。缓存命中时不得重新取旧输入地址假装命中。

**目标账本：**

| 配置 | A panel容量 | 原TX | 只装一次A后的TX |
|---|---:|---:|---:|
| W8 16×16两投影 | OUT 38 KiB，FFN3 10 KiB | 2,359,680 B | 1,278,336 B |
| W4 16×32紧凑两投影 | 同上 | 1,179,840 B | 688,320 B |

表内保持原work数量和每work 8 B PARAM；新缓存协议头另计并更新模型。完整job输出不变，实际命中数/传输字节可由日志复算。

先以100 MHz的T3+T5考核完整M6窗口≤3.0 ms目标及完整Custom Op收益。进一步A/B各读一次属于后续候选：原始输入下界W8 688,128 B、W4 393,216 B；跨两个M panel同时保存全N INT32部分和需24 KiB或等价缓存调度，还要计入部分和带宽，不能直接宣称已达到该下界。

## 11 T6 固定work分组执行

**目标：** 减少实际启动、完成等待与物理中断，保留逐work核对和整个job的原子发布。

**实现可写：** M5负责人维护`ps/driver/asr_m6_joint_probe.c`、实际引用它的projection executor入口、M5公共UAPI和`ps/pl_hal/linux_projection_backend.cc`的必要部分；M6负责人维护`work_sequencer.sv`。BD、DT、寄存器协议与发布manifest归整合负责人。

**验证可写：** host/mock/ARM32/board恢复用例、外部输出哨兵、DMA/M6物理完成和长度checker。

**先设计、后实现：**

1. 按INT4计划I4先评估有界Simple组合包及匹配BTT profile；仅在容量/吞吐证据需要时选择有限SG链。两者都核对provider、IP/DT/driver及包界能力；M5继续独占DMA。
2. 按冻结profile固定组表；原2～4 work试验可复用，Conv1按M panel组合。明确输入/输出包界、S2MM预置、Simple包或MM2S链、每work实际长度和身份。
3. M6只按固定表推进本地work，不接管DDR DMA。
4. 成功组退休到job私有聚合；所有组成功后才向HAL/ORT发布整投影。中间任何组失败，调用方输出保持未修改，不能暴露前组部分结果。
5. 异常及时报告，取消/超时后的停写与回调隔离有证据后才回收/重用；按组和整个job分别记录状态。

17-bit BTT单次上限131,071 B，而两个OUT W8 work为155,664 B；禁止在原profile直接拼成一笔Simple传输。可经完整IP/DT/driver版本升级采用更宽BTT的有界组合包，或采用已核验的多BD链。新INT4计划另给W4分组字节预算；任何方案都需版本化包界和恢复合同。

**验收：** 错长度、预取消、在途取消、组中间work失败、最后组失败、旧IRQ迟到、恢复后同fd重试；每worktag和actual length可追溯。分别统计每work逻辑BD数、M5链提交/doorbell、M6组START和三路物理IRQ，SG可以保留同样的逻辑BD数；要求实际提交/通知开销及完整job墙钟降低，不强求BD数下降。已有ioctl批量化不能当成本任务完成。关联[#3](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/3)、[#11](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/11)。

## 12 T7 结果读出与AXIS流水

**前置决策：** T0表明该阶段仍占有意义的时间，且不会推迟更高收益任务。

**实现可写：** `axis_tx_packer.sv`、`result_store.sv`；必要的M8结果mux/双lane输出由相应负责人维护，接口改变先版本化。

**第一步：** 带credit的顺序RAM预读，使持续ready时可一拍一beat；保留all_results_ready、最后写提交和取消时已承诺beat的行为。

**第二步候选：** M8分层选择+弹性寄存；需要降低周期时再支持两项INT32/拍。仅增加选择网络寄存不会自动把输出吞吐翻倍。

**Oracle/验收：** 外部S2MM AXIS只携带TDATA/TKEEP/TLAST和握手；scoreboard按固定work行优先布局推导预期坐标，核对字节顺序、TKEEP/TLAST、背压稳定和取消时已承诺beat。使用同形状不同向量防止换序漏检。另在M8→ResultStore接口监视result_tag/row/col，在M6工作响应核对work_rsp_tag与active_tag，不要求新增AXIS sideband。取消/最后beat/response边沿必须符合合同。对四个满tile，双lane在其余开销不变时9151→8127拍只是估算，实际比较新周期、PPA和完整路径。

## 13 T8 集成、频率与系统签核

每个候选按层推进，相关代码改变后更新快照并重跑受影响检查：

1. **HOST_PASS：** 独立数学/包/接口oracle与输入身份通过。
2. **RTL_PASS：** 正向与负向协议、全部指定工作和恢复通过；记录实际周期。
3. **ROUTE_PASS：** 完整M6/M7/M8/DMA/时钟配置的setup/hold通过，WNS≥0、TNS=0、WHS≥0、THS=0，功能路径约束完整，全部可布线网络已路由、路由错误为0、必需时钟和跨域检查有效；保存原始报告、器件和clock信息。推荐争取+0.2 ns setup余量，不用它替代完整检查。
4. **BOARD_PASS：** 匹配bitstream、模型、工作表、driver和DT，真实长度/完成/Golden及恢复通过。
5. **PERF_ACCEPTED：** T0b同条件配对；每节点完整Custom Op和系统首条/积压/final/离线RTF分别判断收益。按预冻结warm-up、重复次数、语料与分位口径报告。
6. **QUALITY_ACCEPTED：** W4相对W8的质量门独立通过。
7. **RELEASE_READY：** 只有所选部署profile全部必要门通过，才进入P7-003发布；主机或OOC候选始终单独标识。

现有顶层为同域配置。若核心与AXIS一起提频，DMA/互连/M7共同验时序；若采用不同频率，必须明确CDC、跨域reset/cancel/完成握手与计数口径。不能把100 MHz AXIS的0.8 GB/s输入能力随核心频率自动放大。

实板由一位操作者占有，记录原配置、测试期间状态和恢复结果。与音频并行时验证HP1连续性，不能为HP0性能破坏现有采集。仅修改文档无需执行RTL/板测回归。

## 14 每个任务必须交付什么

沿用主计划§15模板，至少提供：

- 任务ID、实现/验证/集成角色、各自可写范围与本次变更；
- plan_commit/plan_blob、source commit或patch哈希、规格/模型/profile/工具/输入/Golden身份；
- 独立oracle的来源、算法/事件判据，及与被测实现的独立性说明；
- 每条实际命令、工作目录、环境、退出码、原始日志；
- HOST、RTL、SYNTH、ROUTE、BOARD、PERF、QUALITY分别为PASS/FAIL/NOT_RUN/BLOCKED/N/A；
- 周期、字节、有效MAC、频率、LUT/FF/DSP/BRAM、完整调用和端到端指标，区分实测/仿真/估算/目标；
- 当前失败、已排除假设、下一项可执行实验、未运行原因和所需环境；
- 已有Issue关联与新增风险去重，禁止凭推测关闭#17/#18；
- 交接时的文件归属、worktree/分支和开发板状态。

当前首次执行的最小交付是INT4计划I0报告与I1/I2任务包；本文件T项作为其技术子项引用。随后依门继续，无需为已授权的常规实现选择反复等待用户确认；涉及真实访问/资源能力缺口时，准确记录受影响门并继续独立工作。
