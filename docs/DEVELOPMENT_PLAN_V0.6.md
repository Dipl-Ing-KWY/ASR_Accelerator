# ASR Accelerator v0.6 — PL 自主访存、硬件矩阵重排与宽数据通路

**日期：** 2026-12-02（Europe/Berlin）  
**状态：** ACTIVE / FAST_DEV；本文件为当前 P4/P7 加速优化唯一任务领取入口。新架构均为开发候选，初始 NOT_STARTED、deployable=false。  
**实现基线：** develop `23ec9b816d7f171580b47c4c2ec9ca10100382e9`。  
**项目阶段：** v0.6，不是文档修订号或 release tag。v0.5 未取得新整机性能验收，不能宣称已经达标。

导航：[主开发计划](AGENT_DEVELOPMENT_PLAN.md) · [项目约定](../AGENTS.md) · [v0.5 历史计划与 FAST_DEV 规则](DEVELOPMENT_PLAN_V0.5.md) · [公共接口](spec/00_INTERFACE_CONTRACT.md) · [ADR](decisions/ARCHITECTURE_DECISIONS.md) · [测试计划](verification/TEST_PLAN.md) · [性能基准](verification/PERFORMANCE_BENCHMARK.md) · [需求追踪](verification/REQUIREMENTS_TRACEABILITY.md)

## 1. 用户决策与目标

用户要求将推理热路径上的矩阵构包、Tile 重排和数据组织迁移至 PL；PS 主要提供 DDR 中的矩阵与计算描述符，并发起执行。同时评估并提升 AXIS DMA 有效带宽。两者合并为一次数据通路架构演进，不只是增加 AXIS TDATA 位数。

保持 Navigator XC7Z020 / 1 GB DDR3 / ARM32 Linux / 固定 Zipformer Small CTC INT8；M8 16×16、100 MHz、192 DSP 当前参考数量、不增加计算阵列；U8 A、动态 Za、S8 B/Zb=0、INT32 C，保持原量化与数值规则。固定节点、固定 shape 优先，不引入通用 NPU、在线图分区、INT4、M8 提频、换模型或 P8/P9 新功能。独立数据时钟实验不等于提高 M8 时钟。原音频 DMA 和应用合同不因新加速器改变。

