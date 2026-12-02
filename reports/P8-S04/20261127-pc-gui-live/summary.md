# P8-S04 Windows 工作台与领航者实机联调

2026-11-27（Europe/Berlin）。应用快照以 `codex/ps-serial-prototype` 的 `21a4e340f35a7ee39f32629f23407c461e898592` 为基准。真实板端应用沿用已验 ARM32 二进制 `dcb52ec2794ab24f6967cf5c2eb724658232137e17c80b04cef3e6ef577f13a0`。同次启动内经 COM4 维护端把 `ttyPS0` 移交给应用，COM3 使用 115200 8N1。[板端预检](raw/board-preflight.log) · [移交](raw/board-handoff.log)

| 界面操作 | 结果 |
| --- | --- |
| Linux 串口调试 → 连接、手动发送 | Windows Tk 窗口经 COM3 向 Linux shell 发送人工诊断指令，并读取唯一返回标记。[人工终端](raw/passive-terminal.txt) |
| 实体控制 → 连接、确认实例、查询 | 连接先等到 `hello`，此时开始按钮仍禁用。人工确认的 `status` 回到 `READY`，板端尚无采集目录。[实机状态](raw/physical-status.json) |
| 开始、进度和结束本轮 | 点击开始触发唯一板端会话。录音中出现非空预览，样本进度随当前会话的 `hello` 更新。点击结束本轮后在 66,896/305,835 样本处显示 `stop_pending`，板端自然采完。[GUI 状态记录](raw/gui/gui-state.jsonl) |
| 定稿、保存、总结 | GUI 收到一次 final 与一次成功终态，UTF-8 保存和板端 M4 原文逐字一致，本地 summary stub 正常显示。[界面结果](raw/gui/result.json) · [独立核对](verification.json) |
| 断开、重连和状态复核 | 在 GUI 主动断开并重新打开，实例相同，重新确认前开始按钮禁用。未重发命令或启动录音；查询返回 `READY`，只有一份板端采集目录。[物理串口收发](raw/gui/wire.jsonl) · [独立核对](verification.json) |

板端实测 HP1 物理中断 224 次，16 kHz 推理接收 305,835 样本，录音中 M4 输出 14 条非空中间结果。内核记录停止安全，驱动卸载，设备节点消失。通过 COM4 提取板端诊断归档并校验 SHA-256。录音本体保留在板端 RAM。[归档校验](raw/com4-board-archive-check.log)

主机执行 `python -m unittest discover -s tests/ps_only/serial_app -p 'test_*.py'`，`PYTHONPATH` 包含仓库根和 `scripts/host`。实体 GUI 执行入口为 `python tests/end_to_end/serial_app/test_navigator_gui_board.py --port COM3 --output <new-run-dir> --speaker-wav <wav>`，先比对显示的应用实例再进行按钮回归。完成后保留板端应用空闲和 COM4 维护，Windows 工作台以实体串口模式预选 COM3，待操作者确认。启动文件验证保持原样。跨重启和实体 USB 拔线回归未在本轮执行。[套件结果](raw/windows-host.log) · [快照](snapshot.sha256)
