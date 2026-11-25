# P2-004 有限采集 CDC 结构复核

快照故障位先锁存到 AXIS 时钟域，再参与故障和完成逻辑。停止请求和 FIFO 写端就绪分别在发送时钟域寄存，再进入各自的两级同步器。AXIS 同域的 ABORT 仍与当拍握手并行，已经发生的传输计入样本、TLAST 和 CRC。[规格](../../../docs/spec/implementation/M1_M5_P2_004_MIC_BOARD.md) · [输入与证据哈希](manifest.json)

三组不同采样和 AXIS 时钟比例及初始相位的独立 Icarus 回归通过。Vivado XPM 主用例通过，涵盖末拍并发中止、故障快照稳定、采样钟停止和恢复后的双域复位，以及背压下的数据保留。[独立回归](raw/functional-results.json) · [真实 XPM 库仿真](raw/xsim.stdout.log)

独立综合复查中，首次报告的 10 个 `CDC-1` 和 2 个 `CDC-10` 临界告警均已消除。当前报告保留 1 个 Gray 计数跨域 `CDC-6` 和 355 个稳定数据握手相关 `CDC-15`。完整板级设计需对 Gray 与稳定数据总线施加有界路径约束，并在布线后核对。综合工具写出 DCP 后返回 Windows `-1073741819`，已保留输出和日志。[原始 CDC](raw/cdc.rpt) · [综合日志](raw/ooc-vivado.log) · [首次检查](../20261124-mic-finite-datapath/summary.md)
