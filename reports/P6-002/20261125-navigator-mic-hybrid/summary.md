# P6-002 板载麦克风到 HYBRID 实板闭环

领航者 XC7Z020 复用已验收的联合镜像、HP1 Audio SG S2MM、HP0 GEMM 和预打包版本的 ARM32 应用。同一条链路从 ES8388 和 I²S 接收音频，经内核采集、PCM 归一化、连续重采样和 Linux 管道进入 sherpa-onnx。ORT 的两个固定投影通过 M5 在 PL 执行。HYBRID 与 CPU_ONLY 回放均使用两线程。[开发计划](../../../docs/AGENT_DEVELOPMENT_PLAN.md#11-p6--end-to-end-asr-integration) · [此前实麦 CPU_ONLY](../../P6-001/20261125-navigator-mic-live/summary.md) · [此前 PCM 重放 HYBRID](../20261125-navigator-hybrid-prepack/summary.md)

## 板测方法

先执行 2 个 SG period 的短采集，验证启动、少量输入的尾部排空和安全卸载，再执行 224 个 SG period 的语音采集。每个 period 包含 4,096 个 48 kHz 输入样本。完整采集使用本机默认扬声器循环播放锁定语音文件。串口收到本轮捕获启动和采集关闭标记时启动及停止播放。

所有硬件和用户态观测使用板端单调时钟。验收对照音频块序号、采集窗内的非空转写、每条 ORT 调用与 M5 完成记录、物理中断增量、唯一 final 和安全终止。完整会话的 PCM 归档在板上交给 CPU_ONLY 重放，按 SHA-256 核对输入身份。

## 实板结果

| 验收项 | 短采集 | 完整语音采集 |
|---|---:|---:|
| 采集窗口 | 0.173 s | 19.117 s |
| Audio SG period 数 | 2 | 224 |
| 48 kHz 样本数 | 8,192 | 917,504 |
| 送入识别的 16 kHz 样本数 | 2,731 | 305,835 |
| 完成的 PL 投影 | 2 | 60 |
| final 次数 | 1 | 1 |

完整录音期间输出 14 条非空 partial，文本变化 11 次，首末分别在开录后 3.392 秒和 18.545 秒。30 次 Decode 对应 60 笔可逐条关联的 M5 作业，其中 31 笔在最后一次证实音频源仍处于采集状态之前完成。27 笔在录音内完成的 M5 作业区间中还观测到 HP1 的 period 回调。HP1 物理 IRQ 增加 224 次，HP0 MM2S、HP0 S2MM 和 M6 IRQ 各增加 5,760 次。[独立验收](raw/verification.json) · [时序数值](raw/capture-timing.json) · [联合内核轨迹](raw/live/target/live/kernel.log)

音频源关闭后继续处理已归档的样本与 29 笔尾部投影，16.096 秒后发布唯一 final。CPU_ONLY 对同一份 PCM 完成回放，两种模式的 30 条 partial、最终文本及全部结果样本边界相同。Audio DMA 已确认安全停止，两个测试模块都已卸载，联合镜像及 overlay 仍处于工作状态。[原始 PCM](raw/live/target/live/capture.pcm32le) · [HYBRID 转写](raw/live/target/live/results.jsonl) · [CPU_ONLY 转写](raw/live/target/live/cpu-replay/results.jsonl) · [结束板态](raw/board-final.log)

本次验收覆盖 P6-002 实麦有限流式子项。实验配置为 `deployable=false`，持续长稳、反复启停和故障注入属于 P6-003。34 项主机板测脚本回归通过。[运行命令和证据哈希](manifest.json)
