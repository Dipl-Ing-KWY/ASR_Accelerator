# U3 完整 M panel 的 BTT19 固定组契约

P7-002，候选规格 v1.0，`deployable=false`。本次裁定冻结实现和独立验证共用的输入。实施锚点为 T5 `53c3208`，评审工作树为 `3c3a5b4`。适用范围是 Navigator XC7Z020 的两个固定 INT8 投影、16×16 阵列、K64、100 MHz、HP0 Simple AXI DMA。M5 独占 DMA，M6 只推进本地计算。任务依据见 [main 55d0b34 执行计划 §7](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/55d0b34d2f488c1f41025359708531b45d8c530e/docs/ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md#7-u3由-work-往返变为固定组执行)。

**决定**　每个 M panel 用一个连续 TX packet 和一个连续 RX packet，在一次 START 下顺序执行 1 个 FILL 和 11 个 HIT。每个固定投影是一个独立 PlJob，两组全部退休后才发布一个 32×192 INT32 结果。一次包含 OUT 和 FFN3 的 Decode 合计四组、48 个内部 work。两个 Custom Op 各自保持调用顺序与成功边界。

## 1. 候选与证据边界

| 候选 | 数据和控制代价 | 裁定依据 |
|---|---|---|
| T5 逐 work | 每 Decode 的输入 1,278,336 B、输出 49,152 B。48 次 START，三路成功 IRQ 各 48 次 | 同精度功能与逐 work 参考。相同实测时钟下作为性能对照 |
| BTT17 双 work | 单组实测 OUT M0 的 N0、N16，TX 116,752 B、RX 2,048 B。17 位上限 131,071 B，连较小的 FFN3 完整 panel 也超出 2,145 B | 保留为一个 FILL→HIT 的板级诊断和复原参照 |
| **BTT19 完整 panel** | 最大 TX 505,952 B，距 19 位 BTT 上限尚有 18,335 B。数据字节与 T5 相同，目标 4 次 START、每路各 4 次成功 IRQ | 选择。组输入可由既有紧凑 job 快照按连续区间提取，组内复用 T5 计算叶、包解析、局部退休及输出重排 |
| 有限 SG | 可引用多个受控片段，须另行确认 BD SOF/EOF、实际长度、provider 预取/排队、IRQ 合并和整链停写 | 当前四个组均适合单个 Simple 传输。当实测分配、复制或并行性成为限制时，由主 Agent 重新比较 |

BTT17 板测 `u3_live_02` 在 FCLK0 实读 99,999,999 Hz 下完成一次 START，MM2S、S2MM、M6 各一次物理 IRQ。实收 2,048 B，INT32 和 guard 逐字节相同。M6 计 20,732 拍，START 至软件完成读回 396,792 ns。结束时双通道 HALTED、回调及 IRQ 排空、有效复位读回通过，随后恢复 T5 50 MHz 闲置。BTT17 首/中/末故障、在途取消、迟到事件、同 fd 失败重试的实板状态均为 **NOT_RUN**。BTT19 整机实现、实板正负例、整投影发布及性能也均为 **NOT_RUN**。[BTT17 冻结合同 c3934cb](board-diagnostic-contract.md) · [板前准备 9fb84d0](board-preparation-report.md) · [独立板测结果](../20261201-u3-independent/board-quiet-result.json) · [原始板测归档（含 dmesg.log）](../20261201-u3-independent/u3-clocked-live-02.tgz)

## 2. 身份、寄存器与描述符

以下身份为 BTT19 首个实验配置的分配值。M3 从同一个固定 profile/组表生成 M6 ROM 与常量、M5/HAL 常量、验证用公开映射、BD/DT 配置及 manifest 引用。manifest 绑定源 schedule、工作表、pack 布局、模型/权重、生成物与核验包的 SHA-256。验证方另从 U0a 输入和数学定义取得期望值。

| 项 | BTT19 值或行为 |
|---|---|
| Profile、DT consumer | `navigator-u3-btt19-fixed-panel-v1`，`asr,navigator-u3-btt19-test-v1` |
| M6 RO 身份 @ 0x00/04/08/0c | IP `0x4D365359`，ABI `0x80000004`，BUILD `0xF6060002`，CONFIG `0xF6060401`。T5 的 ABI `0x80000002`、BTT17 的 `0x80000003` 各自使用其原 profile |
| 命令和状态 @ 0x10/14/18/1c | COMMAND、STATUS、IRQ_STATUS、IRQ_ENABLE 沿用 M6。START=1，ABORT=2。STATUS 的 BUSY/DONE/ERROR/ABORTED 位值为 1/2/4/8，IRQ 的 DONE/ERROR/ABORTED 为 1/2/4。IRQ_STATUS 仅在终态用相应位 W1C，写回后读确认 |
| 选择与期望 @ 0x20/24/28/2c/30/34 | BLOCK_ID、SHAPE_ID、WORK_ID（固定组 selector）、HOST_TAG（外层组 tag）、EXPECT_IN_BYTES、EXPECT_OUT_BYTES（均为整组有效字节）。M5 写入后读回，M6 在 START 快照并校验 ROM，校验通过才发出叶请求 |
| 观察 @ 0x38/3c/40/44/48/4c | ACTIVE_TAG 始终回读外层组 tag。IN_BYTES_ACCEPTED、OUT_BYTES_ACCEPTED 为外部真实握手的有效字节，ERROR_CODE 锁存首错，ELAPSED_CYCLES 读 LO 锁存 HI。成功的字节数须与表相等 |
| JOB_GEN_LO/HI @ 0x50/54 | 每组在前一组已退役、IRQ 已清的空闲窗口全字写 LO，再写 HI 提交非零 64 位值，读回两半后才 START。写 LO 撤销旧绑定，单写 HI、部分写、零代、忙时改代或已有未确认事件时启动均不可推进任务 |
| 地址与 IRQ | DMA `0x40400000`、M6 `0x43c00000`、GPIO `0x43c10000`，各窗 64 KiB。MM2S/S2MM/M6 使用 SPI 29/30/31，运行时由 DT/provider 映射 Linux IRQ。GPIO DATA @0x00 控制 local reset，GPIO2 DATA @0x08 的位 0 报告 `rst_compute OR local_reset`，空闲身份及 bitstream USERID 为 `0xF6060400` |

固定组描述符为 M5 和 RTL 的只读表项，由 `(block_id, shape_id, selector)` 查找。M6 将 START 锁存的 selector 送至组执行器，同一节点的两个 panel 据此区分。外层记录 panel 坐标、首个节点内 work ID、work 数量、K、有效 TX/RX 总长及 job 内紧凑偏移。12 个叶行各含节点内 work ID、M0/N0、有效 M/N、K、FILL/HIT、真实原表的 `panel_job_last`、TX/RX 字节和组内偏移。按表逐项检查累计值、坐标、唯一性和边界。选择范围限于第 3 节的四项，DMA 地址和实际传输均由 M5 管理。M5 预检在提交 DMA 前拒绝非法选择、T5/BTT17 身份、错长度与表不一致。绕过软件的错误选择只能产生对应的 M6 选择/长度错误，不能发出叶请求。

HAL 对每个固定投影仍提交一次，保留受控输入快照、整投影输出及 `completed_works=24` 的成功语义。原 RUN（0x20）只带 TX/RX 和作业字段，阻塞期间 HAL 的取消位未传入 M5。BTT19 专用 `ASR_PROJECTION_EXEC_U3_RUN` 使用 `_IOWR('P',0x22,struct asr_projection_exec_u3_request)`，由 M5 owner 落实。沿用已有 40 B 定宽 request，再接偏移 40 的 `__u64 cancel_ptr`，总长 48 B。其布局复用 Conv1 已有的取消载体，独立 opcode 把该配置约束在 OUT/FFN3。TX/RX 指针只用于用户态拷贝，`cancel_ptr` 指向已有 `fixed::cancellation_flag(run)` 的一个原子字节，三者都不送 DMA。ARM32 构建断言结构长度、字段偏移及取消位的单字节 0/1 表示。M5 检查指针高 32 位和区间，HAL 持有 run 与 scratch 至同步返回。M5 在进程上下文读零以继续，读一即锁存取消，其他值或不可读地址使本 job 失败。程序须在接纳前、每次 START/issue 之前、进行中的可唤醒限时等待和最终 copyout 前检查，取消响应上界随 ARM32 实测记录。驱动不得在 IRQ 中访问用户指针。

组选择、物理地址、DMA cookie 和中间进度均为 M5 私有。BTT19 的 HAL、执行器和硬件由配套 manifest 选择，打开时核对实际身份，错误配对在任何 DMA 前失败。生产的每 work 双包及三方完成契约由其原 profile 解释。受影响条目为 M00-IF-006/007/008/009/010/011/012/013、M00-FR-004/005、M00-TM-001/002/003/004/007/201 和 M00-ERR-001。[公共接口](../../../docs/spec/00_INTERFACE_CONTRACT.md) · [现有 UAPI](../../../ps/include/asr_projection_exec_uapi.h) · [HAL 的执行与重排](../../../ps/pl_hal/linux_projection_backend.cc)

## 3. 四组字节语法与逻辑输出

下表为完整独立测试向量中的字节偏移，区间右端开。真实 ioctl 每个节点从 TX/RX 偏移零开始，第二个 panel 的 job 内起点分别是该节点第一组的 TX/RX 长度。每组 `shape_id=1`、`m_valid=n_valid=16`，节点内 `work_id=first+j`、`n0=16*j`、`j=0..11`。末列是从零起的 **外部** TLAST 握手序号。

| selector | block、M0、首 work | K / K64 片数 | 紧凑 TX 区间，B | 紧凑 RX 区间，B | 单组 TX/RX，B | 末 beat TX / RX |
|---|---|---:|---|---|---:|---:|
| `0x80000010` | 1 OUT/p1，0，0 | 2432 / 38 | [0, 505952) | [0, 12288) | 505952 / 12288 | 63243 / 1535 |
| `0x80000011` | 1 OUT/p1，16，12 | 2432 / 38 | [505952, 1011904) | [12288, 24576) | 505952 / 12288 | 63243 / 1535 |
| `0x80000012` | 2 FFN3/p2，0，0 | 640 / 10 | [1011904, 1145120) | [24576, 36864) | 133216 / 12288 | 16651 / 1535 |
| `0x80000013` | 2 FFN3/p2，16，12 | 640 / 10 | [1145120, 1278336) | [36864, 49152) | 133216 / 12288 | 16651 / 1535 |

每组 TX 紧凑串接 `FILL(0), HIT(1), …, HIT(11)`。每个叶以 8 B PARAM 起始，字节 0 为当次输入的 U8 零点 Za，随后 7 B 为零。片按 k0=0,64,…,K−64 的顺序。FILL 在每片先送 1,024 B 行优先 U8 A[16,64]，再送 1,024 B 行优先 S8 B[64,16]。HIT 每片仅送当前 N tile 的 1,024 B B，从同组已退休的 FILL 读取 A。OUT 为 77,832 + 11×38,920 B，FFN3 为 20,488 + 11×10,248 B。每个 HIT 的 PARAM 也须满足同一 Za。组头和 work 间 padding 的长度均为零。来自 64 B 对齐 T5 存储槽的输入仅拷 `input_bytes`，例如 OUT 首槽的 77,888 B 中仅传 77,832 B。

64 位 AXIS 的每个合法 beat 都是 `TKEEP=0xff`。仅 `TVALID && TREADY` 消费数据，遇背压保持 VALID、DATA、KEEP、LAST。叶输入末 beat 在其固定长度重建内部 TLAST，叶输出内部 TLAST 须恰好位于第 128 次握手。外部输入在指定组末**仅一次** TLAST，外部输出仅把最后一叶的合法末拍标为 TLAST。第 j 叶 TX 末握手序号为 OUT `9728+4865*j` 或 FFN3 `2560+1281*j`，RX 为 `127+128*j`。外部实际 TLAST/TKEEP 与语法独立比较并锁错，短包、长包、错误或缺失末标志、错误 PARAM 均导致整组失败。缺少握手而一直停顿由有界作业期限转入恢复。

每叶输出 1,024 B，按 tile 内行、列输出 256 个有符号小端 INT32，数值为 `Σk((A−Za)×B)`。板侧交付始终为按 j 递增的 tile-major，组内地址为 `1024*j + 4*(16*r+c)`。每个节点的 24 个 tile 全部进入私有 staging 后，HAL 按既有 M3 copy plan 重排。对 `r,c=0..15`，逻辑 INT32 的字节地址为 `4*((m0+r)*192+16*j+c)`。每个节点应恰好覆盖 [0,24576)，每个元素写一次。冻结向量对应的行优先 SHA-256 为 OUT `8c57825ce509ba9c142662fcc1e82ecfa6342996702629a348ff5a9cd71aaab6`、FFN3 `7a43e98330d44143f1725f88043c0c5b6a7670f2d8865105b8aefef1bf81ddcb`。四组独立输入与 tile-major 输出的完整哈希和每个边界见[独立 group ledger](raw/group-ledger.json)。

## 4. 源、缓冲区与身份的界限

- M3 放行固定 OUT [32,2432]×[2432,192] 和 FFN3 [32,640]×[640,192]。按 profile 校验模型、节点、权重、类型、shape、工作表与输入视图。A 的源索引为 `(m0+r)*K+k`，B 的逻辑索引为 `k*192+(n0+c)`，其中 `0≤k<K`。按已核验的源布局映射和实际 backing 大小验界。对任意 U8 Za 与 S8 权重，OUT 单元素绝对值上界 2432×255×128=79,380,480，FFN3 为 20,889,600，均在 INT32 范围内。独立数学参考用 INT64 计算再逐元素核对。
- 既有 T5 的每节点紧凑 TX 恰为 OUT 1,011,904 B 或 FFN3 266,432 B，单节点 RX 为 24,576 B。带 pitch 的原 T5 TX 槽文件分别为 1,013,248 / 267,776 B。对**每个**源片、目标组、RX tile 及重排区先检查 `off <= capacity`、`len <= capacity-off`，再取地址；乘积、对齐、前后 guard、累计偏移均查溢出。首行必须起于零，下一行恰接前行，末行恰到声明终点。拒绝越界、洞、叠写、重复或缺行、跨节点或跨 M 面板。用户传入 TX 进入受控不可变快照后才能制包。
- 每通道一个连续 coherent DMA 区和一个当前 descriptor，由 M5 在实际 DMA device 地址域分配并持引用。最大有效 TX/RX 是 505,952 / 12,288 B，两路合计 518,240 B，另计 guard、页舍入、job 快照、24,576 B 私有输出及并发占用。BTT19 的非零长度上限 524,287 B，本 profile 合法长度为 8 的倍数。TX/RX 有效起址均须 8 B 对齐、无 DRE，整个 DMA 区间含 guard 可由 32 位地址表示。MM2S/S2MM 的 BTT 填当前组实际 TX/RX 长度，buffer 容量覆盖该长度。禁止把留有 guard 的整个分配长度写成 BTT。CMA 实际能否分配、运行时可用量与回收归零，均需在 BTT19 板测取证。
- M5 在接纳一个投影时分配非零、单调的 64 位 job generation，两个 panel 共用其数值，分别通过 LO→HI 将该值重新绑定。每次新 job、失败后的同 fd 重试都取新 generation 并从 M0 FILL 开始。每 job 同时预留 24 个非零、不回绕的 32 位 tag。设首 tag 为 base，第 p 个组的 HOST_TAG 为 `base+12*p`，第 j 叶为 `HOST_TAG+j`。先以宽整数证明 `1≤base≤0xffffffe8`。溢出在提交前拒绝。epoch、generation、group tag、源/方向、DMA cookie 和回调上下文按接受时快照绑定，退休前不可重用。发生回绕时须在证明全部旧活动与引用已排空的全新实例/epoch 才可重新分配，64 位 generation 与旧 job 不能发生身份混淆。

## 5. 提交、局部退休、发布与恢复

1. **接纳。** M5 串行化同设备提交，先验证整个 job 的两组、源/目标区、profile 和硬件身份。新 job 或重试必须从对应节点 M0 的 selector 起步。确认上个组已退休、无旧 DMA/回调/IRQ/叶结果，无未确认终态。采集本次计数起点，保留 buffer 引用。M5 写入并读回配置、generation、期望长度，配置 IRQ。HAL/ORT 得到结果之前的 RX 均为本次作业独占的暂存区。
2. **按组启动。** 准备当前组数据并执行所需 DMA 屏障。S2MM submit+issue，读证通道已 armed → M6 START，确认对应 ACTIVE_TAG、BUSY 与无错误 → MM2S submit+issue。每通道同时至多一个组。禁止提前往 provider 队列 submit 下一组，即使尚未调用下一次 issue。固定 Xilinx provider 可在本次 IOC/DLY 的处理过程中启动已挂起的下一项。M5 保留地址与 BTT 的唯一写入权。
3. **局部退休。** M6 只调固定的 j=0..11。M7 对每叶核对内部响应 tag、真实输入和输出长度、正常的内部末拍与结果响应握手。完成原 T5 owner 的匹配 retire、待写入/读返回及结果均已排空、叶 ready 后，才允许下一叶。FILL 的所有 A 写入、PARAM 及退休全部确认后，才开放本组 HIT。A key 绑定 profile/节点/shape、generation、M0、有效行、K、U8 格式及 Za。模型版本与固定权重受 profile 约束。叶 `panel_job_last` 仅对应原节点末 tile（M16/N176）。中间叶的数据可随外部 AXIS 握手连续流入当前私有 S2MM 缓冲，M5 对这些前缀保持独占。正常路径仅组末发终态 IRQ 并允许组 ACK，HAL/ORT 只在整投影成功时获得结果。各组末另有空闲清缓存周期，等待失效生效、所有计数流水和 RAM 应答排空，之后才送外层组响应。
4. **三方汇合。** MM2S、S2MM、M6 的成功事件允许任意先后，以各自的真实证据记录一次。DMA 双方向均须有效 callback、成功 result、匹配 cookie 和 DMA_COMPLETE，双通道无错且传输完成。M6 必须见同 tag 的 DONE、!BUSY、无错误及真实计数。M5 在重编程前读取 S2MM_LENGTH 的**实际** BTT，须等于 12,288，且等于 M6 OUT_BYTES。MM2S 编程长度由当前描述符记录，传输字节由 M6 的真实输入握手佐证。禁止用请求长度回填“实收”。外部 fire 与同拍 TKEEP 如寄存一拍，在途事件清空前不能成功终止。重复、陈旧、矛盾或少一方事件均无发布权。
5. **正常 ACK 与发布。** 在当前身份上 mask M6 IRQ、保留先到的终态与时间戳，核对最终状态和计数，读 LO→HI 周期快照。执行 DMA 读屏障，核对数据和 guard 后将 RX 放入私有 job staging。M5 同步本组 callback 和 IRQ，按 provider 的方式确认 DMA IRQ 已退休，W1C 本组 DONE，读回 STATUS/IRQ 为 0，才复用该组的上下文或提交下一组。M5 在同一 job 两组均通过、ACK 完成、取消检查通过后，才可把 24,576 B tile-major 数据返回 HAL 私有 scratch，返回有效 job_id 与 `completed_works=24`。HAL 检查完整返回值，再私下重排。提交给 ORT 的唯一成功点位于完整重排与最终身份/取消检查之后，借用现有 RunContext 的发布仲裁，先接受的取消胜出。任一失败均不交付行、tile 或部分成功计数。copyout 错误可能局部写入 HAL 私有 scratch，该指针不得用作 ORT 输出，失败即丢弃。一个节点已成功发布的结果不参与另一节点的重试。
6. **故障与同拍取消。** 未 arm 时直接撤销软件预约。S2MM 已 arm 而 START 尚未接受时，撤销已提交的 RX 并同步双方。自 START 至成功发布点，M5 观察到的取消位、信号、超时、首/中/末叶错误、错 tag/长度或任一路硬件错误统一撤销本 job。首先标记取消/失败、封闭后续组、使缓存与所有私有结果失效，保存首错和原始身份。M6 IRQ 可早于排空，ISR 先 mask、读回、记录，不在 BUSY 时 W1C。ABORT 在接受边沿就阻止新叶请求、新写入及新输出承诺。已有的 AXIS 输出保持 DATA/KEEP/LAST/VALID 至握手或协调复位，STOP 仍接收并丢弃迟到输入。外部物理握手继续记账，废弃数据不写入下一代缓存。错误优先于成功，同拍撤销优先于新退休/发布。
7. **停机证明与重试。** M5 协调 ABORT、双方向 terminate+sync，依据 provider 和两个 DMA 硬件通道的 `RUN=0, RESET=0, HALTED=1` 读回证明停读/停写。排空两路旧 DMA IRQ/回调及 M6 ISR，确保不可再触及旧内存。等待 M6/M7/M8 无在途结果、RAM 返回或待记账事件，记录 !BUSY 终态，再 W1C 并读回。若已停 DMA 而一个被背压的旧 beat 仍无法握手，以有效域复位完成流端协调终止，记录复位前状态、GPIO 有效复位的断言和释放、身份、寄存器/IRQ 清零及复位后静止。复位清除了事件时以复位读回作清除证据。只有硬件停机、旧 IRQ/软件引用退休、局部静止三项均成立，才归还缓冲区、推进恢复 epoch、重建回调并允许同 fd 新 job。缺少任一证明则 OFFLINE/quarantine，拒绝复用、释放、重新 START，保留仍在途的内存及上下文，由 M5 监督迟到的停机证明。等待超期和 tag 变化本身都不能释放所有权。[M5 已有停机/读回路径](../../../ps/driver/asr_m6_joint_probe.c) · [BTT17 组执行器](../../../pl/rtl/dataflow/m7_u3_group_trial.sv)

HAL 的关闭协议先封闭新调用、置当前 RunContext 的取消位，保持 run 和 scratch 引用，等待阻塞 ioctl 经上述恢复路径返回后才 close(fd)。单独由另一线程调用 Linux close(fd) 只移除该描述符，已进入的 ioctl 持有 file 引用并继续执行至其终态。M5 保留该作业及缓冲区的所有权，待调用退出、最后一个 file 引用归还后才执行 release。随后仍需满足正常回收或 quarantine 条件。验证分别观测 HAL 主动关闭和单独并发 close 两条路径。

## 6. 独立验收与交接

| 判据及关联测试 | 交付与通过条件 | 本次证据 |
|---|---|---|
| 参考输入、48 个叶和四组的正例；T-MODEL-02、T-DATA-01、T-COMPUTE-01 | 从 U0a 的模型派生向量、独立 INT64 算术和原表重新生成每个组的双向长度/哈希、TLAST 序号和每个输出元素。测四个 selector、两个节点、交替输入及 Za，逐字节比对 24,576 B/节点 | 冻结向量的主机四组账本已复算 PASS。BTT19 RTL/板均 NOT_RUN |
| 容量/身份；T-DMA-01、T-CTRL-01 | 拒绝错 ABI/selector/block/shape、错方向/长度/未对齐、少一字节、溢出、输入槽 padding 误入、组号跳转、LO/HI 撕裂、tag 临界值和回绕。软件拒绝时无 DMA doorbell，硬件拒绝时无叶请求。核对滚动代际、guard、地址/CMA、实际 RX BTT | BTT19 NOT_RUN |
| 帧与控制；T-DATA-01/02、T-CTRL-02、T-COMPUTE-02 | 48 叶全程独立 scoreboard。在首/中/末叶覆盖早/晚/缺 TLAST、坏 TKEEP、Za/首错/tag/len、末拍长期背压及迟到 RAM 响应。在 START、FILL/owner retire、HIT、末 RX 握手、DONE/ACK 同拍注入取消/复位。旧 beat 稳定，无额外输出、早 DONE 或跨代写入 | BTT17 部分仿真与物理正例已有记录。BTT19 NOT_RUN |
| 完成、原子发布与恢复；T-DMA-02/04、T-INTEG-01、T-RUNTIME-02/03 | 预先覆盖三方事件 6 种顺序、缺失、重复、迟到、旧 callback 在新绑定后返回、各阶段错误/信号/关 fd。取消位覆盖 0→1、非法值/地址及在途等待。在 OUT 和 FFN3 各自第二组的末叶/末拍及 ACK 前故障，向 HAL/ORT 交付 0 字节，成功事件为零。验证已知停机→同 fd 新 generation 完整通过，未证明停机→保留引用并拒绝重试，随后迟证明可安全退休。板测记录物理停写和 IRQ 排空，能区分测试注入与真实硬件事件 | 现有主机 publication oracle 仅演练 OUT 两组的次序、长度/事件错误和第二组取消。BTT19 驱动/实板 NOT_RUN |
| 整机、物理事件和时间；T-CTRL-02、T-INTEG-01、T-E2E-01、T-PERF-01 | 同一快照下 100 MHz 整机 route，setup/hold 收敛，路由完成，检查 DRC/CDC、无未约束内部端点。核对 XSA/IP 的 `c_sg_length_width=19`、Simple/非 Micro、64 位 AXIS、32 位地址、无 DRE，运行 DT `xlnx,sg-length-width=19` 与实际 provider 长度上限、单次 MM2S/S2MM LENGTH 编程和实际 RX 读回。每 Decode 4 次 M6 START、每方向 4 个 doorbell、三路物理成功 IRQ 各 4，双向总字节 1,278,336/49,152。记录四组 M6 周期、每个完整投影墙钟、识别输出与同录音同条件 T5 配对结果 | BTT19 NOT_RUN。板测必须核对启动、运行、恢复时的 FCLK0 实读。原启动配置约 50 MHz，测试 overlay 已实读约 100 MHz；发布镜像仍受 [Issue #20](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/20) 跟踪 |

验收按同一个 manifest 绑定规格 SHA、代码/补丁、M3 配置、PS/RTL 常量、DTB/bit/XSA、provider/kernel/模块、输入/Golden 和恢复物料。物理 IRQ 使用独立系统 IRQ 计数前后差，逻辑 callback、doorbell、START 分开计。记录完整组边界的 trace-on、同实测时钟的 trace-off 主测、温度/线程/输入和 wall clock。U3 的受控变量是每个外部 packet 包含的叶数，U4 A/B 复用带来的输入字节变化由后续独立配置与新账本验收。

单一板卡 owner 在 DMA 启动前核对 FCLK0 开启状态、父 PLL 锁定、实际分频与推导速率，沿用已验证的 100,000,000 ± 10 Hz 取整核对范围。速率不符时停止组提交，保留采样证据。BTT19 需重新留存完整 BD/实现资源（LUT、FF、RAMB、DSP）、时序与上板清理记录。[板级时钟检查](../20261201-u3-independent/check_navigator_fclk0.sh)

**复核记录**　以 U0a `eca2d54` 和 T5 表为源，在此工作树运行 `python reports/P7-002/20261201-u3-int8/raw/group_oracle.py D:/Github_Project/ASR_Accelerator-int8-util-20261201/build/u0a-int8-oracle`，四组所有字段与存档 JSON 逐项相同，退出 0。运行 `python reports/P7-002/20261201-u3-int8/raw/publication_oracle.py`，退出 0。上述程序独立于待实现的 BTT19 生成器、M5 和 RTL。T5 工作表 SHA-256 为 `0513f1114b2fdf41af4a69d44522d056e4dbc92f77c0bd5c091d404046639693`。完整参考输入和 Golden 的 SHA-256 分别为 `ccfe2b85f94f8248a55e5154ba9cef44398d4ecc7c253c47509f2848e10c5132` 和 `ccee74d3d9602aa19ad8ab93e8d9a5aae26aa00b1383a71a09da26738a6db487`。[U0a 资产与版本](../../P7-001/20261201-u0a-int8/raw/assets.json) · [原始 48 行](../../P7-001/20261201-u0a-int8/raw/ledger.json) · [组参考](raw/group_oracle.py) · [发布参考](raw/publication_oracle.py)

**交回主 Agent**　按开发计划 §14–15 安排功能实现和独立验证，M5 单一 owner 整合 U1/U2 的共用 executor/UAPI/HAL，M3 与整合 owner 共同绑定组表和 BD/DT；板卡只交一个操作 owner。独立验证先锁定上述参考与输入，再绑定实现快照。实际 provider 上限、CMA、BTT19 物理时序、故障恢复及作业延迟用本表对应的实测证据关闭。U4 另领固定输入、输出顺序、缓存和物理证据的单因素任务包。
