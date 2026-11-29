# T5 W8 16×16 单 A panel 缓存契约

版本 v1.0，2026-11-29。架构决定为采用一个由 M7 持有的 16 行缓存。每个投影的两个 M panel 各在首个 N tile 随计算装入 A，其余 11 个 N tile 从片上读 A。固定表指定动作，M5 提供投影输入世代，M6 正常退休决定何时可以跨 work 命中。适用候选为 `deployable=false`。

计划 commit `991af3d7bc8865ea46f7a1d227a4ef09f8a557be`、blob `d16cc80c7d20c565d41d3bc00698d5eaa04b64f8` §10；T3 上游 `7bb6136512ad5eab55f2d5e1f4cc0ed5b0467b57`；独立 T5 主机判据 `37e7206f73a0c683cd032626bc5c869875f78121`。验收关联 P4-003、P1-006、P7-002。[冻结计划](../../P4-001/20261129-throughput-t0a-20261128T235649Z/raw/plan-v1.0.md) · [任务包](task.md) · [T3 回放和资源](../20261129-throughput-t3-20261128T235649Z/summary.md)

## 1. 方案与依据

| 可实施的方案 | 写入与读取代价 | 决定 |
|---|---|---|
| T3 对每个 work 重发 A | 原 AXIS 包及双页 RAM 已在 48 work 精确回放。稳态 330,624 拍，有背压 400,510 拍，TX 2,359,680 B | 作为同精度周期对照 |
| 每行一个 64-bit 同步读写 bank，深度 304 | 入站一个 beat 写一行的八个相邻 K。读端 16 行同址并行，既有 reader 从每行选择同一个 byte lane。每行 2,432 B，同址广播到 16 行；内部读总线 1,024 bit | 选用。接口直接匹配 T3 的一拍同步 RAM、byte mux 和双 credit，允许同时写后片及读前片 |
| 先暂存一整片，再按 K 转置到两组 64-bit 宽深 RAM | 可用 1 KiB 行缓存集齐 16 行，再在接收 B 的 128 拍间按 q 写 64 个 128-bit 字。需要转置读取、第二重写入及“转置和 B 均已完成”控制 | 作为资源或布线实测超限时的备选，切换时重新核对延迟、释放边沿和 PPA |

单一 64-bit 行优先 RAM 的一次读仅覆盖一行的连续 K 字节。16 行 bank 用独立的 16 个读端口解决列向量供给。按每行一座 512×64 配置估算 A 占 16 个 RAMB36 级存储体。T3 的实测为两个 B 组占 2 RAMB36，A/reader 含 LUTRAM。T5 的 BRAM/LUTRAM、扇出和 100 MHz 裕量由实际综合、实现报告给出。[T3 RAM 原语表](../20261129-throughput-t3-20261128T235649Z/raw/ram/ram_cells.txt) · [T3 存储与 reader](../../../pl/rtl/dataflow/m7_projection_feed_overlap.sv)

## 2. 固定表、包和身份

候选配置名 `navigator-xc7z020-w8-16x16-k64-apanel-v1`，`layout_version=3`。预留候选 M6 `ABI_VERSION=0x80000002`、`BUILD_ID=0xF6050001`、`CONFIG_ID=0xF6050301`，板壳绑定时使用 `FIXTURE_ID=0xF6051000`。M3 从同一份布局和表项生成 schedule、copy plan、PS/HAL 和 M6 ROM/常量，将固定原模型、包布局、表及生成物的 SHA-256 绑定在 manifest。板配置由集成方绑定同一候选。启动前校验整套身份，旧串行、T3 和 T5 各自选择对应表。现有候选 ABI 的末个寄存器是 `0x4C`。[W8 16×16 既有规格](../../../docs/spec/implementation/M5_NAVIGATOR_16X16_REPLAY_CANDIDATE.md) · [M6 映射](../../../docs/spec/implementation/M6_P3_003_CONTROL_PROFILE.md)

两节点 `M=32,N=192,Mt=Nt=16,Kt=64`，block 为 1/2，shape 为 1。每个投影 work_id 从 0 到 23。`m0=16*(work_id div 12)`，`n0=16*(work_id mod 12)`，两个有效范围均为 16。M3 按完整 `(block_id,shape_id,work_id)` 生成并校验以下字段。