新路径为独立 profile，CPU_ONLY、已匹配身份的 T5 路径和 v0.5 BTT19 开发候选保留。日常仅 develop，独立验证 detached worktree；禁止自动创建旧 codex/* 分支、强推、移动 release。任何新增接口在 V06-01 冻结后实现。开发板最近在 v0.5 报告中 BLOCKED，若仍不可用，先完成主机/RTL/实现，统一上板；不以缺板阻塞可开展的设计，不将离线数字标作实测。

## 2. v0.5 继承状态与排程迁移

| v0.5 已有证据 | 当前实际边界与 v0.6 处置 |
|---|---|
| V05-01：T5 合并后 48 work/12,288 INT32；U2/U6 默认路径、FCLK0 配置检查、全模型 profile 初版 | 继承 Golden、脚本、原图 profile；真实时钟、同边界 CPU/PL 与 HP0 实测由 V06-00 统一取证 |
| V05-02：BTT19 四组 RTL；100 MHz 整机 WNS +0.329 ns、WHS +0.043 ns，15,593 LUT、11,336 FF、20 RAMB36+4 RAMB18、192 DSP；离线 ARM32 Kbuild 对象 | 保留为对照及候选；目标 .ko、真实 IRQ、完整发布和停写仍未获新板证据，不要求先扩展旧组路径 |
| V05-03：BTT19 精确 TX 槽可减少每 Decode 各745,472 B 的尾填充与复读；动态构包新实验回退 | 继承 U2 与精确槽 opt-in，不再投入反复优化旧 PS pack/全包复制；新路径改为矩阵池 |
| V05-04：U4 双复用 688,256 B（含四个32 B组头）、单 B bank 46 RAMB36+2 RAMB18，完整双投影离线正确 | 继承 N→M→K 复用思路、bank 与 Golden；不要求先完成旧 packet U4 的 M5/HAL 集成，新 loader 可直接重用其计算接缝 |
| V05-05：U3 连续 K 无周期收益；U4 单 B + Continuous K 从209,032降至173,704拍；U6 packer II=1 | M8/U5/U6 复用，按新 memory path 的同边界计数决定开关。U4 计时不含 M6/DMA/U6，不与 U3 M6 窗口横向比较 |
| V05-06a/b、07、08 | 独立带宽并入 V06-00/06；原图节点筛选继承至 V06-07；统一板验与 backlog 并入 V06-08 |

证据：[V05-01](../reports/P7-001/20261202-v05-01-baseline/summary.md) · [BTT19](../reports/P7-002/20261202-v05-02-offline/summary.md) · [精确槽](../reports/P7-001/20261202-v05-03-kbuild/summary.md) · [构包筛选](../reports/P7-001/20261202-v05-03-pack/summary.md) · [U4](../reports/P4-003/20261202-v05-04-u4/summary.md) · [U5/U6](../reports/P4-003/20261202-v05-05-pipeline/summary.md) · [历史实读100 MHz配对](../reports/P7-003/20261201-u8-int8-100mhz/summary.md)。

历史板测固定19.114667 s录音、30 Decode、ORT 双线程，CPU 28.193 s，T5 28.945 s，最佳 U1+U2 28.594 s，加速比0.986×。不是新 develop/新架构实测。现有实际源码 `ps/driver/asr_m6_joint_probe.c` 在 BTT19 ioctl 中仍 vmemdup_user 整投影，随后逐组 memcpy 到 coherent staging，初始化尾区并全量复读校验；`ps/pl_hal/linux_projection_backend.cc` 重排返回 Tile；`ps/ort_custom_op/fixed_projection_op.cc` 仍执行动态 pack。当前瓶颈不是单独某个 MAC 模块。历史 T5 M6 聚合 TX+RX/窗口约0.314～0.330 GB/s，含计算与等待，不能称为 HP0 独立峰值。

未完成的 #20/#22/#23、#3/#11、音频/CMA/overlay 风险保留原判据。后续只补作为对照/必要安全证据的旧工作，不并行继续无关旧方案；历史结果和 deferred_tests 均保留。

## 3. 目标架构与控制权

```mermaid
flowchart TD
    ORT["M4 ORT: A row-major, B model weights, Za"]
    POOL["M5: DDR matrix pool + validated job descriptor"]
    S["M6: matrix job scheduler / address generator"]
    DM["Dedicated PL DataMover MM2S/S2MM command + status"]
    BANK["M7: HW layout conversion / A cache / B ping-pong"]
    MAC["M8: existing 16x16 INT8"]
    OUT["M7: result layout / row-major C writeback"]
    ORT --> POOL
    POOL -->|"GP0: AXI-Lite START"| S
    POOL <-->|"HP0; optional HP2"| DM
    S -->|"commands"| DM
    DM -->|"statuses"| S
    DM --> BANK --> MAC --> OUT --> DM
    S -->|"one job completion IRQ"| POOL
```

**控制权改变必须显式版本化。** 旧 ADR-007/M5 独占 DMAEngine 编程仍适用于 Simple DMA / BTT19 / audio。新独立 matrix profile 中，M5 独占内存注册、映射、访问授权、job descriptor、启动/取消、IRQ 与回收；M6 是该加速器专属 DataMover 的唯一 CMD 生产者及 STS 消费者（含 M7 地址/缓冲调度）。PS 不直接控制该 mover 的内部传输，不将其绑定旧 xilinx_dma provider，不把用户虚拟地址暴露给 PL；禁止两个 owner 共同控制同一 IP/寄存器/内存 lease。音频 DMAEngine 的 owner 不变。V06-01 必须先同步公共合同、M5/M6/M7 规格、ADR、UAPI/profile/BD/DT 身份和需求追踪，不能把本文的候选字段当作已冻结二进制 ABI。

### 3.1 矩阵布局与地址生成

- A：M×K U8 row-major，stride 以 bytes 计；PS 只把原始动态 A 放入可 DMA 的受控池（初版允许一次顺序复制，不需要 Tile pack）。FP32→U8 仍由既有 ORT 合同执行；不偷换量化。PL 以行/块的长 Burst 读取，存入 M 行 bank，按 k 生成16 B A 向量。
- B：K×N S8 row-major 是功能参考；禁止运行时 PS 按 work 重排。首选在模型准备阶段离线或模型加载时一次性生成 panel-major 权重：Bpanel[j][k][c]=B[k][16j+c]，c=0..15，按 k 连续，hash 绑定模型、shape、layout 版本；长期只读 DMA backing，按固定节点查表。保留 raw B 地址/stride 方案的小型对照，PL 可用二维步进、行块读取和 bank transpose 实现；若 strided 16 B burst 或额外缓存代价太高，保留一次性预布局 B 为默认。两者都不允许逐推理 CPU pack。不要为支持任意 stride/shape 增加通用指令系统。
- C：INT32 little-endian，标准 M×N row-major；最终 PL 写回受控私有 C buffer，完成全部写响应后 PS 才同步/读取/发布。允许阶段性 tile-major C 作为诊断，不能视为已完成输出重排迁移。优先比较小 row-panel assembly（一个 M panel 12,288 B、完整 projection 24,576 B）与 64 B 行段 scatter；后者每投影可能有384次短写命令，不能假定更快。最终选择资源和吞吐合适的硬件方案。ORT GetOutput 只有经过 DMA 映射/所有权证明才可直接写，否则一次连续输出复制，不保留热路径逐 Tile CPU 重排。
- 第一个 shape OUT M32,N192,K2432；第二个 FFN3 M32,N192,K640。N→M→K：两个 A panel 驻留，同 B panel 完成两个 M tile 后才释放 B；不跨 job 未授权复用。每投影24 tile，双投影48 tile、12,288 INT32、73,728 有效 K 向量；尾块/stride/mask 以合同限定合法集合。先固定两 shape，尾块可在后续节点需要时扩展，不假装支持任意 GEMM。

### 3.2 Descriptor 与内存合同（冻结前草案）

| 字段/语义 | 首版要求 |
|---|---|
| ABI / profile / node | 固定 magic/version/build/config、OUT/FFN3 selector；拒绝旧 packet ABI 混用 |
| A/B/C handle | 用户提交受控 handle/offset/size 或受控复制输入；driver 解析为 32-bit device DMA address，不能传用户指针/未经 mapping 的物理地址 |
| M,N,K、stride A/B/C、layout | 仅支持已冻结的两个 shape、布局、对齐与容量；可用 ROM 固定 shape，显式声明字段是否可编程 |
| Za, job/generation | U8 Za；B zero point 固定0；非零64-bit generation 与每次 job 唯一终态，START 时原子锁存 |
| START/ABORT/status/IRQ | READY→BUSY→DONE/ERROR/ABORTED；完成一次中断/投影，状态可读回；正确清除/ACK，禁止 busy 时改 descriptor |
| 诊断计数 | 真实 MM2S/S2MM payload、读写命令数、status、AXIS fire/stall、M8 vector fire、周期、错误、在途数 |

M5 用 Linux DMA API 按实际 PL master device/dma_mask 获取地址，所有乘加/extent 以宽类型检查溢出，A/B/C 不非法重叠，地址、stride、对齐、BTT 和末端范围合法。默认固定、持久、驱动控制的 DMA buffer；比较 coherent 与 cacheable streaming mapping 的性能；HP 非硬件一致性路径的同步/barrier 遵循实际 mapping。输入 lease 发布后 immutable；若 mmap 可写，必须证明 seal/所有权限制，不能仅相信用户承诺。B 在加载阶段检查身份并只读驻留；C 私有且写完才交给 CPU。先做一次原始 A 连续复制的安全基线（可复用已有 pool），不把零拷贝当先决条件；若引入 mmap/直接 ORT buffer，独立证明映射、生命周期、cache sync、取消与保护，禁止映射属性冲突。不能用全量校验删减换取越界或未停写风险。

完成：全部已发读写命令的匹配 OK 状态、实际输入/输出计数、所有 M8 结果与写回结束，之后才 job DONE；M5 核对身份/长度和必要边界、同步 C、一次发布。出错停止新命令，锁存首错，抑制成功发布；按选定 IP 的真实 halt/drain/reset 机制见证所有 outstanding、返回状态/流和 AXI 写入静止，IRQ 处理完成后才回收；无法证明则 OFFLINE/quarantine 持有映射和引用。不能把 DataMover local reset 或单个 STS 当作整个 AXI 路径停止。未验证恢复只做受控正向板测，故障在仿真/mock 中筛选。

## 4. 定量带宽与微架构预算

固定双投影总 MAC=18,874,368（1 MAC=1 operation），峰值25.6 GMAC/s，理想计算73,728拍=0.73728 ms。裸 A=98,304 B，B=589,824 B，C=49,152 B；目标每 Decode 从 DDR 读688,128 B，写49,152 B，真实命令 padding/overfetch/重读单列。新无 packet 头路径不强制产生 U4 的128 B组头；控制/descriptor 字节单列。

| 路径 | 输入 payload | 输入理想下界（单64-bit/100 MHz） |
|---|---:|---:|
| T5 / BTT19 | 1,278,336 B | 1.59792 ms |
| U4 packet | 688,256 B | 0.86032 ms |
| v0.6 矩阵读取一次 | 688,128 B | 0.86016 ms |

单 HP0 最大64-bit，不是128-bit HP。AXIS128/256 width converter 在单64-bit同频 HP 后只能聚合数据，不能凭空翻倍 DDR 带宽；M8 本地每有效拍32 B=3.2 GB/s，由多 bank/复用满足。固定工作量的理想输入需求：65%利用率约0.607 GB/s，80%约0.747 GB/s，满峰值约0.933 GB/s。均只计输入、理想计算/装载重叠，实际结果写回、控制、调度及 DDR 仲裁降低上限。单 B bank 若串行装载全部 payload 与计算，理想总窗口≥1.59744 ms，利用率≤46.15%，因此仅缩小流量仍不足。

| 候选 | HP 理论输入上限 | 目标/限制 |
|---|---:|---|
| W0 单 HP0 64b @100 MHz | 0.8 GB/s | 最小自主访存参考 |
| W1 同 HP0，PL AXIS/内部 loader 128b（必要时256b） | 仍0.8 GB/s | 降低 bank 写入、拆包、内部周期，宽度转换/credit 开销单列 |
| W2 单 HP0 64b @150 MHz 数据域（可行再200） | 1.2 / 1.6 GB/s | M8 保持100 MHz；CDC/route/实读时钟 |
| W3 HP0 + HP2 各64b @100 MHz | 1.6 GB/s 合计 | 两独立 read streams/缓冲组成等效128b数据面；共享 DDR 不保证线性收益 |
| W4 双 HP @更高数据时钟 | 待 W2/W3 实测后决定 | 非第一版任务，不预设可路由/可达频率 |

HP0/1 与 HP2/3 分属 DDRI 端口组，HP1 已有音频用途，优先保留。HP0 负责 A/C、HP2 负责 B 是易实现的起点，但 B 占85.7%输入；即使 HP2 理想0.8 GB/s，单 B 流读589,824 B也需0.73728 ms。实际效率低于100%时 B 仍可能主导，不能把两个端口带宽直接代入 Roofline。用 B panel 交错分配给两端口或分区预取做条件对照，不让两个 master 写同一区域、不强制两个流锁步。结果写回竞争、音频 HP1 与 CPU 争用另计。新带宽必须来自可用物理 HP、数据时钟及真实 Burst 效率，而不是仅改变 TDATA 参数。

目标：单 job 内计算与访存重叠；第一版整投影一次 PS START/一次成功 job IRQ，双投影2次（对照 T5 48、BTT19 目标4次；内部 DataMover CMD/STS 非 PS IRQ）。热路径不再出现按 work/group pack、整 B 反复复制、整包 vmemdup_user→staging→verify；A 至多一次原始连续输入复制，C 至多一次连续输出复制（必要 metadata/边界检查保留）。B 静态加载/转换冷启动单列，不算稳态 pack。局部同边界 CPU 净收益先过线，完整调用目标≥1.25×优化 CPU；双投影 full-op ≤6 ms 是探索预算，不是保证（历史 CPU OUT/FFN3 p50 5.808/1.542 ms 不可相加当正式配对分母）。M6/新 job 窗口利用率≥65%、进阶80%为工程目标；W3 或 W2 有益才启用。全 ASR ≥1.05×筛选目标，1.2×进阶，2×及 RTF≤1 长期目标保持，不因换架构自动宣称达成。

## 5. 任务包与顺序

| ID | 优先级 | 依赖 | 负责范围 | 最小开发出口 |
|---|---|---|---|---|
| V06-00 | P0 | 无 | P3-001/P7-001, 集成 | 锚点/旧基准、原始矩阵/Golden、HP0 和 copy 筛选（缺板分项 BLOCKED） |
| V06-01 | P0 | 00 的离线基线 | M3/M5/M6/M7 集成 owner | 新 matrix profile、UAPI/寄存器/owner/布局合同冻结 |
| V06-02 | P0 | 01 | M6/P4-005，PL memory transport | 单 HP0 DataMover CMD/STS、真实 DDR 地址生成及一组读写仿真 |
| V06-03 | P0 | 01；02 接口冻结 | M7/M8/P4-003 | 硬件 raw A loader、B 预取/复用、完整双投影 Golden 与周期筛选 |
| V06-04 | P0 | 01；02/03 可集成 | M3/M4/M5/P5/P7-002 | 原始矩阵池、持久 B、每投影一次提交，无运行时 work packet |
| V06-05 | P1 | 02/03，04 输出合同 | M6/M7/P4-003 | PL row-major C、写回及整 job 原子发布 |
| V06-06 | P1 | 02/03；00 带宽判断 | P3/P4/P7 集成 | W0→W1/W2/W3 单因素筛选，采用可路由的最佳数据通路 |
| V06-07 | P1 | 04/05 局部净收益 | M3/M4/M5/P7 | 有收益的静态白名单扩展，不强制完成全部节点 |
| V06-08 | P0 开发出口 | 最佳候选 | 集成/独立验证/P7-003 | 完整 ASR smoke、配对性能、资源、剩余集中验证 backlog |

全部 V06 初始 NOT_STARTED。00 的板级子项缺失不阻塞01～05离线。06 先设计和仿真，不用无板推算宣布物理带宽提升。只针对能改善关键路径的候选实现/route；无收益记 DEV_DEFERRED，不要求所有 W 配置都完成。保留 v0.5 FAST_DEV 与安全门。

### V06-00：基线与最小带宽测量

复用 V05-01 的真实 A/Za、B、INT64 Golden、固定双投影和原图 profile；补原始矩阵 row-major 与一次性 B layout 的独立 hash、地址/字节账本。从 develop 审计当前启用矩阵、板包、实际时钟、目标内核与 Module.symvers；统一上板时先复现 CPU_ONLY、T5、可用 BTT19，BTT19 不安全或缺身份则仅保留离线对照。原图 CPU 是最终分母，CPU_CUSTOM 用于必要归因。

最小 microbench：1) HP0 对代表性长包/实际 panel，MM2S sink、S2MM source、必要双向 loopback；2) 同工作集 CPU cacheable→coherent 复制/读写和 guard/verify 成本，单位一致；3) 两级 AXIS 的 valid&&ready、ready&&!valid、valid&&!ready 和 M8 fire。实际 FCLK0 读回，确认 #20；只在需要判断并发时加一次 HP1 音频/CPU 负载，不做压力矩阵。冻结 baseline_manifest 和现有 scripts/benchmark 复跑入口；无板保留 BOARD/PERF BLOCKED。

### V06-01：合同冻结与架构选型

由单集成 owner 产出独立实现规格 `docs/spec/implementation/M5_M6_M7_MATRIX_JOB_V1.md`、M3 profile/manifest、ABI/build/config、寄存器/命令/状态及地址范围。先核对 Vivado 2025.2 中实际 DataMover IP 参数与官方 PG022，选 Full mode（不是仅短 burst 的 Basic）；确定32-bit地址、BTT、burst、对齐、DRE、TLAST/TKEEP、status/tag、CDC 和取消/停写。读写 CMD/STS 接口分离，默认固定长度、INCR、无 DRE、合法 4KB 边界处理；IP 配置必须实际生成核验，不手填未知寄存器。可先使用简化 AXI memory model，最终以真实 IP 仿真/配置为准。

M5 与 M6 共同冻结新 owner 规则、映射、lease、私有结果及提交/回收；同步 M5/M6/M7 规格、公共接口、ADR 和需求追踪。输出字段/地址/错误判据以规格为准，不占用旧 ioctl/ABI 值。独立验证者用固定两个 shape 建立合法/越界 descriptor 和地址序列参考，最多必要定向例；不要求立即实现所有 shape/stride。若 DataMover 资源/生命周期不可控，先保持 M5 单次 bulk 搬运+PL layout converter 作为过渡；不能让 M6 与 PS 同时编程旧 DMA。

### V06-02：PL 自主访存最小核

新建候选 profile 的专属 Memory Access Controller，在现有 `pl/rtl/control/` / `pl/rtl/dataflow/` 和 `scripts/build/` 下按归属实现；M6 生成读写 CMD，跟踪接受、数据和 status，先单读/单写，再有限 outstanding 与预取。32-bit address 的 Full mode 常见72-bit CMD、4-bit TAG、正常8-bit STS；以生成 IP 的实际参数为准。TAG 不等于64-bit generation；每方向未退休标签唯一（4-bit最多16槽，首版可少），必须匹配完成，不能提前复用。跨 4KB 与 BTT 边界按选定 IP 规则验证，保证对齐、正确 EOF/TLAST、固定 BTT 和真实字节计数；不能信任无效 status。结果写通路先受控已知块，完成后再发布。M6 START 一次、job 完成一次 IRQ，不把内部 CMD 逐条通知 PS。

核心测试：代表性 DDR 读取/写回与独立字节参考；一个非法 descriptor 或错误 status/停止定向例；用仿真记录 burst/command/数据周期和 idle。先验证实际 IP 的行为模型与协议，单 HP0 W0，不必为每个 leaf 生成 bitstream。候选整机前验证 DMA 停写可证明，不能靠 reset 直接回收。

### V06-03：硬件矩阵装载与复用

复用 U4 A row bank 和 M8 连续 K、U6 prefetch 接口，去掉热路径 packet parser，M6 根据固定 shape 向 M7 下发 panel/tile；A 按长连续行读入，B 采用预布局连续 panel，M7 产生每拍16 B A+16 B B，必要时硬件 mask/Za padding。先单 B bank 功能；然后评估双 B bank 与 K-slice ping-pong（后者若 K 外循环须保留两 tile partial sums，明确读写和退休）。OUT 原始单 B 工作集116,736 B，双 B155,648 B；旧 U4 存储叶46 RAMB36+2 RAMB18 是参考，不是新整机资源，逐 bank 算 BRAM 映射和控制成本。保留 M8 不变，U5/U6 按实测有效开关。每个 B panel 完整复用两 M tile，再释放或切换 bank。A 只在同 projection/generation 驻留，下一 job 不复用动态 A。

核心测试：原始 A、固定 B 真实双投影全12,288 INT32，对照独立 INT64；一次 bank 换页/停顿；同一边界对比单 B/重叠/Continuous K 的有效向量、读字节、stall/cycles 和必要 OOC BRAM。原始 row-major B 小实验记录真实 AXI burst 与 overfetch，只有实际收益才启用。U4 旧离线 seam 173,704拍只能作为参考，不当新 M6 wall。

### V06-04：PS 轻量 runtime 与持久矩阵池

M5 driver/HAL 和 M3/M4 owner 在现有 `ps/driver/`、`ps/pl_hal/`、`ps/ort_custom_op/`、`scripts/model_preparation/` 维护新 profile；不破坏旧 packet backend。M3 为两个节点建立静态 B layout+hash；模型初始化加载到只读持久 DMA pool，推理期只提交 A/Za、固定 B handle、C handle 与 generation。用受控连续复制 A 先闭环；后续比较双 job buffer 或持久映射，但首版单 in-flight 就可消除原每组 CPU staging，只有实测准备仍阻塞才加 PS ping-pong。ORT 原图和改图边界一致；B 静态身份验证不每次全量扫描，静态 pool 生命周期受控。driver 编程单个描述符、发 START、等待 job IRQ、验证完成、同步 C。常规路径只检查需要的身份/长度/边界；旧诊断全量重读不无条件迁移，替代保护由 V06-01 审核；不移除必要校验。

核心测试：ARM32 ABI/build、代表性 A/Za 更新及 B 重用（连续两次不同 A）、独立结果；一项非法范围/lease 定向保护。记录 cold B 初始化与稳态 CPU copy bytes/time、descriptor/IRQ、完整 Custom Op；新旧同边界 A/B，不将 Windows 时间作为 A9 收益。目标 .ko 必须与运行内核匹配；缺 Module.symvers 或板卡只记相应阻塞。

### V06-05：PL 输出标准布局与完整 job 发布

复用 result_store 和 axis_tx_packer 的 credit 思路，在 M7 完成 tile→row-major（优先比较 row-panel/full C 私有缓冲和行段写回），M6 发 S2MM 命令并匹配所有状态。不得把 M8 最后一个结果或 TLAST 当作写回完成。输出地址/长度从受控 descriptor 推导，每 projection 完整 C 24,576 B，两个投影49,152 B；所有 tile 位置唯一、无错序、无越界、错误不发布半矩阵；同步后 ORT 只做必要连续复制。核心测试为真实双投影全 C 逐字对照、末写未完成不得 DONE 的定向例、比较写命令数/周期/BRAM。新旧计算与输出边界一致，必要时保留 tile-major 诊断对照。

### V06-06：拓宽数据通路、HP2 与数据时钟

先 W0：64-bit HP0、100 MHz 自主搬运，得到基线后同时把内部 loader/AXIS128 作为 W1 候选，按 IP 支持选择合法宽度转换，实际生成核验，统计输入 beat/内部写 bank 周期；256-bit 仅在本地重排/端口实际需要时试，不把宽 bus 自身当物理增益。W2 评估独立150 MHz 数据域，用 async FIFO/CDC、时钟/复位握手、credit 及真实 readback；200 MHz 只在150 MHz有效且有余量时。W3 优先 HP0+HP2 物理独立读路径（保留 HP1 audio），A/B 独立 loader 或 B panel 分摊、C 单 owner，公平性/DDR 仲裁/实际分流账本；不强制两路同步。按 00 实测与 ready/valid 瓶颈选择 W2 或 W3 优先，避免同时改位宽、时钟、调度导致无法归因。

最小验收：每个有希望的候选一组核心真实 A/B/C 对照与握手/CDC 定向检查；可先离线筛选，最终采用的配置完成整机 route、实际时钟和单/双通路代表性传输配对（缺板保留待测）；记录每 HP payload、实际 Burst、outstanding、idle/backpressure、总有效 GB/s、DDR 并发与计算周期，不把聚合窗口或宽度理论数写作实测。目标有效输入≥0.61 GB/s 作为65%利用率必要条件；争取≥0.94 GB/s 的双通路/高速单通路输入预算，实际选择以 full-op 和 ASR 净收益为准。若单 HP 足够或多 port 资源/性能回退，保留 W0/W1 并记 DEV_DEFERRED；不能关闭 #20/#23 或宣告带宽门通过而没有相应证据。

### V06-07：按全模型 profile 扩展有效白名单

继承 V05-01 的原图图墙钟 profile：双投影1.106%，全部218整数 MatMul 18.758%，卷积15.563%，整数 MatMul+卷积34.321%（历史9 graph run、5.6115 s录音，不是全 ASR wall 占比）。即使双投影很快也难保证1.05×系统目标。先筛已同形 FFN3/out_proj_1，其次 M16/K960/N256 同类 FFN，再视实际映射考虑 Conv1（历史#11），不得直接切换整图。固定节点扩展复用新矩阵 descriptor、B 布局与 Golden；小/低复用/大量输出节点留 CPU，非 GEMM 先归因。每次加入一个节点或同构集合，代表性 INT64/转录 smoke 与完整调用 A/B，局部目标≥1.25×且原图系统不回退；覆盖率按实际临界路径/时间预算说明，不以 kernel 相加冒充系统加速。分析可提前，启用需基础路径局部净收益。

### V06-08：快速开发出口与集中板测交接

选定功能正确、实际收益最好的 profile，整机 XC7Z020 实现后100 MHz M8 WNS/WHS≥0、TNS/THS=0、无未约束功能路径、资源合法、DSP≤192，独立数据时钟按其约束；核对 BD/DT/bitstream/driver/ORT/model/profile/实际时钟、DMA 正常停机和私有结果发布。缺板/工具只阻塞对应子项。固定19.114667 s录音、同模型/线程/温度/配置，预热后 CPU_ONLY 与 HYBRID 两轮反序配对，trace-off 主结果，必要 trace-on 分析；用同边界完整 Custom Op、PS 复制/pack、M6/DDR、实际 IRQ 和输出/文本核对解释收益。只测最佳候选及必要旧基线，非全部配置矩阵。正式多语料、异常压力、长时 MIC 和 G0～G5 等在用户单独安排的 QUALIFICATION 执行。没有实际收益，记录技术目标未达和主因，不自动改精度、不置 deployable=true、不移动 release。

## 6. FAST_DEV 验证与 Agent 协作

沿用 [v0.5 §3.1](DEVELOPMENT_PLAN_V0.5.md#31-当前验证模式fast_dev所有-v05-任务适用)，当前各任务只做 CORE_FUNCTIONAL + 直接相关 CRITICAL_GUARD + PERF_SCREEN，通常1～3个复用用例；确定性 RTL 计数一次即可，板性能默认两轮反序配对。接口/数值/内存和停写硬约束不降低；全量随机、所有边界、故障组合、长稳、全语料、正式回归推迟。复用独立 Golden，不从被测 packer 反推。只在新增关键缺陷、时序/接口冲突或性能不确定时增加定向测试。未执行不写 PASS；DEV_DONE 与完整 Test ID/Gate PASS 分离。沿用已有任务报告中的 deferred_tests，并在最终 `qualification_backlog.md` 汇总（旧 #1～#4/#10/#11/#20/#22/#23 及新 DataMover/CDC/地址/映射/复位/并发问题），等待用户启动，不提前安排大规模测试。

唯一集成 owner 管 UAPI/BD/DT/profile、共享 M6/M7 接口和部署；通常最多两个子 Agent，开发/独立验证分开。首批 V06-00（复用基线/带宽脚本）和 V06-01（合同）；01 冻结后 02 transport 与 03 layout leaf 可独立工作区并行，04 PS/HAL 与05 输出按共享接口序列化，06 仅针对实测或可复核瓶颈，07 分析可提前，08 收尾。缺板时独立仿真/ARM32 compile/OOC 与可用整机实现继续，板测串行独占。连续两轮无增量证据或方向不明即技术裁决，不反复刷测试。

每项最小交付：`reports/<既有P工作包>/<YYYYMMDD>-v06-<id>-<run_id>/summary.md` 和 manifest.json、复跑命令、原始结果/计数、独立 oracle 版本、source/plan/spec/model/fixture/部署 hash、候选取舍、已知问题、deferred_tests。只记录实测范围的 HOST/RTL/SYNTH/ROUTE/BOARD/PERF/QUALITY 状态及当前任务 DEV_DONE/DEV_DEFERRED/BLOCKED；维护 ledger 与需求追踪，不重复撰写大报告。未获板测不得关闭旧或新 Issue、签 release。

```bash
git fetch origin main develop
source_commit=$(git rev-parse origin/develop)
git merge-base --is-ancestor 23ec9b816d7f171580b47c4c2ec9ca10100382e9 "$source_commit" || exit 1
git show "$source_commit:docs/DEVELOPMENT_PLAN_V0.6.md"
git rev-parse "$source_commit:docs/DEVELOPMENT_PLAN_V0.6.md"
git status --short
# 独立验证可用干净 detached worktree；日常集成只提交 develop
```

## 7. 官方资料与决策边界

- AMD [PG022 DataMover Command Interface](https://docs.amd.com/r/en-US/axi_datamover/Command-Interface) / [Status Interface](https://docs.amd.com/r/en-US/axi_datamover/Status-Interface) / [User Parameters](https://docs.amd.com/r/en-US/pg022_axi_datamover/User-Parameters)：命令/状态、BTT、tag、位宽与 IP 配置；在实际 Vivado 版本核验具体停机/复位/完成规则。
- AMD [UG585 DDR Controller System Interface](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/DDR-Controller-System-Interface-DDRI) / [Introduction](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Introduction)：共享 DDR、64-bit DDRI、仲裁与多个 master，不能用 AXIS 扩宽代替 HP 实测。
- Linux [DMA API](https://docs.kernel.org/core-api/dma-api.html) 与 [DMA API HOWTO](https://docs.kernel.org/core-api/dma-api-howto.html)：device mapping、DMA address、coherent/streaming buffer 与同步；最终以固定内核/设备配置为准。

**本提交只规划 v0.6、记录候选架构决策、更新任务入口，不包含新增 RTL/驱动/板测，不修改既有正式发布门。**

### V06 当前开发状态

|任务|状态|证据或前置条件|
|---|---|---|
|V06-00|DEV_DONE（离线）；BOARD/PERF BLOCKED|[真实双投影基线](../reports/P7-001/20261202-v06-00-baseline/summary.md)|
|V06-01|DEV_DONE（v1 开发接口冻结）|Windows 双方向实际 IP + HOST 租约，首版不可恢复隔离；部署仍关闭|
|V06-02|DEV_DONE（W0 离线开发范围）|[W0 页内双拍与隔离 RTL](../reports/P4-003/20261202-v06-02-w0/summary.md)，[分页连续调度 RTL 已验证](../reports/P4-003/20261202-v06-02-extent/summary.md)，真实 IP 288 B 联跑已核验，M7 接缝已冻结，整机 IRQ/停写待验|
|V06-03|开发中|[单 B bank 真实双投影、16×16 M8 位精确](../reports/P4-003/20261202-v06-03-raw/summary.md)；Windows OOC 已归档；重叠筛选待验|
|V06-04|开发中（HOST 定向通过）|[raw A / 常驻 B、ARM32 编译与部署门](../reports/P7-001/20261202-v06-04-raw-ps/summary.md)|
|V06-05|离线 RTL 定向通过，部署待验|[私有行主序 C 与双向退休](../reports/P4-003/20261202-v06-05-private-c/summary.md)|
|V06-06|W0 RTL 基线已采集，板测待验|[事件窗口、配对与上板流程](../reports/P4-003/20261202-v06-06-w0-events/summary.md)|
|V06-07|DEV_DEFERRED|实验范围仅 OUT/FFN3；等待同边界板测局部收益与原图无回退证据|
|V06-08|离线交接已准备；e39db1d 整机 ROUTE 达到 100 MHz setup/hold；音频 CDC 与外部延迟仍开放，50 MHz W0 板上身份与重启复原已验；固定 FFN3 DMA、IRQ 和 PERF 待验|[PS/RTL 退休边界、恢复清单与验证范围](../reports/P7-003/20261202-v06-08-readiness/summary.md)，[实验 AXI-Lite/IRQ 定向验证](../reports/P4-003/20261202-v06-mmio/summary.md)，[W0 独立 BD/route 输入](../reports/P7-003/20261202-v06-w0-route-inputs/summary.md)，[Linux probe 与租约 HOST 验证](../reports/P7-003/20261202-v06-w0-driver-review/summary.md)|
