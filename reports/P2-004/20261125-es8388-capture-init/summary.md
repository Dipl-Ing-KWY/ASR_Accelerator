# P2-004 ES8388 初始化单体验证

提取了有限录音所需的独立 Codec 初始化模块。I²C 验证从 SCL/SDA 解码实际传输，逐笔核对地址、寄存器、值和 STOP。18 笔写入与 54 次 ACK 全部通过，初始化成功后按参数等待稳定期才发布 `ready`。板测试默认稳定期为 50 MHz 的 5,000,000 个周期，仿真采用缩短参数来检查精确边沿。[独立功能回归](raw/functional-results.json) · [有限录音合同](../../../docs/spec/implementation/M1_M5_P2_004_MIC_BOARD.md)

负向用例覆盖 54 个 NACK 位置、SDA/SCL 初始占线、有限时钟拉伸、SCL 和 STOP 超时、各阶段复位重试及超时同拍优先级。首错保持通过。XC7Z020 独立综合完成，50 MHz 约束下综合报告 WNS `+14.876 ns`、WHS `+0.157 ns`。[综合](raw/ooc-vivado.log) · [时序报告](raw/timing.rpt) · [输入和证据哈希](manifest.json)

实际板卡还需验证本版本的 Codec 初始化、MCLK/ADC 启动与录音控制交接。