| 字段 | 值与用途 |
|---|---|
| `cache_cmd[1:0]` | `01=FILL` 用于 work 0/12，`10=HIT` 用于其余行。`00=BYPASS` 只供旧 profile；`11` 保留。T5 拒绝 00/11、动作与固定坐标不符的表项 |
| `job_last` | 仅 work 23 为 1，标记该投影最后一次正常退休，触发失效 |
| 固定范围与长度 | `m0,n0,m_valid,n_valid,k_total,expect_in_bytes,expect_out_bytes` 与 cache_cmd 同源。整 work 的 K 范围为 `[0,k_total)`。记录各片角色、相对字节偏移和长度，外部地址继续由 M5 持有 |

每个 work 一个输入、一个输出 packet。PARAM 为原有首个 64-bit beat，低 8 bit 是本次实际 Za，高 56 bit 为零。FILL 随后每片接 128 个 A beat 和 128 个 B beat，HIT 每片只接 128 个 B beat。A 片为 16×64 行优先，B 片为 64×16 K 优先。所有输入 beat 的 `TKEEP=0xff`，仅末片最后一个 B beat 置 TLAST。输出每 work 恰 128 个完整 beat，tile 行优先小端 INT32，末 beat 置 TLAST。M3/HAL 依固定表直接生成缩短包。M5 只对有效包长编程 MM2S，slot 对齐填充另计，S2MM 有效长度核对 1,024 B。现用诊断额外的 RX 守卫容量可以继续单列。

| 投影 | K / 片数 | FILL 字节 × 次数 | HIT 字节 × 次数 | 该投影有效 TX | 该投影有效 RX |
|---|---:|---:|---:|---:|---:|
| OUT | 2,432 / 38 | 77,832 × 2 | 38,920 × 22 | 1,011,904 | 24,576 |
| FFN3 | 640 / 10 | 20,488 × 2 | 10,248 × 22 | 266,432 | 24,576 |
| 全部 | 48 works | 4 FILL | 44 HIT | **1,278,336** | **49,152** |

总 TX 包含 PARAM 384 B、A 98,304 B、B 1,179,648 B，共 159,792 个 64-bit beat，比 T3 少传 1,081,344 B。内层仍有 73,728 次合法 MAC 向量握手，共 18,874,368 个有效 MAC。[独立逐 work 账本](raw/ledger.json)

## 3. M5 → M6 → M7 控制面

1. 每次接受一个固定投影调用，M5 在设备串行所有权下分配非零 `G=job_sequence:u64`，把该次完整输入快照与 G 绑定。运行期输入发生替换、重试或切换投影时分配新 G。现有 executor 已有完整 `job_id`，其 `p.epoch` 是低 32 位派生的跟踪字段。T5 传完整 job 序号。M5 在设备 epoch 内保证唯一，重建驱动、恢复、换 profile 或可能重复使用 G 之前，先隔离旧事务、协调域 reset 和读请求排空。耗尽时停止分配，重建受识别设备世代。该隔离边界把硬件隐含设备 epoch 与 M5 的完整 JobToken 对齐。[现有 M5 分配与配置路径](../../../ps/driver/asr_m6_joint_probe.c) · [公共身份/完成合同](../../../docs/spec/00_INTERFACE_CONTRACT.md)
2. T5 专有 GP 本地字地址 `0x50 JOB_GEN_LO`、`0x54 JOB_GEN_HI`，复位读值零。M5 每个投影在首个 START 前顺序写一次 LO、HI，并回读完整 G。两个写均要求非 busy、完整 `WSTRB=0xf`。LO 暂存低字、开始重新绑定并立即废止原绑定及 panel；成功 HI 原子提交 `{HI,staged_LO}`。未先写 LO、组成零、busy 写或部分写返回 SLVERR。非法写对既有状态无副作用，尚未完成配对的 LO 仍处于待提交状态。读取两字给出最近完整提交值，START 只在本次 G 已完整提交且原有 ready/IRQ 条件满足时接受。写半对期间 START 返回 SLVERR。各 work 的 START 将完整 G 与原有身份一起锁存。job 最后退休、ABORT、fault、reset 均撤销该绑定。LO/HI 地址和 START 扩展以 T5 配置启用。
3. M6 按原顺序在 START 后验证选择器及预期字节。集成层从锁存的选择器查同一固定行，随 `work_req` 发送 `cache_cmd[1:0], job_gen[63:0], job_last`、block/shape、原有 tag 和几何；payload 保持至 fire。跨通道继续使用完整 work tag 核对 work/slice 响应。work tag 每个 work 改变，TX staging 地址可重复使用，二者都无法标识跨 work 的同一份 A。命令走 GP 配置所选的 ROM 行，DMA 线上额外协议头为 0 B。顶层须把 T5 使能和 T3 的 `OVERLAP_LOAD=1` 贯穿到真实 M7。[现有 M6 ROM 生成](../../../scripts/model_preparation/generate_m6_control_profile.py) · [当前核心接线](../../../pl/rtl/integration/navigator_projection_core.sv)
4. M7 的逻辑 key 为 `(model/profile/layout, block_id, shape_id, G, m0, m_valid, whole_k_base=0, k_total, A_arithmetic_context, Za)`。本镜像的模型/布局、batch=0、A=UINT8、B=INT8、Zb=0、arith_cfg=0 均固定并由生成物与配置身份绑定；硬件可将常量折叠。工作范围、G、动态 Za 必须精确匹配，`n0` 选择当次 B 和输出。每投影 SOURCE 的 Za 即使恰相同也依 G 隔离。任何新 profile 引入可变符号、K 起点或其他影响 A 解释的量化字段时，须显式加入 key 再启用。
5. M7 空闲、旧 work 已退休且无待回读时提供 work_ready，合法性在请求 fire 上采样。非法命令、错表坐标或 HIT 的静态 key 缺失/不同，立即以本次 tag 进入原输入故障路径 `ERR_M7_INPUT`，在有效数据面写入/读出、tile 或输出前终止。静态 HIT 匹配后只开放 PARAM；其实际 Za、保留位、TKEEP、TLAST 全部通过才可开放第一个 B、缓存读或 tile。错 Za 已握手的 8 B 属真实边界计数；随后的 STOP 输入可按既有策略接收丢弃。软件停止并恢复，重试从新 G 的 FILL 开始。缺失固定行或预期长度错误仍由 M6 在 ISSUE 之前按原错误码拒绝。

