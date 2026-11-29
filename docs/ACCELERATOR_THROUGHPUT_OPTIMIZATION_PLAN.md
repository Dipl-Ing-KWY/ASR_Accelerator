# INT8 加速器供数、调度与利用率优化执行计划

**版本：** 2.0 · 2026-11-29（Europe/Berlin）  
**状态：** 当前 P4/P7 唯一加速器优化执行入口；U0～U8 为新增工作，尚未实现或验收。  
**范围：** 固定 Zipformer Small CTC INT8、16×16 输出驻留阵列、100 MHz、U8 A/动态 Za、S8 B/Zb=0、INT32 累加/输出；继承 T3/T5。先解决 PS 热路径、M5/M6 组调度、M7 数据供给与结果回收，取得可重复的完整 ASR CPU 净加速。  
**排程决定：** 取消此前 I0～I7 INT4 开发计划；本轮不领取 INT4 量化/紧凑格式/新阵列、W4A4、M8 提频或扩大 DSP 阵列任务。历史实验与规格保留，不改变其证据状态。恢复精度切换必须由用户另行决定，不能由 agent 自动启动。

导航：[主开发计划](AGENT_DEVELOPMENT_PLAN.md) · [项目约定](../AGENTS.md) · [目录归属](PROJECT_STRUCTURE.md) · [性能基准](verification/PERFORMANCE_BENCHMARK.md) · [历史微架构评估](reviews/ACCELERATOR_THROUGHPUT_REVIEW_20261128.md)

## 1. 领取与身份

本文件在 main；实现基线是 `codex/throughput-t5-20261128T235649Z` 的 `53c3208664c4cd798eaae8079f2c6589ed9feb2d`（本次核对该分支与此 SHA 一致）。计划提交不是 RTL 基线。开工前重新检查分支尖端及后代差异、工作区状态、板包/工具能力；仅采用明确审阅并冻结的源码 SHA。建立隔离 worktree，不覆盖其他 agent 的修改，不为取得文档而把旧 main RTL 合入实现分支。可从固定 plan_commit 用 git show 读取本文件。

```bash
(
set -eu
git fetch origin refs/heads/main:refs/remotes/origin/main refs/heads/codex/throughput-t5-20261128T235649Z:refs/remotes/origin/codex/throughput-t5-20261128T235649Z
plan_commit=$(git rev-parse origin/main)
plan_blob=$(git rev-parse "$plan_commit:docs/ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md")
source_commit=53c3208664c4cd798eaae8079f2c6589ed9feb2d
git cat-file -e "$source_commit^{commit}"
git merge-base --is-ancestor "$source_commit" origin/codex/throughput-t5-20261128T235649Z
git show "$plan_commit:docs/ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md"
printf '%s\n' "plan_commit=$plan_commit" "plan_blob=$plan_blob" "source_commit=$source_commit"
run_id=$(date -u +%Y%m%dT%H%M%SZ)
git worktree add -b "codex/int8-util-$run_id" "../ASR_Accelerator-int8-util-$run_id" "$source_commit"
)
```

如需采用新后代，先审阅差异并显式替换 source_commit，再重建受影响基线。任何领取检查失败即停止该脚本。记录 plan_commit/plan_blob、source_commit、规格/模型/输入/Golden/工作表/bitstream/driver hash、器件和工具版本；在新工作区重新读取其 AGENTS.md。没有板卡或 Vivado 仅阻塞对应门，主机、独立参考和可运行的 RTL 工作继续。新候选标记 deployable=false，不能用旧板测代替新版本的验收。

## 2. 已有证据与瓶颈预算

T0a 主机冻结、T3 16×16 双缓冲和 T5 A panel FILL/HIT（4 FILL/44 HIT）、64-bit generation 与退休、变长 HAL 直接提交及 TX 初始化/日志优化已取得证据；不重做。T5 R2 整机 100 MHz WNS +0.077 ns、WHS +0.020 ns、TNS/THS=0，15130 LUT、11027 FF、20 RAMB36、4 RAMB18、192 DSP。R3 的宽 key 试验时序失败并已退回 R2，不自动采用。正式多语料、实麦并发与发布门未因此关闭。[板级集成][E2] [T5 RTL][E3]

当前同源码配对 02：19.114667 s 固定 PCM、30 次 Decode、ORT 双线程；T5 与 CPU 的 partial/final/样本边界一致。[流式报告][E0] [原始 profile][E1]

