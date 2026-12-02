# M7 U4 A/B 双复用离线组接口 v1

适用范围为 V05-04 的固定 OUT 和 FFN3、U8×S8→INT32、16×16、100 MHz、64-bit AXIS。此候选 `deployable=false`。BTT19 T5、原 UAPI 和生产 bitstream 继续使用各自身份。U4 需要独立的 M6 profile/ABI 和 M5 检查后才能绑定实际设备。[v0.5 §7](../../DEVELOPMENT_PLAN_V0.5.md#7-v05-04ab-双复用及资源控制) · [BTT19 已冻结合同](../../../reports/P7-002/20261202-v05-02-contract/summary.md)

## 固定组和线格式

每投影按 N tile 分为两组，每组 6 个 N tile，按 N→M→K 计算。每个 N tile 产生 M0、M1 两个 16×16 tile。OUT 的 K 为 2432，FFN3 的 K 为 640。组 0 装载两个 A panel，组 1 在同一作业中复用它们。两组都逐个装载 6 个 B panel。A panel 内为 16 行连续 K 字节，两个 panel 按 M 排列。B panel 内为 K 行连续 16 字节。收入一组时全部 beat 的 TKEEP 为 `0xff`，精确在本组末 beat 发出 TLAST。输出每个 tile 内按小端 INT32 行优先，TLAST 只在本组第 1536 个输出 beat。

32 字节组头使用小端 `struct <4sBBBBHHHHIIQ>`。

| 字节偏移 | 字段 | 允许值 |
|---:|---|---|
| 0 | magic | ASCII `ASR4` |
| 4 | version | 1 |
| 5 | projection | 1 OUT，2 FFN3 |
| 6 | group | 0 或 1 |
| 7 | Za | UINT8，当次输入零点 |
| 8 | K | 2432 或 640，与投影匹配 |
| 10 | first_n | 0 或 6，单位为 tile |
| 12 | n_count | 6 |
| 14 | flags | 组 0 为 1，组 1 为 0 |
| 16 | selector | `0x80000020` 至 `0x80000023`，与可信请求一致 |
| 20 | payload_bytes | `(6 + 2*(group==0))*16*K` |
| 24 | generation | 非零 UINT64，与可信请求一致 |

| selector | 投影与组 | TX 含组头（B） | 解码内 TX 偏移（B） | RX（B） | 末输入 beat 索引 |
|---|---|---:|---:|---:|---:|
| `0x80000020` | OUT 0 | 311,328 | 0 | 12,288 | 38,915 |
| `0x80000021` | OUT 1 | 233,504 | 311,328 | 12,288 | 29,187 |
| `0x80000022` | FFN3 0 | 81,952 | 544,832 | 12,288 | 10,243 |
| `0x80000023` | FFN3 1 | 61,472 | 626,784 | 12,288 | 7,683 |

合计有效 A+B 为 688,128 B，组头 128 B，零 padding，RX 49,152 B。四组独立 AXIS 帧。本地组内 `j=0..5`、`m=0..1`、`r,c=0..15` 对应输出字节偏移 `1024*(2*j+m)+4*(16*r+c)`，投影完整矩阵偏移 `4*((16*m+r)*192+16*(6*group+j)+c)`。生成器从同一固定表写入 JSON 和 SV package，离线验证器独立推导长度及结果顺序。

## M7 本地接口与所有权

M7 在计算时钟域接收 `group_valid`/`group_ready`、可信 `group_selector`/`group_generation` 和 AXIS 输入。先校验四个组头 beat。单 B bank 接收完整 panel 后发出 `tile_valid`/`tile_ready` 及 `(tile_m,tile_n,tile_k,tile_za)`，其中 M 和 N 为 tile 索引。每个 K 通过 `mac_valid`/`mac_ready` 发出 `(mac_q,mac_a,mac_b)`，两路各 16 个 8-bit lane。同步 RAM 应答受 ready/valid 约束，停顿时向量与索引保持稳定。A 的 16 个 64-bit 行 bank 每行物理深度 608（两个 OUT panel 的深度各 304）。B 用两个深度 2432 的 64-bit half-vector bank，每拍合并 16 个权重。

每个 B panel 必须等两个 tile 的全部向量交接和输出退休后才能覆盖。`tile_retire` 由结果消费者在该 tile 完整接收后给出。组本地完成时 `group_done` 保持到可信 `group_ack`。未来 M6/M5 集成应在 MM2S、S2MM 和 M6 组成功并核对长度/guard 后才发 ACK。组 1 只可紧随已获 ACK 的组 0，且 projection、generation、K、Za 与冻结模型/权重身份完全匹配。组 1 消耗这次复用授权。取消、错误、复位或作业结束立即使 A/B 授权失效。RAM 内容无需清零。故障立即锁存，优先于同拍取消。故障或取消后，M7 保持输入 TREADY，接收并丢弃未停的 AXIS 数据，无 RAM 写入、计算推进或成功 ACK。可信所有者确认 DMA 已停并隔离旧事务后才可复位重新开放请求。故障保持到域复位，未退休向量应答不能复活缓存。HAL 重排使用私有结果，最终发布仍要求两组均成功；当前离线 feeder 验收只覆盖本地 seam。

## 选型和后续门

两组六 N 复用既有 12-tile RX 大小。单组 OUT 需要 544,800 B，超过 BTT19 上限。5/7 分组把 OUT 最长组减至 272,416 B，但引入不对称 RX 和退休数，流量与串行下界都相同。单 B 串行方案理想下界为 159,760 拍（86,032 输入 beat 加 73,728 有效 K 拍），即 1.59760 ms，最高有效 MAC 利用率 46.15%。该下界未计 K 分片 drain、结果和空闲。双 B 可重叠后续 panel 装载，代价为另外 38,912 B OUT 存储。K-slice ping-pong 还须保存两个独立的 16×16 INT32 部分和。两种重叠方案在 V05-06a HP0 实测和整机 BRAM、100 MHz 路由证据后决定。

