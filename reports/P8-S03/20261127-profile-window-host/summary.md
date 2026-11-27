# 串口调试界面性能 Profile 验证

在 Linux 上使用串口 PTY mock、Tk 8.6 和 Xvfb 验证。22 项 PC 端测试和 10 项 PTY 与 GUI 端到端测试全部通过。

- 导入 P1-004 领航者板实验的原始 ONNX Runtime trace，汇总 34,074 个 kernel 事件。界面按累计时间排序时，CPUExecutionProvider 下的 Conv 排在首位，累计 3,763.021 ms。导入期间仍能通过 PTY 发出状态查询并收到回复。
- 同一轮数据的基准 JSONL 得到 RTF 2.046。独立解析测试验证了 ASR、MIC、M5、Custom Op 和 HAL 的日志耗时。
- Mock 录音验证了当前连接中的 PC 往返、首次文本和定稿计时，也覆盖了导入完成后切回当前连接的操作。

本轮使用已有的板端采集文件，并验证了 PC 端面板。实体 UART、真实麦克风和新一轮板端采集未运行。

[PC 测试日志](host-final.log) · [PTY 与 GUI 日志](pty-gui-final.log) · [校验清单](manifest.json)
