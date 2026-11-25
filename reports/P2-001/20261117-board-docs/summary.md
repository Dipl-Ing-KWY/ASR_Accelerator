# 领航者音频硬件资料核对

2026-11-17。P2-001 资料检查，关联 M1.S01、M01-IF-001、M01-IF-002、T-ARCH-01、T-AUDIO-02。实物核对与录音待完成，用户确认开发板当前无法访问。

| 对象 | 资料结论 | 仍需验证 |
|---|---|---|
| 底板 | V3.9 原理图第 2 页的 U10 为 ES8388。板载 MIC1 的 `MIC_P/MIC_N` 分别进入 `LIN1/RIN1`；线输入进入 `LIN2/RIN2`。 | 手头实物修订号、ADC 的差分选择、有效数字声道、增益和实际录音。 |
| 采集引脚 | 原理图第 5 页和原厂 XDC 一致。`AUD_ADCDAT` M17、`AUD_ADCLRC` L20、`AUD_BCLK` M18、`AUD_MCLK` E19，XDC 均为 LVCMOS33。`AUD_DACLRC` 在原理图上还引至 G18，采集应查 L20 的 ADC 时钟。 | 板上时钟方向、实际频率、采样沿、slot 边沿数和有效位数。引脚表将 LRC/BCLK/MCLK 列作 PL 输出，实际主从配置按匹配 BSP 与实测核对。 |
| 控制总线 | 原理图将 `IIC1_SCL/SDA` 接到 U10 的 CCLK/CDATA，并在第 5 页映射到 E18/F17。CE 接地。按器件资料推导 7 位地址候选为 `0x10`，对应线上的写地址字节 `0x20`。 | Linux 驱动或 PS EMIO 的控制归属、芯片应答、实际使用的 Codec 配置与可读回项。 |
| 资料与目标环境 | 源码目录有说明及未完成的 Linux C 下载文件。当前项目没有目标板 DMA 设备树、Audio SG 驱动或已启动的目标 Linux 连接信息。 | 找到对应实物的完整 BSP 和设计源，接入 M5 SG 服务后测量。 |

原始文档来自用户提供的 `C:\Users\weiyi\OneDrive\文档\fpga_资料\znyq7020`。读取时通过渲染确认了原理图接线，并核对原厂 IO 表及 XDC。器件说明使用 Everest 署名的原始资料。 [ES8388 数据手册](https://media.digikey.com/pdf/Data%20Sheets/ITW%20Chemtronics/ES8388.pdf) · [Everest ES8388 用户手册](https://manualzz.com/doc/28151307/everest-es-8388-audio-codec-user-guide)

| 文件 | SHA-256 |
|---|---|
| `领航者ZYNQ底板原理图_V3.9.pdf` | `ec8b68eeb07e0743e6c60528444f6aeb457dc60e897ddf9eb86d5a56c1ab6a69` |
| `NAVIGATOR_ZYNQ_IO.xdc` | `80438a533021b8bff2f904e454384e179db1e20aa0384093659d703949b20452` |

资料子项已记录。TBD-03 的运行配置、T-AUDIO-02 的真实录音和 G1 的板级证据继续待完成。
