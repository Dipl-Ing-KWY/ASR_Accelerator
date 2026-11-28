# P9-T03 固定 WAV 播放接口冻结

架构评审通过 `navigator-tx-wav-v1` 单段固定 WAV 资格接口。底板 V3.9 原理图第 2 页和原厂 XDC 确认 ES8388 的 DSDIN 接 G17，共享 LRCK 接 L20，BCLK 接 M18，MCLK 接 E19。OUT2 经 MD8002A 到板载扬声器。已有实板 ADC 证据覆盖 ES8388 master 共享时钟配置。[接口正文](../../../docs/spec/implementation/M11_P9_T03_NAVIGATOR_TX.md) · [ADC 时钟和引脚证据](../../P2-001/20261121-es8388-adc-diagnostics/summary.md)

播放选择独立 HP1 AXI DMA MM2S SG。23 位 BTT 覆盖最多 480,000 个双声道 PCM16 帧。采用一个冻结长度描述符、满字节掩码和唯一末帧 TLAST。PS 通过固定宽度状态区分 DMA 回调、I²S 右槽完成、Codec 静音写应答及消响等待。共享 Codec 初始化由既有 I²C owner 串行执行。[Everest 数据手册](https://cdn.pcbartists.com/wp-content/uploads/2022/12/es8388-datasheet-english.pdf) · [寄存器应用指南](https://cdn.pcbartists.com/wp-content/uploads/2022/12/ES8388-user-guide-application-note.pdf)

验证先从引脚边沿重建左右 slot，再核对末帧和异常分支。实板用 48 kHz 固定 WAV 和板载 MIC 的静音对照确认模拟输出，TX DMA 和 I²S 末帧分别留证。资格 profile 设为 `deployable=false`。
