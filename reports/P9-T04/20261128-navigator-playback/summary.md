# P9-T04 领航者固定 WAV 播放

资格接口 `navigator-tx-wav-v1`，`deployable=false`。以 [P9-T03 接口](../../../docs/spec/implementation/M11_P9_T03_NAVIGATOR_TX.md) 和 [板级 profile](../../../configs/board/navigator_audio_tx_wav_v1.json) 为判据。本次执行固定音频验证，保持 ASR 优化暂停。

## 分层验证

| 证据 | 核验项 | 结果 |
|---|---|---|
| [PCM 主机和 A9 用户态](../20261127-synthetic-pcm-final/summary.md) | T-PLAY-01 合成转换、格式和界限 | PASS，非物理 profile |
| [I²S 逐位检查](verification/leaf-final/summary.json) | T-PLAY-02 左右槽内容、最后采样沿、欠载、取消优先级 | PASS |
| [AXIS 停播与输入尾部](../../P9-T03/20261128-wrapper-stop-r6/summary.md) | FIFO 满时停写，消耗并丢弃 DMA 尾部，终态由正确 TLAST 与静音门控。覆盖缺尾及重播。 | PASS，FIFO 使用功能模型 |
| [Codec 独立 I²C 检查](verification/codec-bound/summary.json) | 30 笔启动写入，动态 R19 解静音和静音，STOP 与稳定等待 | PASS |
| [Linux 驱动核验](../20261128-etag-v1-build/summary.json) | Linux 6.12.40 ARM32 `W=1`、设备树、DMA provider 同步/取消契约 | 构建 PASS |

首轮板级联调 `D` 标签镜像在正常播放中报告 DMA 成功、完整 144,000 帧和 `0xdc023280` 排空静音状态。旧的活动 DMA 终止测试未归还，之后观察到维护系统重新启动。联调记录保存在 [`bringup/`](bringup/)。修订接口使用 `E` 标签和 DRAIN_INPUT，分开执行听音回录与取消测试。

## 固定音频和实板判据

WAV 为 3 s、48 kHz、双声道 PCM16，共 144,000 帧。两声道各发送同样的 631 / 1187 / 853 Hz 标记，间隔 0.9 s，峰值 6,400。文件 SHA-256 为 `894f3f27f98239633e3378eddfaca30ca5ce4e8acd78898fe0e4c637d59fde43`。ES8388 OUT2 接板载扬声器通路，由板上 MIC 录制声学对照。左右声道逐位独立性用 I²S 仿真覆盖。

三组标记需按顺序出现，每组连续至少五个 2048 样本窗，标记功率至少为静音对照最大窗的 16 倍，间隔偏差最多 150 ms。对齐最后一组标记后验证播放结束后的频率能量，并检查 ADC 是否触达满刻度。正常写入验收需 DMA 成功、GPIO 锁存 144,000 个完整 I²S 帧及静音应答，并通过 50 ms 稳定等待。900 ms 取消验收需 DMA 剩余输入完成和 SG idle、GPIO stopped/mute、实发帧数小于目标且重新点播能够自然结束。

## 领航者 V3.9 实测结果

固定 WAV 资格验证 **PASS**。运行环境为 `6.12.40-xilinx-g31626ef92ff1` ARMv7，指定 overlay 和模块通过 SHA-256 核验，驱动自动等待 Codec 就绪后注册 `/dev/asr-playback`。[加载记录](board/board-load.log)

| 用例 | 实测结果 |
|---|---|
| 正常播放与排空 | `write` 返回 576,000 字节，DMA 成功，实发 144,000 / 144,000 帧，`0xec023280` 确认末帧送出及 Codec 静音应答。调用耗时 3456.583 ms，含启动和结束等待。[正常记录](board/normal.txt) |
| 扬声器出声 | 板载 MIC 回录识别 631、1187、853 Hz，间隔均为 0.896 s。三组峰值功率分别为静音对照的 50.8、7586、5607 倍，均超过 16 倍阈值。两次 RX 各采得完整 917,504 个样本，取各自前 262,144 个样本作声学分析。[频谱结果](board/acoustic.json) · [回录归档](board/board-capture.tgz) |
| 排空后声学验证 | 播放后 41 个窗口内，三个标记频率的最大功率为静音对照的 1.63 倍以内。ADC 峰值 27,425，低于 24 位满刻度。[频谱结果](board/acoustic.json) |
| 取消及重播 | 两次在 900 ms 发出取消，分别实发 33,427 和 33,425 帧。写调用返回 `EINTR`，GPIO 证明 stopped/mute，MM2S `DMACR=0x00017003`、`DMASR=0x0001000a` 证明 SG idle。两次重播均原样排空 144,000 帧，GIC 65 累计 5 次 TX 中断。[取消与重播记录](board/board-cancel-confirmed.log) |

Vivado 2025.2 联合镜像实现后的 setup/hold 裕量为 +0.183/+0.056 ns。TX run/stop 在源时钟域寄存后进入双级同步器，Gray 帧计数受数据路径和总线偏斜约束。bitstream、独立 XSA 和 Linux 产物由同一清单绑定。[时序](hardware/implemented_timing.rpt) · [CDC](hardware/playback_cdc.rpt) · [Bus skew](hardware/playback_bus_skew.rpt) · [产物 SHA-256](hardware/artifacts.sha256) · [源文件 SHA-256](hardware/sources.sha256)

范围为固定 WAV 资格验证。物理声学证据来自板载 MIC，Codec 静音状态来自 I²C 写应答。外部探头的独立 I²S 时钟测量、标定模拟输出电压、失钟故障注入、真实 TTS 半双工切换和长稳试验仍待执行。

试验模块和 overlay 已卸载。板卡重启回到维护环境，FPGA Manager 回到试验前的 `unknown` 状态，ASR 演示 SD 目录 `asr-lab-v1` 仍在。[卸载](board/board-unload.log) · [恢复检查](board/board-poststate.log)

## 复现入口

1. 用 `scripts/build/build_navigator_audio_mic_probe.tcl` 的 `JOINT_PROBE <projection-constants.sv> PLAYBACK` 模式，基于 16×16 联合 BD 和采集板级参数生成带播放链路的 bitstream/XSA。
2. 使用 `scripts/build/build_navigator_audio_tx.sh` 对目标内核编译模块和 DTBO。将 bitstream 以 Bootgen `-arch zynq -process_bitstream bin` 转成 FPGA Manager 镜像。
3. 用 `tests/dma/board/playback_wav_fixture.py generate fixed-stereo.wav` 生成输入。用目标 ARM32 编译器和 `-I ps/include` 编译 `tests/dma/board/playback_fixed_wav.c`。依照 `tests/dma/board/run_navigator_audio_tx.sh` 的文件名，在同一目录准备验证包与 `SHA256SUMS`。
4. 使用领航者维护 shell 执行 `sh run_navigator_audio_tx.sh load` 和 `sh run_navigator_audio_tx.sh normal`。取回声学证据后执行 `python tests/dma/board/playback_wav_fixture.py verify capture/playback.pcm capture/silence.pcm`。独立执行 `sh run_navigator_audio_tx.sh cancel` 验证取消和同设备重播。最后执行 `sh run_navigator_audio_tx.sh unload`。