| 指标 | CPU_ONLY | T3 W8 | T5 W8 |
|---|---:|---:|---:|
| Decode 累计 | 26.094596 s | 28.304014 s | 27.234301 s |
| 两投影完整 Custom Op | 未同边界单测 | 2.244176 s | 1.253411 s |
| M6 窗口累计 | — | 104.754 ms | 64.152 ms |
| 每路物理 IRQ | — | 1440 | 1440 |
| 双投影 TX / Decode | — | 2,359,680 B | 1,278,336 B |

固定 OUT、FFN3 分别为 M=32、N=192、K=2432/640；各 24 个 work。一次 MAC 记一个运算。每 Decode 18,874,368 MAC，48 work，RX 49,152 B。峰值 16×16×100 MHz=25.6 GMAC/s，理想 K 接收 73,728 拍=0.73728 ms。

| 同一工作量的窗口 | 时间/Decode | 有效吞吐/利用率 |
|---|---:|---:|
| T5 无背压联合 RTL M6 | 195,696 拍 / 1.957 ms | 9.64 GMAC/s / 37.7% |
| T5 流式实板 M6 | 2.138 ms | 8.83 GMAC/s / 34.5% |
| T5 完整 Custom Op | 41.780 ms | 0.452 GMAC/s / 1.76% |

利用率指有效 MAC/对应窗口的理论算力，不是测得的 DSP toggle 占空比。M6 START→输出握手含 DMA/控制等待，不能称为纯 MAC 执行。诊断 A/B 的约 3.1 ms M6 与此流式窗口不同，不混用。T5 仍比 CPU 慢 1.139705 s（37.99 ms/Decode）；若其他时间完全固定，则两投影需降至约 3.79 ms/Decode 才达到旧配对 break-even；此为反事实预算，不是实测 CPU 同边界时间。即使理想消除 M6，也只追回差距的 5.63%。

| T5 分项（两投影/Decode） | 时间 | 归因 |
|---|---:|---|
| M5 全量 buffer 校验 | 15.497 ms | 512 B scratch 复制、TX memcmp、前后 guard 扫描 |
| Custom Op pack | 10.483 ms | 其中 init 6.641 ms、lookup 2.288 ms、weight 1.028 ms、dynamic 0.499 ms |
| M5 等待与状态 | 6.824 ms | 含 M6 运行；不可重复相加 |
| M5 copy/aggregate | 2.916 ms | staging、聚合 |
| M5 用户输入快照 | 2.794 ms | vmemdup_user |
| HAL 提交前连续性检查 | 0.006 ms | gather 已解决，不重新优化旧瓶颈 |

来源：[E1]、[M5 driver][E4]、[Custom Op][E5]、[HAL][E6]。分项有嵌套/重叠，禁止直接求和。必须测 CPU 原图优化 kernel、同改图/同边界优化 CPU 与真实 PL；不能把 ORT 融合破坏误算为硬件速度。

### 2.1 Roofline 与数据账本

每个有效 K 向量从片上送 16 B A + 16 B B，要求 3.2 GB/s 内部带宽。当前单 64-bit AXIS @100 MHz 理论 0.8 GB/s；T5 HIT 即使 A 驻留仍需 16 B B/拍（1.6 GB/s）。按有效 TX 字节、不含 DDR 仲裁、RX、阵列排空及调度：

| 布局 | TX/Decode | 理想 TX 下界 | 带宽吞吐上限 | 峰值比例 |
|---|---:|---:|---:|---:|
| T3 A/B 重复 | 2,359,680 B | 2.9496 ms | 6.40 GMAC/s | 25.0% |
| T5 A 复用 | 1,278,336 B | 1.59792 ms | 11.81 GMAC/s | 46.1% |
| A/B 各加载一次 | 688,128 B 原始有效数据 | 0.86016 ms | 21.94 GMAC/s | 85.7% |

末行 A=32×(2432+640)=98,304 B，B=192×(2432+640)=589,824 B；若仍保留每 work 8 B PARAM 则总计 688,512 B，实际新协议头/对齐另记。T5 观测总窗口推算 0.598 GB/s 是 TX/M6 窗口平均值，不是 DDR/DMA 峰值。64-bit HP/DDR 真实读写和音频并发带宽需独立测量。只加深 FIFO 或提升 M8 时钟不能突破当前复用布局的带宽上限。

