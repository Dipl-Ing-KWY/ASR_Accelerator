# P4-004 Navigator 投影核心离线验收

2026-11-25 · `deployable=false` · 代表性 M6/M7/M8 联合 RTL 仿真通过

AXI-Lite 配置和 IRQ 经真实 M6 控制，M7 消费固定工作包并驱动 8×8 M8，S2MM AXIS 字节与 P1-006 Golden 一致。离线 M6 配置从 P1-006 验证过的工作表生成。技术复核逐项核对 192 条记录的选择、坐标、尺寸及长度。[集成规格](../../../docs/spec/implementation/M6_P4_004_PROJECTION_CORE.md)

| 检查 | 结果 | 证据 |
|---|---|---|
| 真实双投影 | 两条工作依次通过，核对 128 个 INT32、实际输入及输出长度、末拍背压、DONE、IRQ 和 W1C | [联合仿真](final-rtl/simulation.log) |
| 错包、中止与复位 | 坏 TLAST、非法固定工作选择、已呈现输出排空、ABORT 与 RAM 返回同拍、清除 IRQ 后拒绝未复位 START，以及协调复位后首工作均通过 | [联合仿真](final-rtl/simulation.log) |
| 兼容性回归 | P3-003 控制、P3-004 合成 AXIS 探针及通用 M8 仿真通过。M6 额外核对计数恰达上限、越过上限和禁用握手计数 | [M6 检查](m6-accepted/results.json) · [探针检查](stub-final/results.json) · [M8 检查](m8-regression/manifest.json) |
| 独立展开 | Slang 9.1.0 展开 0 错误。详细宽度与符号警告保留在日志 | [Slang 日志](slang.log) |
| 证据一致性 | 逐条核对 192 条生成记录，检查用到的输入、生成产物 SHA-256 及文档链接 | [核对日志](evidence-check.log) |

复跑 `python scripts/verification/run_m7_projection_feed.py --joint-control --output-dir <新目录>`。无 Git 元数据，所有运行命令、生成配置和 SHA-256 见[联合仿真清单](final-rtl/manifest.json)。代表性仿真覆盖 T-CTRL-01/02/03、T-DATA-01/02、T-COMPUTE-01 与 T-INTEG-01 的对应子项。其余组合用例、BD 中 GP/HP 与 AXI DMA、系统级时序和实板验收待完成。
