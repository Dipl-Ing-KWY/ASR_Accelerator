# T4 紧凑 W4 双投影候选合同

**冻结状态为 APPROVED_FOR_IMPLEMENTATION，部署标志为 `deployable=false`。** 本合同适用于计划 `991af3d7` 第 9 节、T3 集成基线 `7bb61365`、独立判据提交 `9bb2bc3`。计划 blob 为 `d16cc80c7d20c565d41d3bc00698d5eaa04b64f8`。单 work、按表提交、M5 独占 DMA、M6 本地执行以及 M7/M8 的握手和恢复适用 ADR-008、ADR-016、M00-TM-007。[公共接口](../../../docs/spec/00_INTERFACE_CONTRACT.md) · [双缓冲合同](../../../docs/spec/implementation/M7_8X8_OVERLAP_CANDIDATE.md) · [W4 算术合同](../../../docs/spec/implementation/M8_W4A8_BROADCAST_CANDIDATE.md)

## 配置与版本

- M3 显式选择 `navigator-xc7z020-16x32-w4-compact-v1`、`layout_version=3`。M6 的可读常量为 `BUILD_ID=0xF6000014` 和 `CONFIG_ID=0xF6000314`。现有 IP_ID、寄存器 ABI 和投影编号继续适用。构建时从此 profile 选择紧凑格式，PARAM 的保留位恒零。标准 W8 的默认选择沿用原配置。M5 将实际 IP/ABI/build/config 与候选 manifest、work 表绑定后才允许启动。错版、错几何、非法 work 或长度不符在提交前拒绝。
- 实验顶层经 M7 串接至 M8，使用 16 行、32 列、K64、总 K 上限 4096、32 位累加，12 行配对 DSP、4 行 LUT。`OVERLAP_LOAD=1`、`MAC_PIPELINE=1`、`BROADCAST_OPERANDS=1`、`WEIGHT_MODE=2`、`W4_EXTRA_PIPELINE=1`、`W4_TILE_PIPELINE=1`。保留全 tag/slice/q 与有效列 W4 字节检查、D3 提交及每拍一个合法向量。M7 的 A/B MAC 端口为 128/256 位，最低字节为 lane 0。核与 AXIS/M6 同域，候选整合目标 100 MHz。
- M3 同一源生成 PS、RTL 和验证常量、表与 manifest。记录模型、激活、列量化尺度与权重、schedule/work 表、包和 Golden、生成器及其输出、profile 及 RTL 快照 SHA-256。M6 控制 ROM 和 CONFIG_ID、M7 的布局选择、M8 参数及 M5 的传输长度须与同一个表版本匹配。验证方从源模型、布局与 INT64 独立推导期望值。

M3 采用独立 opt-in 生成器，保留 W8 bundle 已绑定的生成器文件及哈希。允许复用其现有函数。重新计算每个紧凑段的 dtype、物理占用、包内偏移、对齐后的 staging 槽及容量，保留原有有效维度、copy plan 和 AXIS 末拍掩码语义。生产生成器生成的 C/SV 布局常量按现有 C 前缀和 SV package 约定对齐。两侧提供相同的 TILE_M/N/K、AXIS_BYTES、布局版本/紧凑开关、PARAM 字节数、A/B 每片字节与 beat 数、每 q 的 B 字节与 beat 数、nibble 位数/低偶列顺序及 DEPLOYABLE。M6 的对应生成产物提供 BUILD_ID、CONFIG_ID 和表内最大 TX/RX。profile 和生成 manifest 同时绑定 BTT 位宽及上列 M8/overlap 开关，集成展开值须能逐项核对。

## 一个 work 的线上格式

每个 work 恰好一个 64-bit 输入 AXIS packet，握手在时钟上升沿，最低 byte lane 对应最低地址。每个输入 beat 的 `TKEEP=8'hff`。首拍为 PARAM，字节 0 为本 work 的无符号 Za，字节 1～7 为零。随后按 slice_id 升序发送 A、B 各一段。令 `s=ceil(K/64)`，每个片占 2048 B，包括尾片。仅末片最后一个 B beat 带 TLAST。

| 段 | 每片字节 / beat | 片内布局 |
| --- | --- | --- |
| A | 1024 / 128 | 从 A 段首计，字节 `64*r+q` 保存无符号 A[r,k0+q]，r=0..15，q=0..63。 |
| B | 1024 / 128 | 从 B 段首计，字节 `16*q+(c>>1)` 保存相邻两列。偶列位于 bits[3:0]，奇列位于 bits[7:4]。每个 q 连续两个 64-bit beat，先列 0..15，再列 16..31。 |

令 `kv=min(64,K-k0)`。M3 将无效行及 q≥kv 的 A 填 Za，无效列及 q≥kv 的 B 填零。奇数有效列的最后一列取其字节低半，高半填零。所有 16 个 nibble 码点均可表示合法 W4，包括 0x8 的 −8。M7 按二补码符号扩展到每列 8 位，有效 q 仅发 0..kv−1，无效行/列的 MAC lane 输出零。M7 依据 extent 屏蔽 padding，忽略 padding 数据值；生成器需满足上述规范填充。每个有效结果为 `sum((uint8(A)-Za)*int4(B))`，Zb=0、无 bias。M3 按既有 W4 合同使用每列尺度，更新下游对应反量化尺度并绑定模型身份。