## 3. 任务顺序与责任

| 任务 | 优先级 | 前置/归属 | 退出证据 |
|---|---|---|---|
| U0 性能观测与同边界 CPU | P0 | 领取；P7-001/P4-003/P3-001 | HOST 账本、板级测点/计数器和带宽微基准 |
| U1 轻量化 PS 执行 | P0 | U0 主机冻结；M5/P7-002 | 安全合同与正负例；正常校验开销目标下降≥90% |
| U2 权重池与 buffer 复用 | P0 | U0 主机冻结；M3/M4，HAL 边界由 M5 | 构包目标下降≥80%；字节/内存/所有权证据 |
| U3 固定组自主调度 | P0 | U0、组合同；M5/M6/M7/P7-002 | 实际启动/三路物理 IRQ 减少≥6×，目标12× |
| U4 A/B 双复用 | P1 | U3 稳定合同；M3/M7/P4-003 | 双投影 TX 约0.69 MB，独立数值/字节/缓存判据 |
| U5 连续 K 计算 | P1 | U0 计数；M7/M8/P4-001/P4-003 | 非末片不强制排空；II=1 与完整 work 正确 |
| U6 结果流水 | P1 | U0 计数；M7/M8/P4-003 | 常 ready 时 AXIS II=1；跨 work 输出/计算重叠候选 |
| U7 带宽扩展 | P2/CONDITIONAL | U4～U6 后瓶颈证据；P3-001/P4-005 | 实际带宽和完整性能收益；CDC/route/板级验证 |
| U8 白名单与整机验收 | P2 | 候选局部净收益及完整门；P7-001/P7-002/P7-003 | 同精度原图 CPU 多轮净加速；资源/功能/恢复 |

全部新增 U 项初始 NOT_STARTED；旧 T0a/T3/T5 按已有范围 PASS，T0b 已有单录音配对、需扩充。旧 T6→U3、T7→U6、T8→U8；T1 高频控制、T2/T4 低精度专用任务不在当前排程。U0a 先冻结主机判据，再并行 U1/U2 的独立写域；U0b 板测可并行，U3 设计可提前、实施需冻结接口并与 U1/U2 的共享文件串行整合。U4/U5/U6 可独立工作区试验，同一共享 RTL/生成表只能一个当前 owner，最终以单因素 A/B 再集成。遵循主计划 §14–15 的角色策略，通常最多两个子 agent；功能与独立验证分开。

## 4. U0：可归因的性能计数与基线

**写域：** scripts/benchmark、configs/verification、各模块对应的新增只读诊断计数及测试。先冻结计数边界和寄存器版本，不直接修改原 UAPI 偏移。

- U0a：独立 INT64 Golden 与原 ONNX 固定权重/激活、M3 schedule、输出行优先顺序、字节和 K 向量账本，保持现有 U8−Za/S8/INT32 合同。固定模型、PCM、线程、频率、DMA/BTT 和部署身份。复用已有 T0a 主机证据。
- 按 work/group/job 分别观测 RX valid&&ready、valid&&!ready、ready&&!valid；A/B/参数字节；MAC valid/ready/fire、有效 lane MAC、提交、纯装载、重叠、排空、结果收集、TX fire/阻塞；记录 work 之间空闲及 group 内间隙。互斥状态账本闭合，重叠事件另列；64 bit 计数器快照原子性、清零和 wrap 规则明示。M6 总周期不得冒充纯计算时间。
- PS 记录 Custom Op lookup/init/weight/dynamic/pack、HAL、快照/复制/verify、DMA prepare/submit/issue、IRQ、回调、readback、ACK、reorder；每路物理 IRQ 与逻辑 BD/实际 doorbell 单独计。
- U0b：在真实加速 HP0 通路做 MM2S、S2MM、双向、不同包长/burst、连续大包、空载与音频/CPU 并发测试，测 payload GB/s、p50/p95/抖动、有效 beat、停顿；不能用 loopback 峰值代替完整 feeder 带宽。CPU_ORIGINAL 原图优化路径、CPU_CUSTOM 同改图同边界优化 CPU kernel、PL_T5 同精度路径同时保留，保存优化图和输入哈希。独立标量 Golden 不是性能分母。冻结多语料、预热、至少多轮交错 A/B、trace-off 主结果和 trace-on 归因，CPU 频率/线程/温度/音频节奏一致。

