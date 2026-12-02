# T5 W8 A panel 缓存交接

计划 v1.0 `991af3d7bc8865ea46f7a1d227a4ef09f8a557be` §10，blob `d16cc80c7d20c565d41d3bc00698d5eaa04b64f8`。T3 上游 `7bb6136512ad5eab55f2d5e1f4cc0ed5b0467b57`，冻结 T5 合同 `20590b2`，联合 RTL 快照 `718c65477f1d5e1896d61a6733ed1232a93ac182`。开启 `T5_PANEL_CACHE=1` 的 W8 16×16 独立实验 profile，`deployable=false`。M6 ABI/BUILD/CONFIG 为 0x80000002/0xF6050001/0xF6050301。旧版控制和 T3 默认开关仍按原配置运行。

M3 生成固定表、选择命令、双词世代寄存器地址和候选包。生产生成逻辑从已冻结的 W8 schedule 移除 HIT 中的 A 段，独立判据按录制激活与缓存模型重建 INT64，全 48 个 work 的缓存命令、包和结果一致。4 次 FILL、44 次 HIT，实际收发分别 1,278,336 B 和 49,152 B。相对 T3 少传 1,081,344 B。

M6 原子提交完整 64 位 job generation，M7 保持 FILL 的待发布状态，直到匹配 tag 的 M6 正常退休。M6 发现错响应立即撤销提交绑定和禁止成功退休，STOPPING 将失效通知传入 M7，避免响应派生错误绕回响应 valid 的组合环。ABORT 与 LO 重绑定在提交边沿使缓存无效。M7 本地 fault/cancel 不等退休才撤销。M6 定向覆盖半对、全零、忙写、部分写、不同高 32 位、正常退休、错 tag、idle ABORT；旧控制回归通过。

| 48 work | T3 同精度 request→response | T5 request→response | T5 M6 寄存器窗口 |
|---|---:|---:|---:|
| 稳态 | 330,624 拍 | 195,504 拍 | 195,696 拍 |
| 源/汇背压 | 400,510 拍 | 244,511 拍 | 244,703 拍 |

T5 联合仿真核对每个 AXIS 数据字、TKEEP/TLAST、输出长度、工作 tag、M6 状态和真实输入计数。两个 M6 窗口按 100 MHz 折算为 1.95696 ms、2.44703 ms，模型达到 3.0 ms 工程目标。该边界不含实板 DDR、M5、ORT 或语音链路。

Vivado 2025.2、XC7Z020-2、100 MHz 约束的 feeder OOC 综合为 1,120 LUT、602 FF、18 RAMB36E1。16 块用于 A 行存储，2 块用于 B 双页；保留 176 LUTRAM 在 reader。与 T3 feeder 的 1,701 LUT、1,298 FF、2 RAMB36E1 同口径比较。

| 门 | 状态 |
|---|---|
| HOST | PASS，固定 M3 包和独立 INT64/身份账本 |
| RTL | PASS，联合 48 work 稳态/背压及独立故障/命中边沿 |
| SYNTH | PASS，16 行独立 BRAM 与 B 双页实图 |
| ROUTE | NOT_RUN，尚无包含 DMA 的 T8 系统布线 |
| BOARD / PERF | BLOCKED，开发板目标未枚举，仍需 ARM32 M5/HAL 绑定上线并与 T0b 配对 |
| QUALITY | N/A，同精度 W8 |

PS 端现有 Linux 投影 executor 与 HAL 仍按旧版 profile 装载；T5 新 ABI 的构建/DT、可信 job generation 写入和真实 DMA 绑定仍待整合。当前联合仿真由 TB 通过同一 AXI-Lite 接口编程 M6，未代替 ARM32 执行。累积周期及硬件合成不足以证明最终发布或系统加速。

[冻结合同](contract.md) · [M3 比较](raw/m3-comparison.log) · [M6 定向](raw/m6/simulation.log) · [稳态联合](raw/xsim-steady/sim.log) · [压力联合](raw/xsim-stress/sim.log) · [内存映射](raw/feeder-synth/utilization_hier.rpt)


联合负例验证冷 HIT 在接收前报错、错 Za 只统计 8 B PARAM、禁止输出、复位后相同低 32 位但新高 32 位 G 的 FILL→HIT 正确。T5 默认关闭时，48 work T3 回归精确复现 330,624 拍。[联合负例](raw/m6-edge/sim.log) · [T3 回归](raw/t3-regression/simulation.log)


独立 feeder 验证确认 FILL 等待匹配退休，错误 tag 不发布、空闲失效和 reset 清除、错 Za 仅消费 PARAM。四次 K640 的完整 lane 跟踪核对 2,560 个 MAC 向量及 81,920 个 A/B 字节。 [独立证据](m7-cache-edges-20261129T/report.md)
