# P8-S01 阶段 A 主机验收

基线 `f85812f`，M9 串口 v0.1。完成 PC 控制台接收和人工终端、定稿保存与异步 summary stub。上位机不发送自动命令。运行于 Debian x86-64、Python 3.12 与 pySerial 3.5。

T-SER-01/02 的主机部分共 7 项通过。合成控制台夹具锁定了仓库已有领航者 CPU_ONLY 基准文本并独立比对。覆盖 UTF-8 任意切片、半行跨超时、连续消息、CRLF、16 KiB 边界与恢复、重置接收前的残帧、坏 JSON/旧模式、混流与晚到 partial。POSIX PTY 证明只有明确的人工 send 写串口，保存逐字一致，summary 在确认后开始。

真实 COM/ttyPS0、打开时 RTS/DTR、板载实麦与 PC 演示为 NOT_RUN，阶段 A 的实板验收仍待执行。复跑入口见 [操作说明](../../../docs/verification/SERIAL_PROTOTYPE.md)。
