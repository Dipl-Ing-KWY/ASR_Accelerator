# P8-S04 领航者阶段 B 维护、串口移交与实麦验收

2026-11-27（Europe/Berlin）。实验基于 `codex/ps-serial-prototype` 的 `21a4e340f35a7ee39f32629f23407c461e898592` 和本地实现快照。M9 串口规格 v0.1 的 SHA-256 为 `cc2166812fd70c8eeabb92d5b64ac2f0713fdf19c018c90f6addba7f607e30e5`。领航者 V2 XC7Z020，PetaLinux `6.12.40-xilinx-g31626ef92ff1`，业务 UART 为 Windows COM3 / `ttyPS0`，115200 8N1。实验配置 `deployable=false`。

## 独立维护与回退

| 试验 | 结果与证据 |
| --- | --- |
| 独立维护 | USB Slave 使用 P4 Slave 接法。板端 USB3320 通过 ULPI 完整性检查并出现 `ci_hdrc.0`。Windows COM4 对应 `/dev/ttyGS0`，状态为 `configured`。保持 COM3 控制台时从 COM4 执行随机挑战并取得相同 boot ID；随后通过 COM4 上传音频和应用包，逐件核验哈希。[独立挑战](raw/acm-independent.log) · [音频阶段](raw/audio-stage-via-acm.log) |
| 回退演练 | 从 COM4 暂停 PS0 登录规则，核对旧 shell 和文件描述符已退出。通过 sysfs 注销并重新注册内核控制台，恢复原 tty 属性及 `inittab` SHA-256，重新从 COM3 登录。boot ID 一致。[释放](raw/handoff-rehearsal-release.log) · [恢复](raw/handoff-rehearsal-restore.log) · [COM3 登录](raw/handoff-rehearsal-com3.log) |
| 正式移交 | ARM32 应用在 console 仍注册时拒绝打开目标 UART。从 COM4 再次释放后，`ttyPS0/console=N`，`/proc/consoles` 无 `ttyPS0`，`/dev/console` 无有效路由。向 `/dev/kmsg` 写入受控标记，COM4 可读到，COM3 以只读方式观察到零字节。随后启动实际有限 MIC 服务。[启动门禁](raw/final-target-stage.log) · [独占检查](raw/actual-handoff-release.log) · [内核日志探针](raw/isolation-kmsg.log) |
| 试验结束恢复 | 自然完成全部采集后确认音频和投影设备节点均消失。停止串口应用，经 COM4 恢复原 `inittab` 和 console。COM3 登录回到原 root shell，COM4 保持本次启动内可用。[COM4 恢复](raw/final-restore-via-acm.log) · [COM3 复核](raw/final-com3-restored.log) |

当前 SD `BOOT.BIN`、`boot.scr` 和 `image.ub` 未改动。现有启动仍由 U-Boot、earlycon 和登录 shell 使用 COM3。因此本轮完成同次启动内的独占、运行和回退；专用启动镜像、冷/暖重启期间的 UART 输入隔离及维护自启动待验。[Issue #12](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/12)

## 实体 UART 与有限实麦

采用既有联合镜像及 Audio SG 采集，固定 Zipformer INT8 原模型，ORT `CPU_ONLY` 双线程。两个正常会话 S1、S2 由 PC 对实体 COM3 各发一次 `start` 和在采集中的一次 `stop`。停止回包为 `stop_pending=true`，保留完整有限窗口。板端在各轮录音中分别发布 19 和 18 条非空 M4 partial，PC 也收到非空预览。两轮均收到唯一完整 final 和成功终态，PC 保存文件逐字匹配板端 M4 原文。每轮 224 个 HP1 物理 IRQ，48 kHz 原始输入 917,504 样本，16 kHz 推理输入 305,835 样本。驱动的停止判据为 `safe=1 result=0`，子进程在卸载后才以 0 退出。[PC 两轮运行](raw/pc-finite-rounds.log) · [判据](verification.json)

独立维护口在 S5 实际采集开始后触发 PC 提示音。用户拔下原 USB_UART，Windows 观测到 COM3 消失。此时 COM4 仍确认 S5 音频设备在工作，HP1 已记录第 37 段且未到 `SOURCE_CLOSED`；板卡未重启。插回后 PC 收到同一个应用实例的 `hello`，只查询 `status`，随后连续三次 `hello` 处于 `READY` 且没有活动 session。S5 在板端自然完成同样的 224 个 period 和安全卸载。独立检查核对 PC 发帧、板端进程日志和全部 capture 目录，重连后新增录音为 0。[录音中拔线证据](raw/unplug-board-live-r3.log) · [重连日志](raw/pc-disconnect-r3.log) · [判据](verification.json)

S3 未在主机观测窗口内看到 COM3 设备消失。S4 的 Windows 读操作先于 `RUNNING` 取证便失效，未能确认拔线时的采集状态。两轮均在板端自然收尾。S5 由 COM4 的实际采集窗口约束拔线时序，作为正式断线证据；该轮的音频以提示音和环境声为主，板端 final 为空文本。阶段 B 当前 PC 硬件测试通过独立协议脚本执行，桌面 GUI 的物理串口接入未纳入本次验证。

## 实现、构建与取证入口

- `scripts/build/build_serial_prototype.sh` 新增实际有限子进程 TU。`--mic-finite CONFIG /dev/pts/N` 保留宿主测试通路；`--mic-uart-lab CONFIG` 限本次启动、指定硬件 UART 和已配置维护口。固定 helper 以直接 `exec` 启动，M4 JSONL、应用控制帧和诊断分开。真实 M4 `samples` 必须单调，final 必须等于固定窗口；成功终态须等 stdout EOF、完整 final 和经 helper 确认的清理退出。
- PetaLinux 用户态使用上轮已验 SD runtime。最终 ARM32 应用 SHA-256 为 `dcb52ec2794ab24f6967cf5c2eb724658232137e17c80b04cef3e6ef577f13a0`。Ubuntu 重新运行 7 项旧 mock PTY 和 3 项新 real-helper PTY 用例。覆盖两会话、自然停止、断线、清理故障和错误 final 样本数。[最终构建](raw/uart-runtime-final-build.log) · [独立 R2 验证](raw/real-pty-verification.log)
- 物理验收使用 [板端有限源](../../../tests/end_to_end/serial_app/run_navigator_serial_helper.sh)、[移交与恢复脚本](../../../tests/end_to_end/serial_app/navigator_uart_lab_handoff.sh)、[PC 驱动](../../../tests/end_to_end/serial_app/check_navigator_uart_live.py) 和 [独立检查器](../../../tests/end_to_end/serial_app/verify_navigator_uart_evidence.py)。采集原始 PCM 留在板端临时目录，M4、DMA、PC 证据经已恢复的 COM3 下载并校验。通过 COM4 直接下载二进制归档的一次尝试发生短传输，COM4 的命令通道及向板端上传已通过。[归档下载](raw/board-evidence-com3.log) · [验证快照](snapshot.sha256)
- 带 USB Slave 线冷启动时一次 ULPI 探测超时。移除当时的临时 overlay 导致 `ulpi_phy_remove` 内核异常，需主电源重新上电。成功轮先拔线冷启动，临时装入 USB 配置并通过 ULPI 完整性检查，再插回数据线。当前 USB overlay 留在本次启动，相关风险继续登记。[Issue #13](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/13) · [异常原始记录](raw/slave-overlay-reprobe.log)
