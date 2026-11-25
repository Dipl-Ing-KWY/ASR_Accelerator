# P4-005 Navigator 系统实现与回放包

2026-11-25 · `xc7z020clg400-2` · Vivado 2025.2 · `deployable=false`

Navigator BD 保留 P3-004 验证的 GP0、HP0、1 GiB DDR 视图、Simple AXI DMA 地址、FCLK0 与 IRQ 接线，AXIS 两方向连接真实 M6/M7/M8 核心。GPIO 局部复位与系统 peripheral reset 同域合并，GPIO2 回读 P4 fixture `0xf6000500` 和局部复位。测试 overlay 已应用到归档的启动 DTB 副本并核对 DMA phandle、三个地址窗和 M6 SPI。[系统回放规格](../../../docs/spec/implementation/M5_P4_005_NAVIGATOR_PROJECTION_REPLAY.md) · [硬件交接核对](handoff-validation.log) · [DT overlay 核对](overlay-validation.log)

## 系统实现

| 项目 | 实际结果 |
|---|---|
| 时钟 | PS FCLK0 100 MHz |
| 布线后时序 | WNS **+0.407 ns**，WHS **+0.012 ns**，TNS 和 THS 为 0 |
| 约束覆盖 | 0 个无时钟寄存器/锁存器引脚，0 个未约束内部端点 |
| 布线与 DRC | 13,801 条可布线网络完成，布线错误 0，bitstream DRC 错误 0 |
| 资源 | 5,533 LUT、6,351 FF、64 DSP48E1、3 RAMB36E1、4 RAMB18E1 |

[时序](raw/implemented_timing.rpt) · [约束检查](raw/check_timing.rpt) · [完整时钟](raw/clocks.rpt) · [布线状态](raw/route_status.rpt) · [资源](raw/implemented_utilization.rpt) · [DRC](raw/drc.rpt)

Vivado 完成系统 bitstream 后无法从直接执行的实现流程中取得嵌入 XSA 的 bitstream。固定 XSA 已从同一工程单独导出，构建清单绑定 XSA、bitstream 及其 Linux firmware。重新打开 routed DCP 可读回相同裕量和 64 个 DSP，复核进程在打印结果后退出异常。[系统构建日志](raw/system.log) · [XSA 导出](raw/xsa-fixed.log) · [DCP 复核](raw/checkpoint.log) · [Bootgen](bootgen.log)

## 离线验证

| 范围 | 结果 | 证据 |
|---|---|---|
| 板级 RTL 桥接 | 物理地址与防别名、GPIO 回读、两条真实工作的 AXIS Golden、停止和复位恢复通过。原核心仿真入口复跑通过 | [桥接回归](bridge-rtl/simulation.log) · [核心回归](core-regression/simulation.log) |
| 旧探针兼容性 | P3 模式 RTL 回归通过，P3 默认 ARM32 模块从本轮最终共享源码重新构建通过 | [RTL](p3-regression/results.json) · [Kbuild](raw/p3-compat-kbuild-final.log) |
| ARM32 回放 | 目标内核 `6.12.40-xilinx-g31626ef92ff1` 的 ARM32 EABI5 模块构建通过。向量共 49,680 B，独立 P1-006 验证通过。模块核对向量长度及 SHA-256 后才访问寄存器和申请 DMA channel。错配头文件在 ARM32 编译期被拒绝 | [Kbuild](raw/replay-driver-kbuild-final2.log) · [错配负例](raw/replay-driver-negative-kbuild.log) · [P1-006 验证](raw/p1_006_validation.json) |
| 目标验收脚本 | 主机正例接受，错误 Golden SHA 和错误结果标记拒绝 | [验收脚本复核](../20261125-arm32-runner-parser/raw/parser_test.log) |
| 包内绑定 | 归档的 11 项校验全部通过。篡改向量和旧 P3 FPGA 固件均在发布前被拒绝 | [发布核对](package-accepted.log) · [打包负例](package-negative.log) |

回放包包含 `.bit`、固定 `.xsa`、Linux FPGA 固件、DT overlay、ARM32 模块、真实向量、脚本、`replay.env` 和校验清单。[回放包](../../../artifacts/p4-005-navigator-projection-replay-20261125.tar.gz) · [产物校验](manifest.json)

真实板级 DMA 回放、实际耗时与 G3 保持待验。目标执行顺序和入口见[回放规格](../../../docs/spec/implementation/M5_P4_005_NAVIGATOR_PROJECTION_REPLAY.md)。