## 4. M7 的物理数据流

单一 panel 最大有效容量为 `16×2432=38,912 B`（OUT 38 KiB）。FFN3 使用同一存储的前 `16×640=10,240 B`（10 KiB）。每行 304 个 64-bit 字，每个 bank 一个同步读口和一个写口，容量包含所有 38 个 K64 分片。段内编号从 0 起。

| 端口事件 | 映射与约束 |
|---|---|
| FILL 的合法 A beat，片 `s`、beat `t=0..127` | 仅写一行 `r=t[6:3]`，行内字地址 `8*s+t[2:0]`，八个小端 byte lane 分别写到 K 索引 `64*s+8*(t mod 8)+lane`。一次 fire 写完 8 B。HIT 的 A 写使能始终为零 |
| 一次 q 读，片 `s`、`q=0..63` | 同次读请求给 16 个行 bank 地址 `8*s+q[5:3]`。同步返回每行 64 bit，由该次请求延迟对齐的 `q[2:0]` 取第一个至第八个 byte lane。`mac_a[8*r +: 8]=A[m0+r,64*s+q]`；16 行共 16 B/q，连续 q 可每拍发起一次 |
| B 输入与配对读 | 两个 64-bit 列组，每组双页。片内 B beat `u=0..127` 写组 `u mod 2`、页 `s mod 2`、页内 q 为 `u div 2`。读同一计算片、同一 q 的两个组返回 16 个 B 字节，与 A 在同一 credit 组装一笔 MAC |

地址按明确位宽形成。A 的片号 6 bit、片内字 3 bit、行内字地址 9 bit，合法 OUT 最大地址 303，FFN3 为 79。B 页内字地址 6 bit，页号拼在 bit 6。以合法范围检查防止截断到浅页。FILL 只在真实、合法的 A 握手上改变 RAM，空转保持所有写使能为零；reset 清有效标识、控制和读信用，数据 RAM 通过有效标识隔离。[已修正的 T3 地址问题](../20261129-throughput-t3-20261128T235649Z/focused-fixed/report.md)

填充分片和计算分片各有独立序号。以 `s mod 2` 选择的 B slot 只在 FREE 时开始接收当前片，FILL 在首个 A、HIT 在首个 B 握手转 FILL 状态。后续 beat 必须属于该 slot 的片号。转至 READY 需要完整 B 的第 128 个合法 beat，以及 FILL 时已完整的 128 个 A beat，或 HIT 时已核对的 committed key。计算最早下一拍按顺序 issue 该片，issue fire 将 slot 转 COMPUTE。计算侧只读 READY 后归自己的片；装载另一片同时写入的 A 绝对片地址与当前读片不同。FILL 计算首个 N tile 时按此方式直接读已装完整片的 panel RAM。初始化过程中外部仍不能 HIT。

