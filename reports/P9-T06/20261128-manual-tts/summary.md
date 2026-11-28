# P9-T06 手工 TTS 串口播报验证

2026-11-28 在领航者上使用 `6.12.40-xilinx-g31626ef92ff1` 内核、P9-T04 TX DMA/I²S 固件和 Huayan x_low 双线程 profile。板内 PTY 测试运行与交付包相同的 `navigator_tts_serial`，驱动真实 `/dev/asr-playback`。两次播报在终态均报告 `COMPLETED`、`resources_safe=true` 和 `partial_played=false`。

| 输入来源 | 文本 | 确认输出帧数 |
| --- | --- | ---: |
| 手工输入场景，按 UTF-8 多字节字符边界拆分写入 | 你好，串口播报测试。 | 79,104 |
| 模型输入桩，通过同一 `speak` 请求提交 | 请继续。 | 34,560 |

板测判定包含 `READY` 和 `tts_speak` 就绪握手、旧实例拒绝、1024 字节 CRLF 状态帧受理、1025 字节状态帧拒绝、播报期间拒绝第二条命令、同一命令 ID 拒绝重放，以及排空后接收下一条请求。v1 C++ 串口传输回归在板端通过。Windows 串口 Python 回归运行 28 项，27 项通过，1 项跳过。

实体 UART 验证尚待执行。Windows 当前只枚举 COM3，USB Slave 独立维护口未枚举。COM3 保持为 Linux console。实验结束后已退出服务、卸载 TX 驱动和 overlay，运行包暂存于板内 `/tmp/p9_serial_voice`。实体 UART 隔离与恢复沿用现有硬件交接跟踪。 [Issue #12](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/12)

- [用户操作与模型文本接口](../../../docs/verification/SERIAL_PROTOTYPE.md#领航者手工-tts-播报)
- [板端验证包](../../../artifacts/board/20261128-p9-t06-tts-serial/navigator-tts-serial.tgz) · [快照 SHA-256](snapshot.sha256)
- [实板 PTY 原始日志](board-pty-final.log) · [驱动加载日志](board-load.log) · [v1 传输日志](board-transport.log) · [清理日志](board-cleanup.log)
- [Windows 回归](host-tests.log) · [ARM 交叉编译](build.log) · [应用包传输](app-final-upload.log)
