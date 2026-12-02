# 领航者统一语音工作台实板验证

Windows 通过 COM3 与 `voice_serial_v2` 交互，经 COM4 启动已核验版本。板端使用同一 E 标签 RX/TX 镜像、CPU_ONLY ASR 和 Huayan x_low 双线程 TTS。首次准备还验证了从 SD 上的旧版 TTS 包自动升级。工作台增量包哈希为 `daba10f23ab7f6ceee0ca1a9be2742bce1698fce30c3a8c73eef28a9dc292de6`。

声学刺激来自已有固定输入 `0.wav`。在不削顶的前提下将 16 位样本幅度放大 2 倍，经 Windows 扬声器播放。刺激 SHA-256 为 `576706ac63fe875e263d38410b50356029ea40a2acb648a32fea600e15094490`。三种模式及音频参数均通过同一串口会话切换。

| 测试 | 实板观测 |
| --- | --- |
| 仅 ASR | 麦克风灵敏度 50，产生非空定稿，未进入 TTS。 |
| 半双工第 1 轮 | 最后检出语音至静音判定 **3.087 秒**；复读确认发送 **64,512** 帧，安全排空后再收到输入波形。 |
| 半双工第 2 轮 | 最后检出语音至静音判定 **3.002 秒**；复读确认发送 **109,824** 帧，安全排空后再收到输入波形。 |
| 仅 TTS | 同一文本在电平 0 和 100 下均完成排空。前者输出 PCM 波形为零，后者非零。 |
| 串口遥测 | ARM 测试确认波形覆盖旧预览、速率限制和控制回复/终态优先。Windows Python 回归 30 项通过、1 项跳过。 |

两条复读各有一个新 epoch。ASR 结束后依次观测到合成、播放和安全终态，终态前未收到下一轮输入波形。稳定版仍使用有限 RX 短窗。两轮复读最大未采样间隙约 112 和 126 毫秒，录音定稿含漏字与错字。断句到首个播放状态另用约 8.7 和 12.0 秒，包括 ASR 收尾和 TTS 合成。低空档驱动试验在维护 UART 超时后撤回，交付回到已通过三种模式验证的短窗方案。[后续验收跟踪](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/14)

发布归档已恢复至已实测的 SHA。重编译 ELF 与实测二进制逐字节一致，SHA 为 `c23cbda1658ba3e6890c0f8890aa709328efc73069e092ec21bf07084a11aa74`。经 COM4 先前已将此版本写入 SD。当前实验开机需要断电恢复，用户暂时无法操作开发板。

- [实板串口线日志](physical-final.jsonl) · [断句与 ASR 运行指标](reload-capture.log) · [遥测队列回归](telemetry-test.log)
- [启动与 SHA 验证](deploy-final.log) · [源码和证据 SHA](snapshot.sha256)
- [操作说明](../../../docs/verification/SERIAL_PROTOTYPE.md#领航者语音工作台) · [工作台增量包](../../../artifacts/board/20261128-navigator-voice-workbench/voice-workbench.tgz)
