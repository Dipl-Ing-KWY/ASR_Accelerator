# P2-001 ES8388 ADC 与 PL 接收探测

本次执行关联 M1.S01–S06、M01-IF-001/002、M01-TM-004 和 T-AUDIO-02/03 的短样本子项。板上 bitstream 独立运行，`deployable=false`。控制经 E18/F17 `IIC1` 开漏送往 7-bit 地址 `0x10`。E19 输出 MCLK。M18、L20 与 M17 分别接收 Codec 的 BCLK、ADC LRCK 与 ADC DATA。底板资料将 MIC 的差分输入接到 LIN1/RIN1。使用左时隙、有符号 24-bit I²S、32 BCLK 边沿每时隙，DAC 模拟输出断电并静音。[V3.9 底板资料核对](../20261117-board-docs/summary.md) · [复跑入口](../../../docs/verification/PL_BOARD_SMOKE.md)

`R08=0x84` 选择 Codec master 和 MCLK/4 BCLK，`R0C=0x00` 选择 24-bit I²S 与各自的左右 ADC，`R0D=R18=0x02` 选择单速 256fs。MCLK 由 Clocking Wizard 请求 12.288 MHz，生成的 MMCM 分频为 `50 MHz × 61 / (3 × 82.75)`，约 12.286 MHz。该时钟值来自构建配置。M18 是普通 I/O，BCLK 使用独立 IBUF→BUFG 路径，约束作用于该单一路径。[Everest 数据手册](https://media.digikey.com/pdf/Data%20Sheets/ITW%20Chemtronics/ES8388.pdf) · [Everest 录音配置指南](https://manualzz.com/doc/28151307/everest-es-8388-audio-codec-user-guide)

Vivado 2025.2 的独立 XPM BFM 核对 18 个寄存器写序列、I²C NACK 后 STOP、实际 100 ms 等待、256 个样本及复位后重新采集。正例执行两次，NACK 负例一次，均符合预期。`xvlog`、`xelab` 和 `xsim` 退出码 0。[独立仿真](raw/xsim.log)

首轮 bitstream 构建和烧入易失 PL 均成功。实板第一次运行超时，`done=1`、`pass=0`、`signature=E5000000`、样本数 0，JTAG 复跑入口退出 1。这次构建只可见总超时，尚无法判明停在配置、时钟还是接收。布线后 setup WNS 为 +14.658 ns，hold WHS 为 +0.117 ns。此 run 保留对应源码、时序和原始日志。[构建](raw/build.log) · [JTAG 原始结果](raw/jtag.log) · [布线后时序](raw/timing_summary.rpt)

修订版增加分段诊断和配置完成后释放接收复位，改用 ADC 作为共享 LRCK 源，实板复测三轮通过。[复测结果](../20261121-es8388-adc-diagnostics/summary.md)
