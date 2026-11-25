# P2-004 固定语音输入的 PS 离线闭环

使用随固定原模型发布的 `1.wav` 和 `8k.wav`。将整段语音重采样为 48 kHz，量化为 24 位有效的 PCM32LE，并补零到 long 窗的 262,144 个样本。正式导出脚本生成 PCM24 WAV 和证据 JSON。重放入口根据归档输出 87,382 个 16 kHz 波形样本，每个 period 归还一次，并发出一次 EOF。[样本与数值结果](raw/results.json) · [可复跑脚本](raw/run_speech_smoke.py)

在 Windows 上用 sherpa-onnx 1.12.40 的 CPU 后端运行锁定的 Zipformer Small CTC INT8 原图。对照路径从原 WAV 直接生成补零后的 16 kHz 波形。两段的转写逐字一致，每段的两条路径均完成 9 次 decode。[样本 1 归档](raw/sample-1-capture.json) · [样本 2 归档](raw/sample-2-capture.json) · [命令与哈希](manifest.json)

本次输入是从已有语音文件生成的合成 capture fixture。MIC、实际时钟与 DMA 的联合验收待接板。
