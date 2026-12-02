# P8-S02 阶段 B 主机 mock 验收

基线 `cde0ba3`，M9 串口 v0.1。交付 C++ 串口控制程序、raw PTY 收发、三命令、有限窗口生命周期和 [serial_v1 schema](../../../docs/spec/schemas/serial_v1.schema.json)。主机 profile 为 `mock_finite_1s`，采集和结果均为合成数据，`deployable=false`。

- T-SER-02/03/04 主机 PTY 7 项通过。覆盖 1 KiB 命令与 16 KiB 帧分界、坏帧恢复、CRLF、UTF-8、版本/实例、并发、错误会话和同一实例的连续两轮。正常 stop 仅置 pending，final 先于 READY/COMPLETED。源和清理故障不报成功，超长字幕不截断，超长预览状态可见。
- 独立非阻塞 pipe 测试通过短写、5 秒超时、有界队列的终态预留和 2 Hz 最新预览。断开 PTY 时，本地只记录当前 mock 有限源结束。该证据不包含 USB/UART 的物理行为。
- Debian GCC 14.2 / nlohmann/json 3.11.3 主机构建通过。Debian armhf 头文件下，两份 C++ 源通过 Cortex-A9 hard-float 对象编译。领航者 PetaLinux 目标链接、加载和运行均为 NOT_RUN。

[P8-S02 复跑入口](../../../docs/verification/SERIAL_PROTOTYPE.md#阶段-b-主机-mock)。后续工作包括阶段 B 的 PC 控制界面和真实 ASR 适配。实际 UART 独占、恢复步骤与板测由 [Issue #12](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/12) 跟踪。