退出：主机账本与工具/测试矩阵可复算后 U1/U2 开工；实板计数对真实事件账本与独立微基准通过，才可宣称物理瓶颈。缺板标 BLOCKED，不以估算代替。

## 5. U1：分离诊断与正常执行（先做软件）

**写域：** ps/driver/asr_m6_joint_probe.c、实际 projection executor、M5 公共 UAPI/后端；测试在 tests/dma/。现有 projection_exec_verify_buffers 每 work 全量读 TX 和 padding，512 B scratch 复制再比对。先测实际 DMA buffer 类型、cache 属性及 guard 扫描字节；用单因素 A/B 找主要成本。

1. 先保持检查行为，评估更高效的批次比较、精确分配、减少无效初始化和重复扫描；再设计明确版本的 DIAGNOSTIC/PERFORMANCE 合同。
2. 正常模式保留受控 DMA 地址、不可变输入所有权、长度/边界、合法 tag/generation、三方完成及实际长度、DMA 屏障、必要边界保护、超时/取消/停止证明。只有证明全量 TX 重读属于诊断冗余且替代措施满足现行安全合同后，才可在性能候选中移除；不能通过删除必须检测的 guard、数据损坏或迟到事件验收来取得性能。诊断模式保留原检查及故障注入；如果安全边界有变化先评审并版本化，发布门单列。
3. 在 M5 安全 copy/snapshot 语义未被替代之前保留 vmemdup_user，不直接信任可被用户修改或释放的指针。DMA buffer 缓存/屏障及 provider 所有权一致。
4. 保留整 job 成功才发布；任何中间错误、超时、信号、错误长度、迟到 IRQ、缓冲越界、恢复失败都不得返回部分输出/过早回收；不得弱化停写与 quarantine。

验收：主机/ARM32 构建、独立故障注入与实板回归；同条件全量校验时间基线 15.497 ms/Decode，正常路径目标≤1.55 ms，诊断模式单列；报告完整 Custom Op 改善和实际新增内存，不声称本项必然达到 CPU break-even。

## 6. U2：静态权重池和动态 buffer 复用

**写域：** ps/ort_custom_op/fixed_projection_op.cc、M3 打包/工作表生成器、M4 运行时；ps/pl_hal/linux_projection_backend.cc 由 M5 owner 整合。

- 查清 pack 中 init/lookup/weight/dynamic 的真实工作，模型加载时验证节点 ID、shape、权重 hash/布局、scale 与表身份，复用已存在预排模板；以单个可信静态权重 backing、预分配动态 A、descriptor/结果 buffer 降低逐调用初始化、查表、复制。保持当前 T5 FILL/HIT 变长合同和 HAL 直接提交，不回退至 T3 重复搬 A。
- 首版保留受控连续包，明确需要填充/更新的动态区和固定区；不让旧激活泄漏到下一 job。比较模板常驻、精确初始化与整包复制；统计 CPU copy/DDR 字节、冷启动、稳态 RSS/PSS/CMA 和并发占用。静态 DDR 预布局不等于 PL 权重缓存，不把减少 CPU copy 算成实际 AXIS 字节减少。
- 如需一次安全复制或复用 mmap/coherent buffer，先冻结 buffer handle、映射、引用计数、所有权、cache 同步与 DMA 完成后归还；不直接使用不受控用户虚拟地址。后续 SG 可引用独立 A/B 段，但不是 U2 前置。
- 验收：独立字节 oracle（禁止用被测 packer 作为参考），相同固定权重与动态 Za、交替输入、不同节点同形状、失败/取消/重试、并发/生命周期；INT32 输出及 ORT 状态等价。构包基线 10.483 ms/Decode，目标≤2.10 ms，记录实际分项；每次提交 TX/RX 与冻结账本一致。

## 7. U3：由 work 往返变为固定组执行

**写域：** M5 executor/UAPI/HAL；M6 pl/rtl/control/work_sequencer.sv；M7 parser/feed/store/packer；M3 同源表、BD/DT/manifest 由唯一集成 owner。固定工作表，不引入通用 scheduler，M5 仍独占 DMA，M6 只自主推进本地计算。

当前每 work：准备 buffer→配置→S2MM arm→M6 START→MM2S issue→等待 MM2S/S2MM/M6→状态/长度/guard→ACK。当前 48 work/Decode、三路物理 IRQ 各48；仅 ioctl 批量化已证明不能自动减少 IRQ。[历史 Conv1 批量][E10]

