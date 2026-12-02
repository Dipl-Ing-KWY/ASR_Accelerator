# P9-T06 实体 UART 一键启动修复

USB3320 ULPI 检查通过后 Windows 枚举 COM3、COM4。用户首轮一键启动完成了 `P8_UART_EXCLUSIVE_READY`，随后报 TTS 服务启动失败。经 COM4 查询，进程 1199 实际仍在运行，stderr 为空，COM3 已移交。Linux 将 `/tmp/p9_serial_voice/navigator_tts_serial` 解析成 `/var/volatile/tmp/p9_serial_voice/navigator_tts_serial`，旧启动脚本直接比较了两个不同写法的路径。新脚本将期望路径规范化后再核对 `/proc/<pid>/exe`。

更新板内脚本后，经 COM4 依次执行 `Restore`、`Start` 和 `Status`。板端返回 `P9_TTS_SERIAL_RESTORED`、`P9_TTS_SERIAL_STARTED pid=2301` 和 `P9_TTS_SERIAL_RUNNING pid=2301`，`ttyPS0_console=N`。

Windows 通过实体 COM3 收到 v2 `READY` 和 `tts_speak`，经 `VoiceSession` 提交「你好，一键播报测试。」。板端受理后依次报告 `SYNTHESIZING`、`PLAYING`、`DRAINING`、`COMPLETED`。终态确认输出 78,336 帧，`partial_played=false`、`resources_safe=true`，随后再次报告 `READY`。

Windows 串口回归 27 项通过，1 项跳过。新包的两个内部清单及启动脚本与源文件匹配。[修复版验证包](../../../artifacts/board/20261128-p9-t06-tts-serial-r2/navigator-tts-serial.tar)

Windows 工作台已打开并自动占用 COM3。通过 COM4 大批量更新 SD 时，Windows 报串口写入超时，拔插 USB Slave 后短命令仍然超时。SD 上保留已验证的旧版包。一键入口增加小体积增量升级，校验旧包并生成 SHA-256 为 `b92a95946c76502d1e7d6e7cc7a864c58b26bf717f20b04708ee8c730df18098` 的新包。使用旧包副本执行升级脚本，两份归档的 SHA-256 均与交付包一致。升级仍待下一次实板冷启动验证。