匹配 `tag,slice_id,last_k` 的 slice response fire 释放该 B 页，同一边沿不能覆写，下一拍才可再占用。第三片等待所需页变为 FREE。保留 T3 成对一拍同步读和双 credit，读请求与延迟的 q、计算片及所有者关联。MAC 停顿时 FIFO 头和 tag/slice/q/A/B 均保持，发出 q 的游标与已消费 q 各自只按对应 fire 推进。若引入新的 RAM 输出寄存级，必须同步改变 A/B 的延迟、credit 和排空证明。[T3 分片调度](../../../pl/rtl/dataflow/m7_projection_feed_overlap.sv) · [同步返回和 credit](../../../pl/rtl/dataflow/operand_reader.sv)

## 5. 成功退休、失效和排空

M7 唯一持有 panel 的 pending/committed 身份。M6 提供两类本地域通知：正常退休脉冲 `retire_ok=done_set` 和其 `active_tag`，失效通知来自合法 ABORT 提交（含 idle 间隙）、M6 error/持续 cancel、完整投影的 job_last 正常退休或重新绑定。M7 同时观察本域 reset 和 M7/M8 fault。M6 当前在 STOPPING 也置 `work_rsp_ready`，且在 RUN 可先消费成功响应、下一拍才在 quiescent 后裁定 DONE。这要求以 M6 的正向退休和身份共同提交。[M6 成功、错误与停止边沿](../../../pl/rtl/control/work_sequencer.sv) · [M7 末片、输出与正常响应](../../../pl/rtl/dataflow/m7_projection_work.sv)

| 边沿 | 缓存和请求的效果 |
|---|---|
| FILL 请求 fire | 撤销旧 committed key，独占 RAM，锁存本次 tag、G、几何。PARAM 合法后记录 pending Za。逐片填充，仅当前 FILL 内部可读完整片 |
| FILL 已通过末输入、末结果、末输出或响应正被背压 | 继续持有 pending 元数据。`work_ready=0`，不接受第二个 work。前一个 FILL 的末 A/B、TLAST、slice_rsp、输出最后 beat 都不能单独发布 key |
| M7 正常 `work_rsp_valid && work_rsp_ready` | 记录本次响应已消费。M6 核对 active tag 与预期/实际输入、输出字节。已完成的数据面可报告 quiescent；等待退休的元数据与已提交的静态 RAM 不阻塞 quiescent。work_ready 仍等裁定，避免 ready/quiescent 与 DONE 相互等待 |
| 匹配当前所有者的 `retire_ok` | 要求本 work 正常响应在此拍或更早被消费，数据读/向量队列已空。完整 FILL 才将 pending key 原子发布；正常 HIT 保留原 key。若此行为 job_last，立即清空 key 和绑定。新的 work 最早在此边沿之后接受。无所有者或不同 tag 的退休不能发布旧 key |
| reset、ABORT、fault、cancel 或 LO 重新绑定 | 优先于所有发布。撤销 pending 和 committed、阻止新读、有效写和 tile/MAC 接受，清除内部未提交向量。M6 的 ABORT 即使与响应同拍或发生在两 work 之间也生效。空闲重新绑定只使身份失效，active ABORT 仍按原停止路径处理 |

M7 对同拍畸形输入/错误响应执行 T3 的互锁。已经握手的坏输入可被丢弃；同拍 RAM 不落有效写，不启动新 tile/MAC/读。同步读已发时保留 outstanding 到返回边沿，返回数据和旧 FIFO 条目丢弃，下一 work 无从消费。`quiescent` 须等待 cache/B/结果存储的在途读、内部队列和已呈现 AXIS 输出全部排空，保留外部 `TVALID`/payload 直到 fire 或 M5 协调隔离复位。M6 错误通知用于撤销元数据和控制本地停机，保持计数器对真实边界 fire 的观测，避免经 ready/计数反向形成组合环。按照本合同采用排空隔离，同域 reset 清除每一级返回 valid 和信用，复位释放后的首个建立边沿无 work fire。

M6 DONE 只裁定本地 work。M5 继续先 arm S2MM，再 START，最后提交 MM2S。只有同身份 MM2S、S2MM、M6 均正常且实际长度正确，M5 才提交下一行。若 DMA 在 M6 成功后报错，或投影在两行之间提前结束，M5 在放行下一任务前发出已确认的 ABORT/协调复位使旧 panel 失效，并完成既有通道隔离和回调排空。W1C/屏蔽 IRQ 仅影响事件控制。M6/M7 无 DMA 编程操作。

## 6. 冻结验收判据