| T5 W8 输入 | OUT | FFN3 |
|---|---:|---:|
| FILL work | 77,832 B | 20,488 B |
| HIT work | 38,920 B | 10,248 B |
| 一组 FILL+HIT | 116,752 B | 30,736 B |
| 一 M panel，FILL+11 HIT | 505,952 B | 133,216 B |
| 一 M panel RX 有效结果 | 12,288 B | 12,288 B |

先用 BTT17（131,071 B）验证两个 OUT work、含真实 FILL→HIT 的有界 Simple group。上表为旧 8 B PARAM/work 布局，不含新组头；实际容量重新核对。下一候选 BTT19（524,287 B）容纳每个 M panel 一组，目标每 Decode 四组、48 个内部 work、外部 START 与各路成功 IRQ 48→4。FFN3 完整 panel 已超 BTT17。IP/BTT、DT、provider/驱动、地址对齐、无 DRE、RX 提交容量与实际长度、DMA 可用内存同步核验；组最后一个 work 才送外部 TLAST，不可直接拼接旧 TLAST 包。仅在 Simple 组合包容量/复制/并行性有证据不足时引入有限 SG（核验 BD SOF/EOF、实际长度、provider 与恢复）；SG 的逻辑 BD 数和物理 IRQ 是不同指标。

先冻结 group descriptor、work/包界/长度、M6 状态、S2MM→START→MM2S 顺序、group 本地退休与整 job 结果发布。组内 A FILL 可以在明确的内部 work 完成规则下允许后续 HIT，不能伪造外部 DMA 成功；整组 DMA 失败使同 job 缓存、所有暂存结果无效。group 成功仅进入 job 私有聚合；所有组成功才向 HAL/ORT 原子发布。正常通知合并，异常及时报告；旧 callback/IRQ、RAM 返回、输出在途停写证明后才能回收。预取下一 work 与当前计算/结果回收解耦，先实现正确自主推进，再比较跨 work overlap。

验收：独立包/输出/状态 scoreboard；短包/过长、错误 TKEEP/TLAST、错误 tag/长度、首/中/末 work fault、最后组失败、任意边沿 cancel、迟到事件、复位恢复与同 fd 重试；实板物理 IRQ/doorbell、M6 START、完整 job 墙钟。两 work 只作为初步验证，阶段目标≤8组/Decode、进一步4组；不以减少 ioctl 或仅内部 work 数变化宣告通过。

## 8. U4：A/B 双操作数复用

**写域：** M3 工作表/布局、M7 feeder/RAM/reader/cache；共享 M6 接口、HAL 组表与顶层由集成 owner。已通过 T5 A 缓存/64 bit generation/匹配退休证据直接继承。

首选评估 N→M→K 调度：保留两个 A panel，加载一个完整 B panel，连续完成 M0×B 和 M1×B 的完整 K，再换 B；输出 tile 各自累加完整 K，不需要同时保存全部 N 部分和。OUT 两个 A panel 76 KiB、一个 B panel 38 KiB（共114 KiB 原始容量）；FFN3 分别20/10 KiB。若 B 全 panel 双缓冲 OUT 原始容量152 KiB。现有 20 RAMB36+4 RAMB18 不代表新缓存映射，逐 bank 计算端口、深度、BRAM/LUTRAM、读带宽、初次装载、B 预取与物理路由。按单完整 B panel、双 B panel 或小 K slice B 复用对照；K 外循环方案必须明确多组部分和（若同时保持两个完整 M×N panel 为24 KiB，若仅当前 N tile 的两个部分和则2 KiB，另计读写/上下文），不得混用不同方案的预算。

冻结 A/B key（节点/shape/模型权重/输入 generation/M/N/K/Za）、bank ownership/读写端口、部分和生命周期、错包和 reset/cancel/abort/迟到 RAM 返回处理；B 可在同 job 两 M tile 间复用，禁止无身份跨 job 使用。固定输出顺序变更同步 HAL 独立重排。先仿真完整 48 work 再 route 和实板。目标有效数据 688,128 B，若保持旧 PARAM 则 688,512 B，新头另记；相对 T5 输入减少约46%。检查 actual TX、命中次数、每项 INT32、故障恢复、M6 时间、资源。不能只用理论字节收益宣称板测 PASS。

