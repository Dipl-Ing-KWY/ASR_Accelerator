# 领航者板载麦克风 CPU_ONLY 流式板测

这项有限录音实验验证板载麦克风经 ES8388、I²S、PL 采集、Audio SG S2MM、HP1 DDR、Linux 采集适配器进入 `CPU_ONLY`。PL 加速算子不参与本轮推理。实验配置 `deployable=false`。正式 P2-004 的相对时钟测量、状态快照和 WAV 归档仍使用模块验收合同。[P2-004 合同](../spec/implementation/M1_M5_P2_004_MIC_BOARD.md)

| 实验模式 | SG 块数 | 每块样本数 | 名义录音时间 |
|---|---:|---:|---:|
| `short` | 2 | 4096 | 约 0.171 s |
| `live` | 224 | 4096 | 约 19.11 s |

SG 描述符全部预先提交，采集控制只在确认 S2MM 处于运行状态后启动。当前实验设 IRQ delay 为 1，使相邻 I²S 音频包之间产生完成通知。每个 DMA 缓冲区只写一次，确认停机并卸载模块后释放。提前关闭 reader 会立即返回，worker 继续持有资源，等待本轮有限采集到达末拍，再确认 DMA 停写。当前固定容量供一次录音，可吸收有限的 ARM 推理积压。采集失败使输入流失败并保留诊断。停机无法证明时保留模块及 DMA 所有权，待板卡复位。[实板对比](../../reports/P6-001/20261125-navigator-mic-live/summary.md) · [提前关闭与回收验证](../../reports/P6-003/20261125-navigator-dma-close/summary.md)

用户态桥接先确认推理 worker 就绪再触发麦克风。它逐块校验 PCM24 的符号扩展，复用 M2 的归一化和 48 kHz 到 16 kHz 重采样，然后通过进程管道写入 sherpa-onnx。推理 stdout 的 JSONL 每行即时刷出。DMA 完成、采集源关闭和用户态接收结果都用同一个板端单调时钟记录。

## 复跑入口

1. 使用 Vivado 构建实验 PL，参数沿用已验的 Navigator PS BD、M6 profile 和 Audio SG 拓扑参数。输出仅在综合、布线和 setup/hold 检查通过后生成。使用 `bootgen -arch zynq -process_bitstream bin` 生成 FPGA Manager payload。[PL 构建 Tcl](../../scripts/build/build_navigator_audio_mic_probe.tcl)
2. 基于板上对应内核构建模块和 overlay，交叉编译 ARM32 用户态适配器及 `asr-sherpa-file`。将程序、模块、DTBO 和脚本放进独立的板测目录，记录各文件 SHA-256。原模型、词表及运行库取自已验证的启动卡 `p1-003-smoke` 包。[Linux 构建入口](../../scripts/build/build_navigator_mic_live_probe.sh) [启动卡原模型验证](../../reports/P6-001/20261125-m4-stdin-navigator-b1/summary.md)
3. 用 root shell 在没有 ASR DMA overlay 的启动环境载入本轮 FPGA 产物。依次运行 `short` 和 `live`，每次使用新的证据目录。`live` 时让板载麦克风接收已知语音，记录输入来源。板测文件留在 `/tmp`，重要日志在重启前复制回主机。[载入脚本](../../tests/dma/board/load_p6_001_mic_live.sh) [采集脚本](../../tests/dma/board/run_p6_001_mic_live.sh)
4. 以 `--periods 2` 或 `--periods 224` 调用独立验收程序，分别提供 `--kernel-log`、`--ingest-log`、`--stdout-jsonl`。`live` 要求至少两次不同的非空中间结果在最后一次观测到采集仍开启前到达用户态，并验证完整的 SG、前处理和最终输出序列。语音测试记录同时注明采集时长、每条中间结果的时间和结束后的待处理积压。[判据](../../tests/dma/board/check_p6_001_mic_live.py)
