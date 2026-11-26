# P6-001 领航者板载麦克风 CPU_ONLY 流式板测

2026-11-25，领航者 XC7Z020 和 PetaLinux ARM32 实板通过有限录音闭环。用本机默认扬声器循环播放原模型 `0.wav`。板载麦克风经 ES8388、I²S 和 PL 有限采集进入 Audio SG S2MM，经 HP1 写 DDR。Linux 适配器逐块归一化 PCM24 并从 48 kHz 重采样到 16 kHz，随后由 sherpa-onnx 使用原始 INT8 模型执行 `CPU_ONLY`。[播放记录](raw/live02/live02-stimulus.log) · [板端输出](raw/live02/results.jsonl) · [验收结果](raw/live02/live02-verifier.log)

| 实板检查 | 结果 |
|---|---:|
| 短采集 `short02` | 2 个完整 SG 块，8,192 个输入样本，正常停机 |
| 长采集 `live02` | 19.118 s，224 个完整 SG 块，917,504 个输入样本 |
| 长采集 S2MM IRQ 增量 | 224 |
| 采集期间非空中间结果 | 13 条，文本变化 10 次 |
| 首条和末条录音内非空结果 | 启动后 3.467 s、18.861 s |
| 文本变化间隔中位数 | 1.294 s |
| 唯一 final 及完整输入数量 | 录音停止后 20.415 s，累计 305,835 个 16 kHz 样本 |

`partial` 的到达时刻来自读取 stdout 的 Linux 桥接进程，与驱动的开录和关闭时间使用同一板端单调时钟。上表的结果距最后一次观测到采集仍开启至少 20 ms。文本从“对”更新到“对我做了介绍”，随后继续扩展；最终结果包含与播放匹配的普通话短语。CPU 已能在录音过程中更新转写，结束时仍有积压，持续实时吞吐待优化。[时间指标](raw/live02/metrics.json) · [GPIO、SG 和停止证据](raw/live02/kernel.log) · [Linux 写入记录](raw/live02/ingest.log)

初次长采集 `live01` 的首条中间结果晚于采集关闭约 1.31 s。Linux provider 已设置整个描述符链的完成阈值，IRQ delay 初值 32 在连续输入下无法及时交付中间块。调整到 1 后，短采集的首块在约 85 ms 到达，长采集的 224 个 IRQ 和完整块序列逐块推进。内核证据改用 `/dev/kmsg` 持续采集并校验记录序号。关闭后驱动确认 S2MM halted、IRQ 和 callback 已同步，随后成功卸载。临时 bitstream 和 overlay 留在板上，模块处于卸载状态，SD 启动文件没有写入。[初次证据](raw/live01-poststate.log) · [重绑定](raw/delay1-overlay-rebind.log) · [AMD S2MM 中断延迟定义](https://docs.amd.com/r/en-US/pg021_axi_dma/S2MM_DMACR-S2MM-DMA-Control-Register-Offset-30h) · [板端收尾](raw/live02/target-poststate.log)

Vivado 布线完成，setup WNS +0.193 ns、hold WHS +0.053 ns，FCLK0 时钟为 100 MHz。Windows 进程在成功写出 bitstream 后以 `0xc0000005` 退出，bitstream 随后通过 Bootgen 转换、哈希核对和实际板测。ARM32 构建、overlay 离线合并、有限采集 RTL 回归和 11 个独立验收用例通过。本轮属于 `deployable=false` 实板实验，覆盖 T-AUDIO-02 和 T-E2E-01/02 的有限 `CPU_ONLY` 链路子项。正式 P2-004 的相对采样率计量、完整 CSR 快照和 WAV 归档，以及长期连续录音与 HYBRID 联调仍待验。[时序](raw/implemented_timing.rpt) · [ARM32 构建](raw/arm32-delay1-build.log) · [判据测试](raw/host-oracle.log) · [输入和产物清单](manifest.json) · [复跑入口](../../../docs/verification/NAVIGATOR_MIC_LIVE.md)
