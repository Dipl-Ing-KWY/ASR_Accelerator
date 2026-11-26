# P6-001 板端 CPU_ONLY 尾部积压剖析

领航者 XC7Z020 的板载 MIC 重测通过。播放同一原模型语音样本，实录 19.116 秒，224 个 SG 块，输入 917,504 个 PCM 样本，经 M2 产生 305,835 个 16 kHz 样本。首条非空结果在开录后 2.148 秒出现，唯一 `final` 在停录后 18.682 秒发布。此前同配置实测尾部为 20.415 秒，这两次是不同的物理录音。[基线板测](../20261125-navigator-mic-live/summary.md) · [本轮独立判据](raw/live-verifier.log) · [指标](raw/metrics.json)

| 观测量 | 实测 |
|---|---:|
| 采集源关闭到 DMA 安全停稳 | 0.002 s |
| 采集源关闭到适配器完成写入 | 15.014 s |
| 停录后尚未写入推理管道的样本 | 135,174，约 8.45 秒音频 |
| 全轮 30 次模型 Decode 的墙钟 / 调用线程 CPU 时间 | 36.387 / 36.384 s |
| 停录后的模型 Decode 墙钟时间 | 18.370 s，占尾部约 98% |
| 停录后的前处理及 PCM 证据写入 | 0.146 s |
| 停录后的推理 Feed / Finish | 0.220 / 0.016 s |
| 停录后的生产者管道写入阻塞 | 14.855 s，与模型解码并行重叠 |

`CPU_ONLY` 使用当前的一线程 ONNX Runtime 配置。解码的墙钟和调用线程 CPU 时间近乎一致，平均处理 1 秒输入需要约 1.90 秒解码时间。同步 Decode 挡住了推理进程的下一次读管道，采集适配器写端随之阻塞，音频仍由有限 SG 缓冲保存。模型初始化耗时 15.76 秒，发生在开录之前。采样源关闭后没有继续接收 MIC 样本，管道写入时间与 Decode 重叠，不能相加。[Linux 剖析日志](raw/ingest.log) · [DMA 事件](raw/kernel.log) · [转写](raw/results.jsonl)

本轮 `microphone.pcm32le` 的 SHA-256 记录为 `638c4e0da29fdb68b4acf4a89cf2fcb8cf6f823d9e0b567c33bedec103793607`。配对重放使用同一文件和相同 4,096 样本块，以 48 kHz 名义速率提供输入。首条结果以重放开始为起点，尾部以最后一块名义可用时间为起点。[采集输入身份](raw/pcm.sha256) · [分析脚本](../../../scripts/benchmark/summarize_navigator_cpu_backlog.py)

已在板上按该速率用完全相同的 PCM 重放，最终转写逐字相同。首条非空结果 **2.141 秒**，重放输入结束后 **19.415 秒**发布 `final`。压缩录音已回传，并校验了解压后长度及 SHA-256。[配对输入](raw/microphone.pcm32le.gz) · [板端重放](raw/paced-run.log) · [指标](raw/paced/metrics.json) · [转写一致性](raw/paced-equivalence.log)

同一带剖析的 ARM32 二进制做了一组 1/2 线程配对重放，输入和最终文字完全一致。2 档各解码 30 次。线程数只在启用剖析且显式设置 `ASR_CPU_BENCH_THREADS` 时切换，平常启动仍用 1 线程。[配对结果](raw/thread-pair/paired.json) · [板端命令](raw/threads-board.log)

| ORT intra-op 线程 | 首条非空结果 | 输入结束到 `final` | Decode 墙钟累计 |
|---|---:|---:|---:|
| 1 | 2.139 s | 20.473 s | 38.204 s |
| 2 | 1.809 s | 8.461 s | 26.103 s |

本次配对为单组样本，两个线程仍需处理停录后的积压。该结果单独记录为 CPU 配置实验。
