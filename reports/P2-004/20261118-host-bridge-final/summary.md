# 音频采集与前处理整链本机验收

2026-11-18。队列实现修订后执行最终复跑。[首次运行记录](../20261118-host-bridge/summary.md)

以合成 I²S 输入执行 M1 到 M2 的整链检查，配置为 `synthetic`、`deployable=false`。验收以 [音频实施合同](../../../docs/spec/implementation/AUDIO_IMPLEMENTATION_HANDOFF.md) 为准。

XSim 2025.2 使用真实的厂商 XPM 仿真模型。从异相时钟运行的 I²S、FIFO 和 AXIS 链记录实际握手数据及分包边界。测试把 16 个完整 period 的 80 个 PCM 样本送入 `AudioFrontend`，再检查租约归还、连续重采样和有序 WaveBlock/EOF。16 次租约归还后，数据由前处理独立持有。EOF 累计为 80 个源样本和 27 个 16 kHz 输出样本，输出索引连续。与独立 double 带窗 sinc 参考相比，最大绝对误差为 `5.86583e-08`，低于合成验收阈值 `2e-6`。

| 项目 | 本次结果 |
|---|---|
| I²S 采集到 PCM 分包 | PASS，16 个完整的 P=5 包 |
| PCM 前处理到 WaveBlock/EOF | PASS，80→27 个样本，采集周期和索引匹配 |
| 原型控制和恢复 | PASS，采样时钟中断时不伪造快照或确认停机，恢复后的新采集周期身份匹配 |
| 真实领航者板卡和 ARM32 | 待完成。板卡目前不可访问，实际时钟约束、ES8388 MIC、M5 SG DMA、实际目标模型的前处理配置及 ARM32 验收待闭合。 |

在项目根目录运行 `python scripts/verification/run_capture_frontend_bridge.py --cxx <支持 C++11 线程的编译器路径>` 可复跑。该脚本调用 XSim 和本机 C++ 测试。首次运行可通过 `python scripts/build/fetch_sherpa_resample.py` 获取并校验固定上游依赖。测试用采集周期参数为 `W=8`、`P=5`，前处理为 48 kHz→16 kHz、截止频率 7600 Hz、窗参数 6 个零点。

证据见 [运行清单](manifest.json)、[M1 采集和综合](../../P2-002/20261118-capture-xpm/summary.md)及 [M2 独立验收](../../P2-003/20261118-preprocessing-host/summary.md)。P2-004 的真实录音与 G1 签核保持待完成。
