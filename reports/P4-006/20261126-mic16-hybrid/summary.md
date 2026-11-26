# 领航者 16×16 HYBRID 实麦验证

## 联合镜像与短采集

联合镜像的布线后 100 MHz 域 setup 裕量为 0.167 ns，hold 裕量为 0.061 ns，布线错误为零。板端校验固件和包内文件后，HP0 和 HP1 驱动均成功绑定。[时序报告](raw/implemented_timing.rpt) · [板端加载日志](raw/switch-to-array16.log) · [包内哈希](bundle.sha256)

短采集通过。两个 Audio SG period 在 0.171 s 内取得 8,192 个 48 kHz 样本，归一化和重采样后完整送入 2,731 个 16 kHz 样本。HP1 增加 2 次 IRQ。两个投影各完成 24 个 work，HP0 MM2S、S2MM 和 M6 各增加 48 次 IRQ。音频安全停止，输出一次 final，实麦驱动和投影执行器均正常卸载。[短采集独立检查](raw/short-verification.json)

## 完整闭环验收通过

| 指标 | 实板结果 |
| --- | ---: |
| 语音采集长度 | 19.117 s |
| HP1 Audio SG period 与物理 IRQ | 224 |
| 送入识别器的 16 kHz 样本 | 305,835 |
| 开录到首条非空结果 | 3.013 s |
| 录音中非空中间结果 | 16 条，13 次文本变化 |
| 音频源关闭至唯一 final | 12.223 s |
| HP0 MM2S、S2MM、M6 物理 IRQ | 各 1,440 |

实板确认 `fixture=f6001000 build=f6000010 config=f6000310`。ORT 的 30 次 Decode 对应 60 个 HAL/M5 作业，每个作业完成 24 个 work。其中 36 个作业在采集仍开放时完成，13 个作业区间含 HP1 回调。HP1 连续完成的时间范围内观测到 864 个逐 work 窗口，其中 1 个窗口直接包含 HP1 period 回调。时间边界由板端单调时钟记录的 M6 START 前采样点和完成 IRQ 界定。[独立检查](raw/live-verification.json) · [原始内核时间线](raw/live-r2/target/live/kernel.log)

音频 DMA 安全停止后，剩余 24 个投影继续排空。双线程 CPU_ONLY 对 SHA-256 一致的整段 PCM 回放，30 条 partial 和一次 final 的文本、chunk 顺序及样本边界全部相同。两组 ORT 日志均核对到 `intra_op_threads=2`。[实录 PCM](raw/live-r2/target/live/capture.pcm32le) · [HYBRID 转写](raw/live-r2/target/live/results.jsonl) · [CPU_ONLY 转写](raw/live-r2/target/live/cpu-replay/results.jsonl) · [计时](raw/live-timing.json)

两个测试驱动已正常卸载，板卡恢复原 8×8 联合镜像，主机播放电平恢复原值。切换时复现已登记的 OF overlay 警告。[结束板态](raw/board-restore.log) · [Issue #10](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/10)

## 验收配置

在 XC7Z020 上使用 ES8388、I²S 和 HP1 Audio SG S2MM 采集。HP0 使用 17 位 BTT 驱动 16×16 GEMM，sherpa-onnx 经 ORT Custom Op、Linux HAL 和 M5 执行 OUT/FFN3 两处固定投影。测试镜像 `deployable=false`。实麦 HYBRID 和同录音 CPU_ONLY 回放均使用两个 ORT 线程。

先运行 2 个 SG period 的短采集。确认样本完整、投影完成、仅一次 final 和驱动安全卸载后，再运行 224 个 period 的完整语音采集。主机按板端启动与关闭标记用默认扬声器播放项目的固定语音。完整采集在板上保存 PCM 并按 SHA-256 绑定到 CPU_ONLY 回放。

板端单调时钟用于关联 Audio SG 回调、M5 作业、逐 work M6 START 和 PL IRQ 窗口及转写发布时间。验收还核对 HP1、HP0 MM2S、HP0 S2MM 和 M6 四路物理 IRQ。短采集允许空文本，完整会话要求录音内连续发布非空中间结果及文本更新，关闭后排空到唯一 final。

第一次完整采集通过 DMA 并行和同录音回放核对，但录音期间的非空中间结果为 0。与此前成功录音相比，本轮 PCM 中原始播音片段的匹配度明显较低。复测使用同一段语音，临时提高播放电平并对 WAV 峰值作限幅。硬件、推理配置、PCM 回放路径和验收阈值沿用原设定。[首次诊断](raw/first-run-diagnostic.json)

## 复现入口

- Vivado 2025.2 调用 [实麦联合构建](../../../scripts/build/build_navigator_audio_mic_probe.tcl)。基底是已验收的 16×16 `navigator_ps.bd`。输入为同源 M6 包、17 位板级配置、Audio SG 包和配置。传入 `JOINT_PROBE` 及候选的 `p1006_reference_constants.sv`。用 `bootgen -arch zynq -image mic16.bif -process_bitstream bin` 生成 FPGA Manager 固件。源码基准为 `3193c98450300d4c79fd40508d4539dd7106a7bf`。[源码与输入哈希](snapshot.sha256)
- 联合版复用 Issue #9 的两个固定投影改图、ARM32 sherpa-onnx 程序和已修复的实麦驱动。M5 使用相同板级配置和向量重新构建，`profile_work_windows=1` 追加逐 work START 时间戳。[内核构建](raw/executor-kbuild.log)
- [板端切换](raw/switch.sh)核对应用驱动均已卸载，加载配套固件和两个 overlay，并核对 HP0 BTT。分别调用 [宿主运行器](../../../scripts/benchmark/run_p6_002_navigator_mic_hybrid.ps1) 的 `-Mode short` 与 `-Mode live`，两次均传入 `-ArraySide 16`。宿主[独立检查器](../../../tests/dma/board/check_p6_002_mic_hybrid.py)使用 `--array-side 16`，短采集先通过 `--short-only` 验收。
