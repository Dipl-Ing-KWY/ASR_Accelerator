# P9-T03 领航者固定 WAV 播放资格接口

冻结版本 `navigator-tx-wav-v1`，`deployable=false`。此接口覆盖单段、固定长度 WAV 的板级资格验证。依据 [M11](../11_AUDIO_PLAYBACK.md)、[24 位 ADC 诊断](../../../reports/P2-001/20261121-es8388-adc-diagnostics/summary.md)与领航者底板 V3.9 原理图第 2 页。底板厂商 XDC 的 I²S 引脚与原理图交叉核对。最终时钟、音质和硬件结果按 P9-T04 留证。[板级 profile](../../../configs/board/navigator_audio_tx_wav_v1.json)

| 层 | 冻结值 |
|---|---|
| 板卡与时钟 | XC7Z020 CLG400-2 领航者 V3.9。PL 由 50 MHz 生成 12.288 MHz MCLK（E19）。ES8388 master，BCLK M18，LRCK L20，复用 ADC 的 256×Fs 时钟。预期 Fs 48 kHz、BCLK 3.072 MHz。LRCK 实际周期由板测核对。 |
| DAC 线路 | DSDIN G17，LVCMOS33。双声道 Philips I²S，LRCK=0 左声道，32 BCLK/slot，转换后一拍开始 MSB，16 有效位后送零。PL 下降沿送数据，Codec 上升沿采样。OUT2 接板载差分扬声器放大器。 |
| Codec | M1 的同一 I²C owner 保留 ADC 采集和共享时钟配置。联合镜像增量 R17=18、R19=36（mute）、R1A/B=0A、R26=00、R27=B8、R28/29=38、R2A=B8、R30/31=18、R02=00、R04=0C（十六进制）。预填后 R19=32 解静音，完成、取消或故障后请求 R19=36。每次写入必须得到 ACK 和稳定等待。固定测试 PCM 峰值不超过 25% FS。 |
| TX DMA | 独立 MM2S-only AXI DMA SG，GP 配置窗口 0x40420000/64 KiB，HP1，SG 与 MM2S 数据端各占一个互联入口，32 位 DMA 地址、23 位 BTT、无 DRE、64 位内存口、32 位流口。IRQ_F2P[4] → GIC SPI 33，高电平。保留 RX S2MM 实例。 |
| 数据 | 每帧 4 字节。内存按小端 `int16 left, int16 right`，AXIS `[15:0]` 左、`[31:16]` 右，TKEEP=F。N∈[1,480000]，单 SG descriptor 传 N×4 字节，TLAST 只能发生在第 N 帧。全字节有效，无尾填充。DMA 内存按 8 字节对齐。 |
| 控制 | 专用 AXI GPIO 0x43c30000/64 KiB。DATA+0 写 bit31 ARM，bit30 STOP，bit29 DRAIN_INPUT，bits[23:0] N，其余位零。DRAIN_INPUT 只与 ARM+STOP 一起使用。ARM 保持 N 稳定直至终态，之后写 0 清理 FIFO/计数。运行中禁止软件主动清 ARM。DATA2+8 读 `[31:28]=E`，27 ready，26 drained+muted，25 stopped+muted，24 fault，`[23:0]` 已实发完整帧数。`E` 绑定带排空输入尾部的镜像与驱动，早期联调镜像使用 `D`。 |
| FIFO / CDC | XPM 异步 FIFO，256 帧，由 100 MHz AXIS 与 codec BCLK 访问。预填 min(N,64)，确认解静音后在左边界起播。运行中的空数据是 fault。每个帧使用一次提交与一次完整发送。Gray 计数在终态前保持至多一位递增，跨域同步回 AXIS。终态和帧数连续一致读才允许收尾。 |

## 正常结束和停止

数字完成点在 BCLK 域确认最后右 slot 的全部采样边沿经过。计数在随后的左边界提交。该帧之后输出零。GPIO drain 位同时要求 Codec mute 得到应答。用户态得到成功前还要具备 DMA engine 成功回调及同步、准确的 N 帧和至少 50 ms 消响等待。超期由 ARM 单调时钟独立判断。DMA 成功、空 FIFO 与最后一个样本移出分别取证。

取消关闭 FIFO 写入，在完整帧边界停发，并记录 Codec mute 应答和实发前缀。已提交 DMA 时置 DRAIN_INPUT，PL 按原目标检查 TKEEP 和 TLAST，丢弃剩余输入，待准确的 TLAST、I²S 停止和静音齐备才置 STOPPED_MUTED。M5 等同一描述符完成、成功回调、回调同步及稳定的 MM2S SG idle 状态，再持证等待 50 ms、清 ARM 并回收缓冲。MM2S 运行至描述符自然完成。终端证据缺失时隔离 TX 并保留 coherent 内存及驱动引用。DMA 尚未提交时仅置 STOP，确认零帧和静音后回滚。若取消与已完成的自然排空竞争，返回已实发的完整请求。[AXI DMA PG021](https://docs.amd.com/r/en-US/pg021_axi_dma/MM2S_DMASR-MM2S-DMA-Status-Register-Offset-04h)

## PS 资格入口

`/dev/asr-playback` 是单使用者测试设备。一次 `write()` 提交一段完整小端双声道 PCM，安全排空后返回原字节数。拒绝零长、非整帧与超长。`PLAYBACK_GET_STATUS` 使用固定 32 位字段，分别报告请求帧数、发送帧数、DMA 结果、状态和硬件快照。没有 mmap、用户物理地址、循环 DMA 或额外请求队列。仅在配套 overlay 和模块加载后开放。

## 资格验证判据

独立 I²S monitor 从 LRCK/BCLK 边沿复原槽、样本及末位。覆盖左右不同字、满标记、欠载、取消当前帧、无时钟超期。Linux 检查 DMA 回调、精确 N、输出静音和清理证据。实板出声要求扬声器外部观测，或板载 MIC 同时录下固定 WAV 的频率序列并与静音对照匹配。采集用于板测观测，不触发 M4。实板排空、时钟与模拟输出结果单列。来源 [Everest 数据手册](https://cdn.pcbartists.com/wp-content/uploads/2022/12/es8388-datasheet-english.pdf) · [应用指南](https://cdn.pcbartists.com/wp-content/uploads/2022/12/ES8388-user-guide-application-note.pdf)。
