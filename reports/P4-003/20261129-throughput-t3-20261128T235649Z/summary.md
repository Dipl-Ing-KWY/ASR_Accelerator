# T3 W8 16×16 双缓冲交付

计划 v1.0 `991af3d7bc8865ea46f7a1d227a4ef09f8a557be` §8，blob `d16cc80c7d20c565d41d3bc00698d5eaa04b64f8`。串行基线为 `f31900ec87253cde0116c096d45abaf54305257a`。候选 RTL 冻结于 `927a8d6c312ab011eb4299528fc6da2a899d98dc`。运行清单固定源码、生成常量与输入哈希。候选通过 `OVERLAP_LOAD=1` 显式选择，串行仍是默认值，profile 为 `deployable=false`。

实现角色维护双缓冲 feeder。集成角色在 `m7_projection_work` 贯穿实际形状与选择参数。独立验证角色用规格派生状态转换、独立 A/B 期望和故障时序，覆盖双 bank、第三片等待、响应释放后一拍才可写、错误响应与 RX 同拍、在途 RAM 取消和复位重试。完整回放使用 T0a 从冻结 ONNX 和激活独立生成的 INT64 结果，逐 beat 比对输出、字节顺序、TKEEP/TLAST、背压稳定、work tag、预期实际长度和干净退休。旧串行 RTL 仅供周期 A/B。

| 48 work 窗口 | 串行 | 双缓冲 | 减少 | 装载与 MAC 同拍 |
|---|---:|---:|---:|---:|
| 稳态 | 438,816 拍 | 330,624 拍 | 24.66% | 70,656 拍 |
| 源/汇背压 | 508,534 拍 | 400,510 拍 | 21.24% | 61,200 拍 |

四组保持 TX 2,359,680 B、RX 49,152 B、18,874,368 MACs 相同。统计从 work request 到 response 消费，排除 work 之间的 TB 空闲。按 100 MHz 折算后，稳态分别为 4.38816 ms 和 3.30624 ms。实际 100 MHz 时钟闭合、完整 ioctl 和 ASR 窗口分别在系统门测量。

Vivado 2025.2、`xc7z020clg400-2`、10 ns 的 feeder OOC 综合映射出 1,701 LUT、1,298 FF、2 RAMB36E1、0 DSP。两个 K64 slice 的逻辑载荷共 4 KiB。宽并行 A 路径含分布式存储：storage 704 LUTRAM，reader 176 LUTRAM。两个 RAMB36E1 位于 B 分组，物理报告按实际端口映射留档。

| 门 | 状态 |
|---|---|
| HOST | PASS，T0a 独立字节和 INT64 基准一致 |
| RTL | PASS，48 work × 稳态/背压，另有独立负向边沿和恢复测试 |
| SYNTH | PASS，feeder RAM 映射确认 |
| ROUTE | NOT_RUN，完整 M6/M7/M8/DMA 系统归 T8 |
| BOARD | BLOCKED，T0b 无可枚举 JTAG FPGA |
| PERF / QUALITY | PERF BLOCKED，需 T0b 配对。W8 同精度 QUALITY N/A |

[独立定向验证](focused-fixed/report.md) · [修正前失败](focused-report.md) · [回放账本](raw/full-work-ledger.json) · [综合资源](raw/ram/utilization_hier.rpt) · [RAM 原语表](raw/ram/ram_cells.txt)

实际命令、工作目录、退出码与 stdout 按模式存于 `raw/{serial,overlap}-{steady,stressed}/`，RAM 综合存于 `raw/ram/`。以 `scripts/verification/run_t3_xsim.ps1` 配合 T0a ledger、冻结 16×16 包和基线或候选源码复跑。定向负例确认早期 bank 1 写地址扩大产生未写入，修改后的独立测试和四组完整回放均通过。8×8 兼容性补验记录在下节。

本任务达到 §8 主机和 RTL 退出条件，允许 T5 起草并评审缓存合同。T3 可用基线为本 worktree 的 opt-in 候选。保留串行路径，板端与部署继续保持待验。
## 8×8 兼容性补验

现有 Icarus runner 已通过双缓冲、默认串行及 M6 AXI-Lite/board bridge 仿真。双缓冲/串行均回放代表性 OUT 和 FFN3 以及 K=1/63/64/65/4096、部分有效 tile 和恢复。board bridge 仿真覆盖 aborted beat 排空、ABORT 与读响应同拍、错包及无效 work。三组的源和输入哈希、命令及结果见 [双缓冲](raw/regression-8x8/overlap/manifest.json) · [串行](raw/regression-8x8/serial/manifest.json) · [M6 联合](raw/regression-8x8/m6/manifest.json)。
