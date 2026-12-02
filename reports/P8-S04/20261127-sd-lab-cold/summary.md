# P8-S04 SD Bootstrap 冷启动联调

2026-11-27 在领航者 XC7Z020 上实测通过。代码基准 `21a4e34`，叠加本地 SD 应用启动脚本。`asr-lab-v1-r2` 包 SHA-256 为 `baf686f522113f1fb9301ce4355bf1c86d716d36a8749ebcb096a29668c7488f`，板端 `serial_app` SHA-256 为 `dcb52ec2794ab24f6967cf5c2eb724658232137e17c80b04cef3e6ef577f13a0`。

| 验收项 | 实测结果 | 证据 |
| --- | --- | --- |
| 冷启动 | 拔下 USB Slave 维护线后断电再上电。Linux boot ID 由 `025ec3f2-de50-4b34-8469-a998d4b2e226` 变为 `2d35ee6b-a7f8-429b-b91e-e63396be35d5`。 | [断电前](raw/pre-cold.log)、[冷启动串口](raw/cold-passive.log)、[新 boot ID](raw/com4-status.log) |
| Bootstrap 和维护 | 执行 `scripts/host/start_navigator_serial_lab.ps1 -Action Bootstrap -ColdStart`。USB3320 检查通过，插回维护线后 Windows 枚举 COM4。经 `/dev/ttyGS0` 从 SD 启动应用，COM3 完成控制台交接。 | [Bootstrap](raw/bootstrap.log)、[COM4 状态](raw/com4-status.log) |
| COM3 实麦 | 使用 `test_navigator_gui_board.py` 控制实际 Tk 窗口，电脑扬声器向板载麦克风播放测试语音。双线程 `CPU_ONLY` 处理 305,835 样本，HP1 音频 DMA 中断增加 224 次。板端有 18 条非空中间结果，COM3 仅收到一次 final，界面显示和保存的定稿均与板端输出一致。 | [GUI 结果](raw/gui/result.json)、[定稿](raw/gui/final.txt)、[板端证据校验](raw/com4-archive-check.log) |
| 关闭重开 | 首个测试 GUI 进程退出后，新 Tk 进程仅发送 `status`，连回同一应用实例并维持 `READY` 5 秒。板端 PID 和进程启动时刻一致，采集数仍为一轮。 | [重开结果](raw/gui-reopened/result.json)、[重开前](raw/board-before-gui.log)、[重开后](raw/board-after-reopen.log) |
| 原 SD 启动镜像 | `BOOT.BIN`、`boot.scr`、`image.ub` 的 SHA-256 在断电前、Bootstrap 后和 GUI 重开后均一致。 | [联合验收](raw/verification.json) |

首次 Bootstrap 在 `mktemp` 处失败，USB overlay 尚未创建。调整脚本使临时文件模板以 `XXXXXX` 结尾，通过串口更新 SD 应用目录内的启动脚本和校验清单，在同一次冷启动中重试通过。原始错误和更新校验分别记录在 [首次 Bootstrap](raw/bootstrap-initial-failure.log) 和 [安装回读](raw/r2-install.log)。

本次验收覆盖从原镜像冷启动后手动运行 Bootstrap，以及同一次启动内关闭和重开上位机。断电后自动启动应用和维护线持续插接时的冷启动恢复仍未验收。
