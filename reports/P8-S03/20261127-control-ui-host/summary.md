# P8-S03 串口 PC 控制窗口主机验收

基线 `92be0e3`，M9 串口 v0.1。新增 Python Tk 控制窗口及 Stage B 协议状态。人工核对实例并收到匹配的 status 回复后开放控制。一次一个命令，超时、实例改变或异常帧时撤销控制并按提示重新同步。结束本轮显示 stop_pending，正常定稿与后台总结分别标记会话身份。

串口读、串口写、界面、保存和总结各自执行。默认总结使用延迟的本地 stub；同一实例及会话一次自动调用，需要完整非空定稿与 READY/COMPLETED。保存保留 UTF-8 原文，经同目录临时文件完整写入后登记，不覆盖已有路径。界面仅接 Linux PTY，可以内置启动现有 C++ mock。

Debian Linux、系统 Python 3.13 与 Tk 8.6、Noto Sans CJK SC / Xvfb、pySerial 3.5。14 项主机测试与 10 项 PTY/窗口联调通过。窗口试验覆盖查询和延迟总结并行、总结失败后手动重试、覆盖保护与保存重试、采集中关闭窗口与重新确认。已实际检查中文界面显示。T-SER-03/05 获得主机/合成实现证据。

[操作与复跑入口](../../../docs/verification/SERIAL_PROTOTYPE.md#阶段-b-pc-控制窗口)。真实模型服务、物理 COM/UART 和领航者实麦未执行，P8-S04 继续按 [Issue #12](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/12) 验收。
