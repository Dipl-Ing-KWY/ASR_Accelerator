# 领航者 XC7Z020 的 JTAG PL 自检

这些验证使用领航者 U18 的板载 50 MHz 时钟和 Vivado Hardware Manager。仅加载易失的 PL 配置，可在 ARM32 Linux 启动前执行。`deployable=false`。每个验证构建独立 VIO bitstream，输出 `.bit`、`.ltx`、实现时序、资源与 DRC 报告。按顺序使用 JTAG，每次加载会替换前一次的 PL 配置。[板卡连接](../../reports/P1-003/20261121-board-link/summary.md)

| 选择项 | 输入与判据 | 需求范围 |
|---|---|---|
| `m8` | 固定 4×4 矩阵，两片 K。核对 16 个累加值、分片和响应，签名 `4D385041` | T-COMPUTE-01/02/03 的原型板上子项 |
| `m8_w4_clock` | 16×32 双路 W4A8，12 行 DSP，K 分片 2+1。比较 512 个累加值、坐标、分片和响应，签名 `4D385734` | T-COMPUTE-01/02/03 的 W4A8 频率自测 |
| `audio` | 板内合成 I²S，8 位、16 BCLK 边沿每 slot、MSB 延迟一拍、选左声道。核对 16 个 AXIS 样本的值、符号、每 4 样本 TLAST 和零掉样快照，签名 `4D315041` | T-AUDIO-01/03/04 的合成数字子项 |
| `es8388` | ES8388 ADC 串行输入，24 位、32 BCLK 边沿每 slot、MSB 延迟一拍、选左声道。要求 18 个 I²C 写事务收到 ACK，收到至少 256 个 PCM 样本及零掉样快照，并看到至少两个不同样本，签名 `4D314144` | T-AUDIO-02/03 的 Codec 与实时 PL 接收子项 |

在项目根目录运行。构建目录须为新建路径。用 `m8`、`m8_w4_clock`、`audio` 或 `es8388` 替换 `$test`，对应成套的 `.bit` 与 `.ltx` 切勿混用。

```powershell
$test = 'm8'
$out = "build/${test}_board_smoke_replay"
vivado -mode batch -source "scripts/build/build_${test}_board_smoke.tcl" -notrace -tclargs $out
if ($LASTEXITCODE -ne 0) { throw 'board smoke build failed' }
vivado -mode batch -source scripts/verification/probe_board_smoke.tcl -notrace -tclargs $test $out
```

探测器要求唯一本机 Digilent 目标及 `xc7z020`，复位和运行三次。每次都检查读取状态与签名。ES8388 另读回样本数、首样本、末样本及诊断字。保留两条命令的退出码和日志。JTAG 只装载 PL，实际 Linux 运行见 [P1-003](P1_003_RUNTIME_SMOKE.md)。

`m8_w4_clock` 可用 `-compute_mhz` 选择 100、125、150、160、170、175、180、185、190 或 200 MHz。追加 `-w4_extra_pipeline 1` 选择三拍累计提交，追加 `-w4_tile_pipeline 1` 启用描述符预检。这两个参数默认关闭。候选频点先通过相应板级布线约束和 DRC 检查，再生成 bitstream。[W4A8 布局布线与板测记录](../../reports/P4-001/20261128-m8-clock-validation/summary.md) · [三拍候选](../../reports/P4-001/20261128-m8-clock160-pipeline/summary.md)

本机结果见 [M8 板上自检](../../reports/P4-002/20261121-systolic-board/summary.md)、[M1 合成数字链路板测](../../reports/P2-002/20261121-audio-board/summary.md)及 [ES8388 ADC 实板复测](../../reports/P2-001/20261121-es8388-adc-diagnostics/summary.md)。

ADC 探测按 V3.9 底板原理图采用 E19 输出 MCLK、M18/L20/M17 接收 BCLK/LRCK/ADCDAT，E18/F17 作开漏 I²C。MCLK 请求 12.288 MHz，Codec 作为主机以 MCLK/4 输出 BCLK，单速 256fs 产生 LRCK，`R2B=0xC0` 选择 ADC 作为共享 LRCK 源。按板载 MIC 差分接线选择 LIN1/RIN1，保留 DAC 模拟输出断电及静音。该组合属板测配置。实测有效采样率、幅频、信噪比、长录音和 DMA→DDR→WAV 仍由 P2-001/P2-004 定义证据。[原理图核对](../../reports/P2-001/20261117-board-docs/summary.md) · [Everest 数据手册](https://media.digikey.com/pdf/Data%20Sheets/ITW%20Chemtronics/ES8388.pdf) · [Everest 录音配置指南](https://manualzz.com/doc/28151307/everest-es-8388-audio-codec-user-guide)

`diagnostics[31:29]` 依次为 I²C 完成、I²C 失败和 ADC 稳定等待结束。`[28:26]` 表示这轮启动后曾收到 BCLK、LRCK 和 ADCDAT 转换。`[25:24]` 为采样的 SCL/SDA，`[23:20]` 为 I²C 状态，`[19:15]` 为从零开始的寄存器写序号，`[14:12]` 为音频采集状态，`[11]` 为接收清理完成。
