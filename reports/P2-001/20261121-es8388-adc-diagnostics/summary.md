# P2-001 ES8388 ADC 到 PL 接收实板复测

2026-11-21，领航者 XC7Z020、Vivado 2025.2，`deployable=false`。JTAG 临时装载 PL bitstream。三轮均从清零状态启动，并从 ES8388 ADC 接收 256 个 PCM 样本。板上监视器验证 18 次寄存器写的 I²C 应答、I²S 接收与符号扩展、每 64 样本一个 AXIS `TLAST`、`TKEEP=F`、快照无掉样和至少两个不同样本。每轮签名为 `4D314144`。[JTAG 原始日志](raw/jtag.log) · [命令、退出码和构建哈希](manifest.json)

| 轮次 | PCM 样本数 | 首样本，PCM32 hex | 末样本，PCM32 hex | 诊断字 |
|---|---:|---|---|---|
| 1 | 256 | `00000B95` | `00000633` | `BFD8B800` |
| 2 | 256 | `00000637` | `00000662` | `BFD8B800` |
| 3 | 256 | `000005A8` | `0000061E` | `BFD8B800` |

诊断字表明 I²C 配置完成、无 NACK、稳定等待结束，检测到 BCLK、LRCK 及 ADCDAT 的转换，I²C 完成写序号 17 后总线为高，采集状态为 RUNNING。上板复测把共享 LRCK 源设为 ADC（`R2B=0xC0`），并将接收器保持复位至寄存器写完和 100 ms 等待结束。首轮的 `R2B=0x80` 配置收到 0 个样本并超时。[首轮记录](../20261121-es8388-adc/summary.md) · [Everest 数据手册，寄存器 43](https://media.digikey.com/pdf/Data%20Sheets/ITW%20Chemtronics/ES8388.pdf)

独立 XSim/XPM 验证覆盖迟到或缺失 BCLK、I²C NACK 后 STOP、正常接收及复位恢复。Vivado 实现 setup WNS 为 +14.021 ns，hold WHS 为 +0.114 ns。资源含 VIO 与测试逻辑，共 1,404 LUT、2,487 FF、1 BRAM Tile。M18 的 BCLK 使用专门约束的普通引脚至 BUFG 路径，相关检查见 DRC。[独立仿真](raw/xsim.log) · [布线后时序](raw/timing_summary.rpt) · [CDC](raw/cdc.rpt) · [DRC](raw/drc.rpt)

本次通过 T-AUDIO-02/03 的 Codec 与 PL 短样本子项。P2-004 的已知声源响应、采样率实测、长录音、DMA→DDR→WAV 及 ARM 前处理仍待验。[复跑入口](../../../docs/verification/PL_BOARD_SMOKE.md)