行掩码为 16 位，列掩码为 32 位，各位按 `r<m_valid` 和 `c<n_valid` 确定。满宽列掩码是 0xffffffff，跨过第 15/16 列及第 31 列均需验证。无效 PE 禁止累加，M8 只枚举有效坐标。输出只发送有效的 `m_valid*n_valid` 个有符号 INT32，按行优先紧凑排列，小端。每个 AXIS beat 的低字先出，只有末 beat 带 TLAST。偶数总字数或非末拍的 TKEEP 为 0xff，奇数总字数的末拍为 0x0f，高字填零。结果存储地址覆盖 0..511，字计数能表示 512（至少 10 位），字节计数能表示 2048（至少 12 位）。

## 固定表与传输上限

OUT 和 FFN3 的 block_id 分别为 1 和 2，shape_id 均为 1。两者 M=32、N=192。每节点 12 个 work，先 m0=0、16，各 m0 下 n0=0、32、64、96、128、160，按此顺序从 work_id=0 编至 11。MM2S 长度为 `8+2048*s`，S2MM 长度为 `4*m_valid*n_valid`。

| 节点 | K / 片数 | 每 work TX / RX | work 数 |
| --- | --- | --- | --- |
| OUT | 2432 / 38 | 77,832 / 2,048 B | 12 |
| FFN3 | 640 / 10 | 20,488 / 2,048 B | 12 |

总 TX 为 1,179,840 B，总 RX 为 49,152 B。M5 采用 64-bit Simple DMA、17-bit BTT，单包上限 131,071 B，M3 生成时及 M5 提交时检查实际长度。对于 K=4033..4096，单包需要 131,080 B，超过该配置能力。4096 的 M8 算术上限仍适用于独立核验证。

## 所有权与异常边沿

1. M7 独立维护填充和计算的 slice_id、remaining K。片映射到 slice_id[0]，两 bank 原始容量合计 4096 B。只允许首个 A 合法写取得 FREE，末 B 合法写将 FILL 置 READY，tile_req 握手将 READY 置 COMPUTE，匹配 tag/slice_id/last_k 的 slice_rsp 握手释放。释放后下一边沿才可写回该 bank。两 bank 占满时对第三片背压。末片响应须等所有有效结果写提交。
2. 正常逻辑只按握手推进。输入 keep、TLAST 或 PARAM 保留位错误的握手锁存输入故障，错误 beat 的两个 RAM 写使能均为零，并在该边沿抑制正常 tile/MAC/slice 响应。错误响应与合法输入同拍时计入实际外部握手，抑制两路 RAM 写与成功推进。丢失、重复 beat 造成长度或 TLAST 错位时按对应边界检查处理。无 TLAST 且上游停发由期限/取消收敛。等长数据替换缺乏包内校验字段，验证须由已知输入/结果逐项比较发现。
3. 边沿顺序为 reset、已观测错误、cancel、成功、正常推进。接到 cancel 的内部通道撤销 pending valid，停止新计算、RAM 写与新读，bank 所有权失效。外部输入从取消边沿起握手丢弃，AXIS 输出已呈现 beat 保持至握手或协调复位。已发同步读返回后丢弃。M7 保持 STOP 至协调复位，已有 sticky fault 保持；只有 reader/FIFO、M8、store、输出承诺全部清空才可报告整体 quiescent。恢复后用新 tag 从 PARAM 重新接单。M5 另行确认 DMA 停止才复用缓冲区。
4. 正常末片结果写完并消费其匹配响应后才启动 AXIS TX。输出末 beat 实际握手、物理字节数核对和成功响应消费后才可退休。错误/取消的 work 不能发布成功结果。

## 验收门

- **字节与算术。** M3 生产生成器与独立 oracle 比较全部 24 个 work 的 TX/RX SHA-256、逐 work 包、坐标与各有效 INT32。对固定捕获，连续 TX 的 SHA-256 为 `5ac0154171ae112679e74d5bbb983e8389c402ac433d29d8523b1256a7b93fc7`，连续 RX 为 `8951491d2d7bed6009382d3082fce97266b096d65c0d5dc55e4c70251f4aeb26`。[独立账本](raw/ledger.json)
- **RTL 与完整核。** 验证全部 24 个 work，采样实际 AXIS 与逐 K MAC，比较 M6 身份、长度、输出与结果坐标。定向覆盖 K=1/63/64/65、奇数有效列、首末 nibble 和 −8/+7、屏蔽区域毒化、奇数输出末 keep、源汇背压、错误 keep/TLAST/PARAM、响应/输入同拍故障、已发读/已承诺输出时取消、协调复位后立即重启。覆盖错误身份/配置/表拒绝及 W8 默认配置的回归。源表、包生成器、RTL 或检查器变动后绑定新快照重跑。
- **部署。** 主机与 RTL 整数通过仅关闭各自验收项。完整 100 MHz 同版本 route、匹配部署包/板测与 T0b 配对系统数据归 T8。流式识别质量按运行前冻结的多语料、转录归一化和相对 W8 CER 允许退化验收。当前阈值 TBD，W4 质量及部署门 BLOCKED。跨精度对照单列结果。
