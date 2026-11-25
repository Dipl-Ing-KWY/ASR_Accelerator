# M7 8×8 双投影馈送实现合同

v0.1 · 2026-11-23 · P4-003 · M7.S02–S04 与最小分片调度 · `deployable=false`

[M7 父规格](../07_DATAFLOW_BUFFER.md) · [公共合同 M00-IF-014](../00_INTERFACE_CONTRACT.md#m00-if-014) · [串行参考实现](07_DATAFLOW_BUFFER_IMPL.md) · [M8 原型](M8_SYSTOLIC_PROTOTYPE.md) · [P1-006 参考证据](../../../reports/P1-006/20261123-navigator-8x8-reference/summary.md)

## 1. 适用范围与配置身份

本合同供功能实现和独立验证共同使用，选择 P1-006 已给出地址模型的并行馈送候选。内部 bank、信用和周期按本文冻结，整体状态仍为 Proposed。既有串行 reference profile 的结构和周期继续适用其原配置。

顶层为 `pl/rtl/dataflow/m7_projection_feed.sv`。S02 解析输入包，S03 保存当前分片，S04 配对输出向量。顶层只承担这些单元所需的 work 接收、分片顺序、完成保持及停止控制。生产 work ROM、M6 寄存器、DMA 编程、结果 RAM 与 S2MM 打包留在各自原有职责。

| 项目 | 本候选值与来源 |
|---|---|
| 来源 profile | `configs/model_preparation/navigator_dma_8x8_reference.json` |
| profile ID | `navigator-xc7z020-8x8-axi-simple-reference-v1` |
| profile SHA-256 | `b57a812b8490c9d95a31e9ef7398dd5f2a1fb3ba55a8e9a0fd324ac852eb1a5e` |
| 物理 Tile / AXIS | `MT=8, NT=8, KT=64`，64-bit TDATA，8-bit TKEEP |
| 算术 | A 为 U8，B 为 S8，`Za` 为 work 内固定 U8 标量，`Zb=0`，`arith_cfg=0` |
| work 来源 | 外部按冻结工作表提交已验证元数据，batch 扁平化为 0 |
| 本地合法范围 | `1<=m_valid,n_valid<=8`，`1<=K<=4096` |
| 实测与综合状态 | 单模块映射和时序估计见联合验收报告。布线后时序、DMA/板端互通和全路径性能待验证 |

每个 work 的输入字节数为 `8+1024*ceil(K/64)`。K 为 4033–4096 时包长 65,544 B，超过来源 profile 的 65,535 B TX 上限。该范围用于本地协议验证，部署生成器仍须执行原容量校验。P1-006 已发布的 38 片和 10 片工作包保持其已有输入身份。

## 2. 顶层端口与握手

所有端口在 `clk_compute` 域。`rst_compute` 高有效且同步采样。以下方向均以 `m7_projection_feed` 为视角，未标宽度的信号均为 1 bit，全部数据字段均为无符号位串，B 字节由 M8 按 S8 解码。

| 方向 | 端口 | 含义 |
|---|---|---|
| 输入 | `clk_compute, rst_compute, cancel` | 同域时钟、复位及持续取消请求 |
| 输入 / 输出 | `work_valid` / `work_ready` | 接受一个 work |
| 输入 | `work_tag[31:0], work_m0[31:0], work_n0[31:0]` | work 身份与固定全局起点 |
| 输入 | `work_m_valid[15:0], work_n_valid[15:0], work_k_total[15:0]` | 有效 extent 与完整 K |
| 输入 / 输出 | `s_axis_tvalid` / `s_axis_tready` | 外部输入 AXIS |
| 输入 | `s_axis_tdata[63:0], s_axis_tkeep[7:0], s_axis_tlast` | 包数据及边界 |
| 输出 / 输入 | `tile_req_valid` / `tile_req_ready` | 与 `compute_engine_top` 同名通道 |
| 输出 | `tile_req_tag[31:0], tile_req_slice_id[15:0]` | 当前 work 与片序号 |
| 输出 | `tile_req_first_k, tile_req_last_k` | 首片与末片 |
| 输出 | `tile_req_m_valid[15:0], tile_req_n_valid[15:0], tile_req_k_valid[15:0]` | 当前片 extent |
| 输出 | `tile_req_k0[31:0], tile_req_batch[31:0], tile_req_m0[31:0], tile_req_n0[31:0], tile_req_arith_cfg[31:0]` | 当前 K 起点和 work 快照 |
| 输出 | `tile_req_a_signed, tile_req_b_signed, tile_req_za[7:0], tile_req_zb[7:0]` | 固定为 `0,1,Za,0` |
| 输出 / 输入 | `mac_valid` / `mac_ready` | 完整 A/B 向量的一次配对传输 |
| 输出 | `mac_tag[31:0], mac_slice_id[15:0], mac_q[15:0], mac_a[63:0], mac_b[63:0]` | 与 `compute_engine_top` 同名同宽 |
| 输入 / 输出 | `slice_rsp_valid` / `slice_rsp_ready` | M8 正常片响应 |
| 输入 | `slice_rsp_tag[31:0], slice_rsp_slice_id[15:0], slice_rsp_last_k` | 当前片响应身份 |
| 输出 / 输入 | `feed_done_valid` / `feed_done_ready` | 本地馈送完成保持通道 |
| 输出 | `feed_done_tag[31:0], fault, quiescent` | 完成身份、粘滞协议错、本地静止 |

正常内部 `fire` 在有效边沿由 pre-edge `valid && ready` 定义。`tile_req`、`mac` 和 `feed_done` 停顿时保持 valid 与全部 payload。work 握手后完整锁存元数据，后续输入端字段变化不改变本 work。无效 descriptor 在握手边沿锁 fault，不能开始包解析或发送 tile。

`feed_done` 只证明本模块接收了完整合法输入、发送了全部 MAC 并消费匹配末片响应。M8 的 result 通道由外部接收器独立接收和核验，保持 M8 末片响应晚于最后 result 握手的原合同。集成到完整 M7 时，S05 必须补齐 M07-TM-201 的最终结果写提交门控，S06 完成输出后才可发布正式 `work_rsp`。

## 3. 输入 packet 与分片上下文

一个 work 恰有一个 packet，beat 内最低字节 lane 对应最低地址。所有已接受 beat 必须 `TKEEP=8'hff`。首 beat 为 PARAM，`TDATA[7:0]=Za`，`TDATA[63:8]=0`，`TLAST=0`。仅在 PARAM 合法握手后形成 Za 快照，整个 work 保持。

令片序号 `s=0..ceil(K/64)-1`。每片依次有 64 个 A beat 和 64 个 B beat，包含完整物理 padding。只有末片的第 64 个 B beat 置 TLAST，其余 beat 的 TLAST 均为 0。段切换和长度由计数决定，数据值不参与边界判断。

每片请求字段按 `slice_id=s`、`k0=64*s`、`k_valid=min(64,K-k0)`、`first_k=(s==0)`、`last_k=(k0+k_valid==K)` 生成。tag、m0、n0、有效 M/N、Za 在 work 内不变。`batch=0`、`arith_cfg=0`。

输入仅在 PARAM、A_LOAD、B_LOAD 及停止后的丢弃阶段开放 ready。正常接收的每个 A/B beat 在同一握手边沿提交一个 64-bit RAM 字。未握手不推进地址或段计数。坏 keep、错位或缺失 TLAST、PARAM 高位非零使 fault 粘滞，故障 beat 不写入有效 Tensor。完全中断的输入由外部期限与 cancel 终止。

生产包按 P1-006 将无效 A 元素填 Za、无效 B 元素填 0。馈送端依据 extent 屏蔽无效 M/N，且永不发出无效 K，因此验证可在无效区域放入不同字节，证明其不会进入有效运算。padding 内容本身不触发协议错。

## 4. bank 地址与同步读

| 存储 | 容量 | LOAD 写映射 | FEED 读映射 |
|---|---|---|---|
| A | 8 个行 bank，每个 `8×64 bit` | 段内 beat `w=0..63` 写 bank `w/8`、字地址 `w%8` | 同拍读取八个 bank 的字 `q/8`，各取 byte `q%8` |
| B | `64×64 bit` | 段内 beat `w` 写地址 `w` | 地址 q 的完整字给出八个 B lane |

每片 A/B payload 各 512 B，总计 1,024 B。两个待发送向量占最多 32 B A/B payload，另计 RAM 读出寄存器、身份和控制状态。物理 BRAM 数由综合映射记录。

LOAD 与 FEED 互斥，不依赖同址读写模式。最后 B 写提交边沿为 L，`tile_req` 最早在 L+1 握手。tile 握手边沿为 T，最早读请求为 T+1。同步 RAM 的已接受读在下一边沿返回并入向量队列，最早为 T+2。最早 `mac` fire 为 T+3。

一次读请求原子地预约同一 q 的八个 A 行字及一个 B 字，附带 work tag、slice_id、q。返回时组合完整 A/B 配对向量。`mac_a[8*m +: 8]` 为 A[m,q]，`mac_b[8*n +: 8]` 为 B[q,n]。`m>=m_valid` 或 `n>=n_valid` 的 lane 明确置 0，M8 同时按请求 extent 屏蔽对应行列。

## 5. 两个信用与连续供数

每片有读游标 issued 和已发送游标 sent，初值均为 0。读请求接受才推进 issued，`mac` fire 才推进 sent。恒有 `0<=sent<=issued<=k_valid`，`used=issued-sent=read_in_flight+queued_vectors`，且 `used<=2`。一次同步读最多在途一拍，返回队列可容纳两个完整向量。

本边沿已有 MAC fire 时可立即复用它释放的信用。只有 `issued<k_valid` 且 `used-mac_fire<2` 才允许新读。返回入队消耗先前预约的信用，不另外获取信用。输出始终取队头，q 必须依次为 0..k_valid-1。stall 期间允许在剩余信用内预取，队头保持稳定。

在无 tile/MAC 背压时，必须从 T+3 开始连续 `k_valid` 个边沿各产生一次 MAC fire，最后一次为 `T+k_valid+2`。这是一拍一组 16 B 操作数的本地验收合同。LOAD、片响应、结果消费和 DMA 等待分别计时，整 work 时间包含这些阶段。

## 6. 顺序、完成与停止

状态顺序为 `IDLE → PARAM → A_LOAD → B_LOAD → ISSUE → FEED → WAIT_SLICE`。非末片匹配响应后进入下一片 A_LOAD，末片匹配响应后进入 DONE。前片响应握手前不得覆写该片 bank。

`slice_rsp_ready` 仅在本片最后 MAC fire 后的 WAIT_SLICE 有效，最早为最后 MAC 边沿的下一边沿。响应握手时核对 tag、slice_id 和 last_k，任何不匹配锁 fault。提前呈现而未握手的响应保持等待，不能推进片号。末片响应还须已验证输入末 TLAST，且读在途和向量队列均为空。

DONE 保持 `feed_done_valid/tag` 至握手。期间 `work_ready=0`，不接受输入 packet。完成握手后才回 IDLE，新 work 最早下一边沿接受。

同边沿优先级为 `reset > 已观测错误 > cancel > 正常完成 > 正常推进`。已观测错误包括已锁存 fault 和正常逻辑握手检出的错误。cancel 边沿屏蔽正常逻辑握手，外部 AXIS 丢弃拍不参与错误检查。reset 同步清 fault、停止锁、上下文、计数与通道 valid，RAM payload 无须清零。reset 有效期间所有 ready/valid 为 0。释放后的第一个有效边沿只建立 reset_done，从再下一边沿起允许请求 fire。

cancel 一经采样即锁存停止状态，即使随后撤低也保持到 reset。单独 cancel 不新增 fault，已锁存错误保持。停止边沿及之后禁止内部 work/tile/mac/slice/done 逻辑 fire，撤销队列与完成 valid，停止新读及有效 RAM 写。已经发出的同步读保留排空跟踪，返回直接丢弃，不等待已取消的消费者 ready。

外部 AXIS 从 cancel 边沿起按 drop-only 接收，`s_axis_tready=1`，已发生的物理握手属于丢弃流量，不更新成功 Tensor、段计数或 Za。fault 停止后采用相同丢弃策略。同步 reset 期间 ready 为 0。停止后的丢弃 beat 不产生新的包解析错误，也不构成新 work。

`quiescent` 只描述本 feeder。健康 IDLE 且 reset_done 已建立时为 1，正常活动或 DONE 未消费时为 0。停止后需所有读在途排空、队列及内部 valid 清除后才置 1。drop-only 输入不阻止本地静止，quiescent 为 1 仍禁止接新 work。集成层另合并 M8 静止、结果与输出 pending 状态，并由 M5 证明 DMA 停止。

## 7. 独立验收与证据

验证先以独立 M8 stub 检查字节、向量和每个握手边沿，再连接现有 `compute_engine_top`，参数为 `M_ROWS=8, N_COLS=8, MAX_SLICE_K=64, MAX_TOTAL_K=4096`。预期值从原始矩阵与本合同坐标公式独立推导，不从 DUT RAM 或输出反推。

| test ID / 本轮场景 | 必须检查的行为 | 需求与单元 |
|---|---|---|
| T-DATA-01 / packet_bank_vector | P1-006 两投影输入回放，m/n 为 1 和 8，K 为 1、63、64、65、4096，多片与连续 work，多种 Za，尾区扰动 | M07-FR-001、M07-IF-001/002/201、M07-NUM-001/002，S02–S04 |
| T-DATA-01 / independent_m8 | 每个有效结果与独立 INT64 累加后 INT32 对照，交替 work 与参数，验证结果 sink 和末片响应次序 | M07-FR-003、M07-TM-001，S04 与 M8 联合子项 |
| T-DATA-02 / malformed_input | m/n/K 越界，PARAM 非零高位，keep 孔洞或非 FF，提前和缺失 TLAST，错响应身份，缺输入后 cancel | M07-ERR-001、M07-TM-002，S02 与最小停止控制 |
| T-DATA-03 / credit_and_edges | 逐拍检查 L+1、T+1/T+2/T+3，连续一拍一组，随机输入/tile/MAC stall，两个信用占满，队头稳定，无重复遗漏或越界 | M07-FR-002、M07-TM-003/004，S03–S04 |
| T-DATA-03 / slice_and_done | 前片响应停顿时无覆盖，提前响应等待，最后 MAC 与响应相邻边沿，done 长停顿和下一 work 首拍 | M07-TM-003/005、M07-IF-201，最小调度 |
| T-DATA-02/03 / cancel_reset | LOAD、读在途、队列满、MAC stall、WAIT_SLICE、DONE 各阶段取消或同步复位，取消边沿 AXIS fire，旧读排空，reset 后首 work | M00-TM-007、M00-IF-016、M07-TM-004/006，S02–S04 与停止控制 |

每轮记录 requirement ID、S ID、test ID、profile/hash、输入/hash、seed、工具版本、命令、退出码及独立报告路径。覆盖缺口见 [P4-003 输入子项验收](../../../reports/P4-003/20261123-m7-feed-8x8/summary.md)。

M07-TM-201 的结果写提交、M7.S05/S06 的输出字节链、完整 S01/S07、生产 ROM、DMA 与板级验收继续使用原规格门槛。本轮馈送子项通过后，P4-003 整项和 G3 仍按各自完整验收条件推进。
