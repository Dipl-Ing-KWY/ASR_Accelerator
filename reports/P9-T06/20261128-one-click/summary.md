# P9-T06 一键启动验证

Windows 仅枚举 COM3，板上 COM3 仍归 Linux console。执行旧 `Prepare` 返回 1，末行显示 `USB controller ci_hdrc.0 did not probe; overlay retained`。内核记录 `ci_hdrc ci_hdrc.0: unable to init phy: -110`。新 `Launch` 在同一开机状态显示恢复步骤后退出。保留了原 USB overlay 和 COM3 控制台。[USB3320 初始化与恢复问题](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/13)

使用模拟端口和板端回复检查了三个调用序列。

| 起始条件 | 检查通过的调用序列 |
| --- | --- |
| COM4 未枚举，冷启动后板端包未暂存 | 准备 → COM4 状态 → 暂存包 → 启动 → 自动连接工作台 |
| COM4 已枚举，TTS 已暂存 | COM4 状态 → 启动 → 自动连接工作台 |
| TTS 已运行并拥有 COM3 | COM4 状态 → 自动连接工作台 |

Python 串口回归 27 项通过、1 项跳过。额外验证了命令行自动连接参数会在 Tk 就绪后调用连接，而手动打开窗口保留点击连接流程。板端 TTS 播放实测见上一轮记录。本轮完整实体 UART 启动仍需 USB Slave 恢复枚举后执行。[板内 PTY 播放记录](../20261128-manual-tts/summary.md)

已将 22,135,053 字节的归档放入板端 SD 根目录 `/run/media/mmcblk0p1/navigator-tts-serial.tgz`。同步后通过 COM3 重读并确认 SHA-256 为 `cfe361bcf8deb90116beba0c7306dff373f00c12dd21dd79b7856c36a3694cbe`，COM3 仍归 Linux console，USB 控制器仍未枚举。
