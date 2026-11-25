# P1-003 板卡连接与 Linux 入口

2026-11-21，Windows 与 Vivado 2025.2 已通过 Digilent JTAG 读取领航者板上的 `arm_dap_0` 与 `xc7z020_1`，器件报告 `PART=xc7z020`。[探测脚本](raw/inspect_board.tcl) · [Vivado 原始日志](raw/probe.log)

| 检查 | 结果 |
|---|---|
| JTAG 目标打开、器件枚举 | PASS，Vivado 退出码 0 |
| Windows 串口枚举 | 当时无 COM 设备，检测到 Digilent JTAG USB 转换器 |
| ARM32 Linux 与 rootfs 符号检查 | BLOCKED，板卡尚未安装 Linux（用户确认） |
| T-RUNTIME-01 目标机原图、AddOne 探针与调用计数 | BLOCKED，待目标机启动并取得 Linux 登录入口 |

连接探测使用 `vivado -mode batch -source inspect_board.tcl -notrace`。脚本只读 JTAG 设备列表。Cortex-A9 程序及库已有[交叉构建记录](../20261120-armhf-final/summary.md)。Linux 启动后，依照[目标烟测步骤](../../../docs/verification/P1_003_RUNTIME_SMOKE.md#arm32-交叉构建和目标烟测)先核对 hard-float loader、`GLIBC_2.38` 与 `GLIBCXX_3.4.32`，再执行原图和探针会话。