## 9. U5：计算分片和装载分片解耦

**写域：** M7 feeder/operand_reader、M8 compute_engine_top 与 systolic array 相关 RTL；共享接口先冻结。当前 M8 每 K64 slice 进入 DRAIN→RESP，16×16 最远 PE 传播 30 拍；共1152 slice/48 work。连续 K 的理论名义排空从34,560拍降至1,440拍（最多省33,120拍=0.3312 ms 的阵列阶段，装载重叠会减少系统收益）。首选保持 K64 ping-pong 装载、一次完整 work 连续 K 向量，只有最后有效 K 后排空；另可比较 K128/K256 合法 buffer 候选。连续供数时 II=1，缺数时正确传播 valid/bubble 或按定义停顿，禁止重复/丢失贡献。保持同 tile 累加、严格 K 次序、首清零/尾 mask、tag/合法性、K=1/63/64/65/4096、尾 tile、跨 bank、任意背压和 cancel/fault 同边沿。逐片数据完整性与 bank 释放条件仍保留，不能在旧贡献未完成时开始错误上下文；对 INT64 与独立逐事件参考精确一致。记录 MAC fire、drain、ready_without_valid、完整窗口和同100 MHz PPA；不以减去理论排空直接估算实际 M6。

## 10. U6：结果预读与跨 work 重叠

**写域：** pl/rtl/dataflow/axis_tx_packer.sv、result_store.sv、必要的 M7/M8 结果读出接口。当前 rd_en 需 !read_pending && !m_axis_tvalid，常 ready 下约3拍/64-bit beat。先加有 credit 的2～4 entry FIFO，RAM 同步返回、队列在途和 AXIS stall 均计入；稳定 ready 下 II=1、TDATA/TKEEP/TLAST 在停顿时稳定。49,152 B 共6,144 beat，理论 packer 阶段可省12,288拍=0.12288 ms；Conv 等大输出节点收益需另测。保留 INT32 不截位。再以计数证据决定 result 双缓冲和每拍两个 INT32 的 M8 读出；当前单结果/拍收集与 AXIS 打包是不同阶段。work n+1 清累加不得污染 n 的未退休结果；group 末尾 TLAST、奇数尾项、cancel 时已经承诺 beat、旧 RAM 返回和整 job 发布均独立验证。

## 11. U7：物理带宽决策（有证据再做）

在 U4～U6 已测试后，按 U0 计数判断 DDR/DMA 饥饿是否仍主导、实际 DDR/HP 可用余量、音频并发。比较 64-bit AXIS @100 MHz 基线、独立数据时钟 150/200 MHz（理论1.2/1.6 GB/s）、双64-bit HP/数据通道@100 MHz（理论1.6 GB/s），先做最小独立实验。Zynq-7000 HP 最终共享 DDR；128-bit PL 侧不等于 HP0 带宽翻倍，不引用 ZCU104 数字。新时钟/CDC、async FIFO credit/复位、IP 时钟及 AXI/DDR 仲裁、DT/provider、真实持续吞吐、音频掉样、完整约束/PPA 和板级恢复各自验收。若计算/输出/调度仍主导或实际收益不足，标 NOT_NEEDED/DEFERRED 并保留100 MHz，不盲目增宽、加速 M8 或增加 DSP。

## 12. U8：端到端验收与有收益的静态扩展

固定同一模型、权重、量化、PCM、chunk、ORT 线程、CPU/PL 环境；CPU 原图优化分母始终保留，同改图优化 CPU 用于归因，独立 INT64 只用于正确性。对每一候选记录完整 Custom Op（构包、复制、DMA、计算、完成、重排、反量化等同一边界）、完整 Decode、首条、final、RTF、样本积压、实际资源与内存；trace-off 配对为主，trace-on 用于分析。INT32 精确一致；固定的 FP32 规则、logits/全部流式 state、token、partial/final 和样本边界分别核对；不得把更换模型/精度或弱化 CPU 分母当成加速。

