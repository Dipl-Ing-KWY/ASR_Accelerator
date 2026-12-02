# P8-S04 领航者串口应用实机验证

2026-11-27（Europe/Berlin）。本地 `main` 快进至 `f85812f81337460b5f8e29cd6d286bb9e441e294`，串口应用取 `codex/ps-serial-prototype` 的 `21a4e340f35a7ee39f32629f23407c461e898592`。M9 串口 v0.1 的 SHA-256 为 `cc2166812fd70c8eeabb92d5b64ac2f0713fdf19c018c90f6addba7f607e30e5`。使用 XC7Z020、`6.12.40-xilinx-g31626ef92ff1`、Windows COM3 ↔ `ttyPS0`（115200 8N1，无流控）。本次试验 `deployable=false`。

| 子项 | 结果 | 证据 |
| --- | --- | --- |
| T-SER-01/02 阶段 A 实麦与人工确认 | PASS | 完整 30 条 partial 和唯一 final 经 UART 到达 PC，与板端输出和同 PCM 回放逐条对照通过。PC 保存原始 UTF-8 文本后执行一次手动 summary stub。 [判据结果](verification.json) · [总结](pc-summary.log) |
| Windows host 现有 PC 测试 | PASS | 共 22 项，21 项通过，1 项 POSIX 用例跳过。运行时 `PYTHONPATH` 包含仓库根和 `scripts/host`。本轮未复跑桌面 GUI。[独立运行](../../../build/tests/P8-SERIAL-HOST-20261127/summary.md) · [复测](raw/windows-host.log) |
| Linux host 阶段 B mock | PASS | 在 Ubuntu 22.04 链接并运行 7 项独立 PTY 测试，覆盖分帧、命令限制、会话、断开和失败路径。[日志](raw/linux-build-and-pty.log) |
| 阶段 B 目标 ARM32 mock | PASS | PetaLinux 工具链生成 ARM EABI5 hard-float ELF。板上加载二进制，打开 `/dev/pts` 运行 `hello` → `start` → `final` → `READY/COMPLETED`，板上的 C 探针验证完整中文 final。[日志](raw/arm-pty-smoke-board.log) |
| T-SER-04/06 阶段 B 物理 UART、实麦控制与跨重启移交 | BLOCKED | 唯一实际枚举的 `/dev/ttyPS0` 同时承载 kernel console 和自动登录 shell。当前板只有 loopback/SIT 接口，没有已验证的第二管理通道。阶段 B 二进制限 `/dev/pts` 且拒绝直接使用 `ttyPS0`。启动配置、控制台和 SD 文件保留原状态。[平台证据](raw/arm32-board-preflight.log) · [Issue #12](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/12) |

## 阶段 A 口径与实测

采用先前验证的联合镜像和 Audio SG 驱动，沿用 SD 卡固定 Zipformer Small INT8 原模型，ORT `CPU_ONLY` 双线程。音频经 48 kHz PCM32LE 到 16 kHz，再走 M4 流式识别。原始 JSONL 同时保存在板端并经 COM3 传到 PC；独立检查器比较所有 JSON 字段，回放对照排除各次单调时钟字段后逐事件一致。

- 224 个 HP1 period、917,504 个输入样本，重采样后 305,835 样本。HP1 增加 224 次物理中断，两个 HP0 DMA 中断均无增量。
- 板端采集 19.117 s，首条非空结果在开录后 2.780 s。录音中非空结果 18 条，文本变化 14 次。音频源关闭后 9.602 s 发布唯一 final。
- 正常停止日志明确 `safe=1 result=0`，模块卸载且设备节点消失。UART 打开、关闭和后续 mock 加载前后 boot ID 一致，观察到的 RTS/DTR 开启动作没有复位板卡。试验结束时联合 FPGA 镜像临时留在 RAM，实验驱动已卸载。
- 第一次运行的 Windows 打包文件在板端缺执行位，子进程未启动采集。补执行权限后，第二轮完成录音但默认扬声器静音，输出为空。第三轮临时解除静音并使用已有语音夹具，通过完整验收，随后恢复原音量及静音。运行脚本新增执行位预检，另行上板证实缺权限返回 126，未创建采集目录或装载驱动。[初次进程日志](raw/pc-capture.log) · [正式轮](raw/pc-capture-r3.log) · [声卡状态](raw/speaker-r3.log) · [预检负例](raw/preflight-guard.log)

## 复跑与交接

板端按 [bundle.sha256](bundle.sha256) 阶段性装入固件及配套的 projection/audio overlay，脚本启动前核对模块空闲、目标内核与实际 DMA provider。将可执行文件设为 `0755`，准备独立新目录。串口显式运行 `sh /tmp/p8_s04_console_r1/run.sh /tmp/p8_s04_console_r1 /tmp/p8_s04_serial_capture_r3`。PC 使用 [采集入口](../../../tests/end_to_end/serial_app/capture_navigator_console.py) 的 `--port COM3 --board-command ... --speaker-wav ... --output ...`，收到完整结果后保存，再执行 [独立检查器](../../../tests/end_to_end/serial_app/check_navigator_console.py) 的 `BOARD_DIR PC_DIR --boot-id PRE_RUN_ID`。板端并行保存的诊断、IRQ、回放和独立判据原始证据在本目录 `raw/`，录音本体留在板端临时目录并由 SHA-256 绑定。板端的命令、日志哈希和 PC 脚本校验见 [snapshot.sha256](snapshot.sha256)。

ARM32 mock 复用 `scripts/build/build_serial_prototype.sh`，`CXX` 指向已有 PetaLinux SDK wrapper，`SERIAL_JSON_INCLUDE` 指向固定的 nlohmann/json 3.11.3 头文件。Windows 通过 UART 上传 SHA 校验后的 ELF。基础 rootfs 单独加载缺 `libstdc++.so.6`，使用已验证 SD runtime 的 `libstdc++.so.6`、`libgcc_s.so.1` 并显式设置 `LD_LIBRARY_PATH` 后通过。使用 [ARM32 检查入口](../../../tests/end_to_end/serial_app/arm_pty_smoke.c) 让目标进程只访问临时 PTY，物理 UART 继续属于控制台。阶段 B 正式部署仍需先验证独立维护路径和可恢复切换，再在清洁 UART 上接入真实有限源。当前没有改变阶段 B 产品运行逻辑、默认模型或底层停止策略。