1. **HOST / T-MODEL-02。** 两份投影共 48 行逐一核对命令、角色、实际发包、命中次数、输出顺序和固定 INT64 对照。有效 TX SHA-256 `ccfe2b85f94f8248a55e5154ba9cef44398d4ecc7c253c47509f2848e10c5132`，RX SHA-256 `ccee74d3d9602aa19ad8ab93e8d9a5aae26aa00b1383a71a09da26738a6db487`。主机参考已通过；被测 pack/生成器另对这份判据逐项验证。[独立 oracle](raw/t5_panel_oracle.py) · [原始日志](raw/oracle.log)
2. **供数 / T-DATA-01/03、T-COMPUTE-01。** 真实 panel RAM 暴露的 q 向量与独立样本逐 lane 比对，覆盖 q=0/7/8/63、首末行、片号 9/32/37、双 B 页/高页位、第三片等待及释放边沿。FILL 自用已装片，HIT 的 44 个包均无 A beat、无 A 写。源开合、MAC/输出/响应背压，连续 ready 时片内一拍一合法向量，停顿不跳 q。完整 48 work 的每个输出 beat、TKEEP/TLAST、input/output count 和 tag 均须正确。
3. **身份、异常 / T-CONTRACT-01、T-CTRL-01/02/03、T-DATA-02。** 正常寄存器 LO/HI 配对、HI 先写、零 G、忙写/部分写、半对 START、G 高 32 位不同；冷 HIT、错节点/M/K/量化或表命令、跨 profile 加载、同几何/Za 但新输入世代。动态 Za 错误在 PARAM 后立即报错，静态错误在请求入口报错。固定签名等常量由生成校验/身份拒绝覆盖。旧响应未退休时提前呈递的 work_valid 应等待；FILL 发布前 abort/fault、STOPPING 中响应握手、M6 错 tag/长度、最后结果或 stalled AXIS beat 加 ABORT、pending RAM 返回加 cancel/reset、正常 job_last、idle ABORT 和 DMA 三方完成失败后重试均须验证。失败不会产生可命中 key、正常发布或迟到的旧向量。串行与 T3 使用既有 profile 和回归；新 ABI、参数和新地址只在 T5 生效。
4. **集成 / T-INTEG-01、T-DMA-01/02。** 真实 M6→M7→M8 路径至少覆盖 FILL→HIT、拒绝、正向退休、命中计数和跨投影/恢复，验证 M6 入口与 ROM/生成表相符。逐 work 对照每路真实握手和长度，保留最早错误及 stop/reset 的证据。仅用 TB 代发 retire 的 feeder 测试覆盖局部边沿；系统和 Custom Op 使用 M5 正常入口。
5. **SYNTH / PERF。** 以 `xc7z020clg400-2`、10 ns 生成实际 Vivado RAM 原语和层级资源报告，核实 16 行同步并读、双页 B、LUT/FF/BRAM、读使能和 RAM→reader 路径。先比较与 T3 相同的 48-work 请求至响应窗口，分别记录稳态和相同源/汇压力、完整周期、输入与 MAC 重叠和有效 TX。工程目标为同频完整双投影 M6 窗口 ≤300,000 拍，即 100 MHz 下 ≤3.0 ms；M6 窗口、work 仿真窗口和完整 Custom Op 墙钟分别归账。系统路由、实际吞吐及同 PCM/线程的板端完整 Custom Op 收益按 T0b/T8 配对验收。

本次架构评审另以独立账本和冻结 `capture.npz`（SHA-256 `fe479ea21b88e16ebbf665dc101e4892a6f6e9c790ccb666e744d8013cf438a3`）检查 §4 的具体寻址。依 work 顺序仅用 FILL 包中各片的 128 个 A beat 组装行 RAM，按 `work,s,q,row` 从 RAM 重读全部向量，逐项对照录制激活 `A[m0+row,64*s+q]`。Python 主机检查退出 0，完整输出如下。

```text
work=48 fill=4 hit=44 writes64=12288 peak_word=303 q_vectors=73728 lane_bytes=1179648 sha256=ef1dbf67c1cab1eaeec297c685dd788a5799e09af201b36ea4b74d580f302cc3
```

## 7. 交接

架构与地址判据已冻结。由主 Agent 分派 M3 表/打包、M5 受信 job 编程及提前失效、M6/集成本地请求与裁定接线、M7 缓存/reader，以及独立验证。T4/T5 的共享 M7 RTL、filelist 和顶层按单一写入者顺序整合。T5 实现、联合 RTL、综合映射、系统时序和板端收益各自待取证。若变更 RAM 延迟、退休条件或输入世代传递方式，须先修订契约版本并同步独立判据。[项目分工与交接](../../../docs/AGENT_DEVELOPMENT_PLAN.md#14-agent-分工与并行约束) · [项目测试计划](../../../docs/verification/TEST_PLAN.md)