先在 OUT/FFN3 获得局部 break-even，再以新 CPU profile 按完整成本和几何利用率选静态白名单。历史两节点仅占 CPU kernel 累计时间1.32%，218 个整数矩阵乘约22.45%（该 trace 的理想 kernel 上界约1.29×，不等于 ASR 墙钟上界）。优先评估同形状新 FFN 节点、规则大 M 的 Conv1 等；Conv1 的实际权重复用、结果流量和旧 Conv1 回退证据必须重新核验，不直接启用。每个新节点完整调用目标比同边界优化 CPU 至少1.25×，且原图系统不能回退；小 M/尾 tile 可留 CPU。全链2×、RTF≤1 保留长期目标，按实测覆盖率重新预算，不承诺仅 GEMM 达到。

| 指标（固定双投影/Decode） | T5 实测 | 第一阶段目标（U1/U2/U3） | 第二阶段目标（U4/U5/U6） |
|---|---:|---:|---:|
| M6 有效利用率 | 34.5% | ≥40%（条件：去除启动/间隙等） | ≥65%，进阶80%需证据 |
| M6 窗口 | 2.138 ms | ≤1.8432 ms | ≤1.1343 ms |
| 完整 Custom Op | 41.780 ms | ≤10 ms | 低于同边界优化 CPU；原图系统净加速 |
| TX | 1,278,336 B | 不增加（新协议头单列） | 约0.69 MB |
| 各路物理成功 IRQ | 48 | ≤8 | ≤4 |

目标为工程预算，非保证或已测数据；若 U1～U3 单独无法达到40%/10 ms，继续按计数器分析，不以失败指标掩盖收益，也不自动切换 INT4。第一阶段可分别验收子任务。最终必须有完整 route WNS/WHS≥0、TNS/THS=0、无未约束功能路径、真实 bitstream/driver/DT/profile 绑定；板测和恢复通过；多轮、多语料同条件配对显示端到端净收益超过测量噪声且无功能回退。原模型 CPU 的净收益是关键发布条件，单核峰值、OOC 综合、单录音或同边界替换结果不能代替。达不到时汇报主导瓶颈和后续 INT8 选择，不恢复 INT4 排程。

## 13. 每项报告与交接

按主计划 §15，在 reports/<主归属task_id>/<YYYYMMDD>-int8-u<编号>-<run_id>/ 保存 summary.md、manifest、原始 profile/计数/测试/综合/route/board、独立 checker、复跑命令与 source/plan/spec/input/deploy hash；HOST_FUNCTIONAL/RTL/SYNTH/ROUTE/BOARD/PERF/QUALITY 各自 PASS/FAIL/NOT_RUN/BLOCKED/N/A。保存互斥周期、重叠计数、有效 MAC、TX/RX 和实际 IRQ 的可核对账本。所有共享协议/规格先冻结后实现；验证者独立，不用被测 packer/旧 RTL 充当唯一 oracle。连续两轮无新增证据或合同歧义交技术裁决；单一集成 owner 管 UAPI/BD/DT/生成表及部署包。Issue #3/#11 继续跟踪恢复和完整调用；#17/#18 属历史提频问题，当前不领取、不关闭。

**第一批领取指令：** 读取本文件、AGENTS 和直接依赖。固定 53c 或明确审阅的后代，完成 U0a 并行 U1/U2，U0b 按板卡能力执行，随后冻结 U3 group 合同并集成。U4～U6 以单因素 A/B 继续；U7 只有测量支持才启动；U8 以同精度完整 ASR 净收益决定发布。不开发 INT4、不提升 M8 主频、不扩大阵列。旧 T3/T5、HAL 优化和回归证据复用，不重做。此版计划只修改文档，没有新增硬件/软件功能或测试通过。

## 证据索引

[E0]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/reports/P7-001/20261129-t5-streaming-profile/summary.md
[E1]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/reports/P7-001/20261129-t5-streaming-profile/raw/paired-profile-02.json
[E2]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/reports/P7-001/20261129-t5-board-integration/summary.md
[E3]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/reports/P4-003/20261129-throughput-t5-20261128T235649Z/summary.md
[E4]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/ps/driver/asr_m6_joint_probe.c
[E5]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/ps/ort_custom_op/fixed_projection_op.cc
[E6]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/ps/pl_hal/linux_projection_backend.cc
[E10]: https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/f31900ec87253cde0116c096d45abaf54305257a/reports/P7-002/20261126-conv1-batch/summary.md

历史版本（非任务领取入口）：[吞吐计划 v1.1](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/bc74c535f90da9f5e925373b85eb7cabe045e1e1/docs/ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md)；旧 INT4 设计与报告留在其固定提交，已撤销执行资格。
