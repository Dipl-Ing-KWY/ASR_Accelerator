# P2-002 合成 I²S 接收链路板上自检

2026-11-21，领航者 XC7Z020，Vivado 2025.2，`deployable=false`。板载 50 MHz 时钟经 8 分频产生 6.25 MHz 的板内 I²S 采样时钟。接入项目 `audio_capture_top` 的 I²S 接收器、XPM 异步 FIFO、采集生命周期、AXIS 分包器和状态快照。JTAG 每轮读回 `done=1`、`pass=1` 和签名 `4D315041`，复位后合计 **3/3 PASS**。[JTAG 日志](raw/jtag.log) · [清单](manifest.json)

合成输入选择左声道，16 BCLK 边沿每 slot、8-bit 有符号有效位、MSB 延迟一拍，右声道使用不同的固定字。自检核对首个样本 `−128`、接下来样本的增量与交替符号、每个 PCM32 的 `TKEEP=F`、每四个样本的 `TLAST` 和源域快照 `drop_count=0`。软件仿真用独立 TB 验证两次完成和状态保持，每轮用时 4,724 个系统时钟周期。覆盖 M1.S02–S06 与 T-AUDIO-01/03/04 的主链子项。[XSim 日志](raw/xsim.log) · [板测入口](../../../docs/verification/PL_BOARD_SMOKE.md)

实现包含 VIO 和自检电路，实际占 905 LUT、1,684 FF 和 1 BRAM Tile。布线报告确认 6.25 MHz 的派生时钟，setup WNS 为 +14.938 ns，hold WHS 为 +0.053 ns。首版 XDC 中的一条 Tcl `if` 被 Vivado 忽略，修订后的 XDC 将派生时钟约束直接作用于同一个分频器 Q 引脚。最终 bitstream 依据此报告所存原始 XDC 生成。[时序](raw/timing_summary.rpt) · [CDC](raw/cdc.rpt) · [实现资源](raw/utilization.rpt) · [实际构建 XDC](raw/audio_board_smoke.xdc)

此自检的 I²S 源在 FPGA 内部。ES8388、外部声源或 MIC、模拟质量及 Linux DMA 缓冲区均有各自的实板验收项。
