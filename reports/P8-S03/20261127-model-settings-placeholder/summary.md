# Linux 串口调试的模型与量化预留验收

Linux、Tk 8.6、Xvfb 和 pySerial 通过 22 项 PC 测试与 13 项 PTY 和 GUI 端到端测试。在窗口最小尺寸 650 × 430 检查了预留控件布局。

模型和量化方式选择器仅显示在「Linux 串口调试」，连接后保持禁用且无选项。「应用切换」保持禁用，调用按钮未在 PTY 产生串口数据。切换到「ASR 控制（PTY）」后，预留控件不可见。实机模型和量化切换属于后续板端能力接入。

[PC 测试日志](host.log) · [PTY 与 GUI 测试日志](pty-gui.log) · [布局检查](layout.log) · [校验清单](manifest.json)
