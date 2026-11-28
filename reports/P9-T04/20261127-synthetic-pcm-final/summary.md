# T-PLAY-01 合成 profile 的 PS 转换

Windows x64 主机与 Cortex-A9 ARM hard-float 的 QEMU 用户态执行均通过 M11.S02 的合成 profile 校验。播放器转换代码独立持有 M2 重采样上下文。用 8 kHz 与 16 kHz 的冲激分别上采样到合成 48 kHz，分块和整块输出一致，输出帧数和冲激中心增益符合独立公式。旁路用例核对正负半 LSB 向偶舍入、饱和、静音声道及 24 位左对齐容器。另验证了非有限源样本、无效 slot、取消未清尾和只允许一次 EOF。[主机执行证据](manifest.json) · [ARM 仿真结果](arm-qemu.log)

本报告只覆盖 PS 格式转换。当前采集镜像的 Audio DMA 配置为 S2MM，MM2S 关闭。实际 I²S slot、DAC、TX DMA 和停止证据由 P9-T03/04 继续验收。[当前 Audio DMA 构建](../../../scripts/build/build_navigator_audio_mic_probe.tcl) · [M11 播放合同](../../../docs/spec/11_AUDIO_PLAYBACK.md)
