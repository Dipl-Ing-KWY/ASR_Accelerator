# P8-S04 上位机实麦交互复测

2026-11-27，在领航者 XC7Z020 与 Windows 上验证。代码基准 `21a4e34` 加本地上位机改动，板端继续使用现有 `asr-lab-v1-r2`，COM4 查询确认应用 PID `1396`。复跑入口为 `tests/end_to_end/serial_app/test_navigator_gui_board.py`，使用 `--port COM3 --allow-prior-capture --speaker-wav build/board/mic16-input-r1/stimulus-louder.wav`。第二轮通过 `--history-db` 复用首轮测试数据库。

| 验证项 | 实测结果 | 证据 |
| --- | --- | --- |
| 开始提示和状态查询 | 两轮均显示请求未确认、板端准备、录音转录、自然收尾。状态刷新回报 `READY`，没有触发录音。 | [首轮界面状态](raw/gui-live-r3/gui-state.jsonl)、[第二轮界面状态](raw/gui-second/gui-state.jsonl) |
| 实麦与保存 | 同一板端实例的 `s4`、`s5` 按固定窗口执行。两轮均有非空预览，各收到一次 final，导出与 UART 文本一致。 | [s4 验收](raw/gui-live-r3/result.json)、[s5 验收](raw/gui-second/result.json) |
| 会话历史 | 第二轮开始及进行中仍可查看 `s4`。关闭测试窗再重开可加载两轮，选择 `s4` 后用「保存定稿」逐字核对。总结控件已隐藏。 | [重开及历史导出](raw/history-reopened.log) |
| 本机回归 | `PYTHONPATH=scripts/host` 下运行 `python -m unittest discover -s tests/ps_only/serial_app -v`，22 通过，POSIX PTY 用例在 Windows 跳过。 | [测试输出](raw/ps-serial-tests.log) |

板端仍为固定 305,835 样本、16 kHz 的实麦模式。上一轮 ARM32 取证显示识别器创建为 16.646 秒，DMA 在创建结束约 2.3 毫秒后启动。实际缩短准备时间跟踪于 [Issue #15](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/15)。从厂商底板原理图 V3.9 的 `ETH&SD&AUDIO.SchDoc` 核对了独立 `LINE_IN` 到 ES8388 `LIN2/RIN2` 的路径，板载 MIC1 接 `LIN1/RIN1`。可配置时长、持续实麦及外部输入切换待板端实现和实测，见 [Issue #16](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/16)。
