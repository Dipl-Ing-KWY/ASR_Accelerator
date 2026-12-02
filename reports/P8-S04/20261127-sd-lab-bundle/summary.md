# P8-S04 SD 调试包与日常启动

2026-11-27（Europe/Berlin），在领航者 XC7Z020 上将已板测的应用、音频固件、驱动和初始化脚本安装到 SD 卡启动分区的 `asr-lab-v1/`。该目录是调试数据，`BOOT.BIN`、`boot.scr` 和 `image.ub` 的安装前后 SHA-256 一致。安装对独立临时目录做校验、同步写盘并发布，随后从 SD 安装目录读回核对七个文件的 SHA-256。[板端安装与校验](raw/install-readback.log)

PC 日常使用 `scripts/host/start_navigator_serial_lab.ps1 -Action Open`。它只打开或复用实体串口工作台，等待操作者连接。板端已在同次启动中运行时，关闭、重开及重新连接 PC 工作台可以复用板端应用。

冷启动使用 `scripts/host/start_navigator_serial_lab.ps1 -Action Bootstrap -ColdStart`。它经原 COM3 shell 运行 SD 启动脚本的 `prepare`，等待用户插上 USB Slave，再经独立维护口执行 `start` 和打开上位机。继续沿用独立维护已配置、内核控制台移交和无活动 DMA 的检查。现场可使用 `Status` 查看，确知业务端已经停发时可显式执行 `Restore -HostTxStopped`。

本轮确认了 SD 安装、启动文件哈希、目标 BusyBox `sh -n` 和只读 `status`。Windows 端检查 PowerShell 脚本语法与启动参数，并验证 `Open` 能识别现有窗口。SD 资产已保存；本轮结束板端仍是原控制台，未重新上电或跑完整冷启动演练。跨重启隔离和 USB 自启沿用 [Issue #12](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/12) 和 [Issue #13](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/13)。[日常操作入口](../../../docs/verification/SERIAL_PROTOTYPE.md#日常启动) · [文件校验](snapshot.sha256)
