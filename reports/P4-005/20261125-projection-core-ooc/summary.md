# P4-005 Navigator 投影核心离线实现

2026-11-25 · Vivado 2025.2 · `xc7z020clg400-2` · OOC 约束 `clk_compute=10 ns` · `deployable=false`

8×8 投影工作层显式设置乘积映射为 DSP。投影核心的算术和握手由与综合源码一致的 [RTL 回归](../../P4-004/20261125-navigator-projection-core/final-rtl/manifest.json) 验证。

## 综合资源

| 联合核心 | 总 LUT | FF | DSP48E1 | RAMB36E1 | RAMB18E1 |
|---|---:|---:|---:|---:|---:|
| 首次综合的默认乘法映射 | 10,545 | 5,063 | 0 | 1 | 2 |
| 8×8 投影固定 DSP 映射，分片调整前 | 2,974 | 2,446 | 64 | 1 | 2 |
| 最终分片与计数器 RTL | 2,668 | 2,451 | 64 | 1 | 2 |

[默认映射综合报告](raw/lut_baseline_synthesis_utilization.rpt) · [首次 DSP 综合报告](raw/before_boundary_synthesis_utilization.rpt) · [最终综合报告](raw/synthesis_utilization.rpt)

## K 分片边界

首次 DSP 布线的 WNS 为 −0.624 ns，TNS 为 −326.163 ns。最差建立路径由 `k0_q[6]` 经末片比较到 A bank 写使能。修订在接受工作及合法的非末片响应时更新剩余 K 和下一片的末片标志。结果对支持的 4,096 种 K 值逐片对照原公式，共验证 133,120 片。供数、结果和控制面回归使用原来的时序判据。[修订前时序](raw/before_boundary_routed_timing.rpt) · [计算等价校验](raw/slice_boundary_equivalence.log) · [供数回归](../../P4-003/20261125-m7-result-tx/slice-feed/simulation.log)

分片调整后 WNS 为 −0.247 ns，TNS 为 −1.019 ns，剩 6 个失败端点。最差路径经过 M6 的字节计数器。Vivado 物理优化在保存候选前异常退出，随后将 TKEEP 的有效字节先累加为每拍小计，再执行一次宽位加法，由实际握手选取结果。饱和和有效字节语义通过新增边界检查，现有 M6、探针和联合核心仿真均通过。[计数器调整前时序](raw/before_counter_routed_timing.rpt) · [物理优化日志](raw/post_route_physopt.log) · [M6 回归](../../P4-004/20261125-navigator-projection-core/m6-accepted/results.json)

## 最终布线

10 ns 核心内部建立和保持约束均满足。WNS 为 **+0.146 ns**，WHS 为 **+0.066 ns**，TNS 和 THS 均为 0。7,528 个可布线网络全部完成，布线错误为 0。布线后使用 2,607 LUT、2,446 FF、64 DSP48E1、1 RAMB36E1 和 2 RAMB18E1。[布线状态](raw/route_status.rpt) · [时序报告](raw/routed_timing.rpt) · [资源报告](raw/routed_utilization.rpt)

Vivado 写出报告和 DCP 后在退出时出现访问异常。独立进程重新打开 DCP，复核了 64 个 DSP48E1 以及相同的建立和保持时序裕量。[构建日志](raw/vivado.log) · [检查点复核](raw/checkpoint.log) · [源文件与产物校验](manifest.json)

## 复跑边界

[`implement_projection_ooc.tcl`](../../../scripts/build/implement_projection_ooc.tcl) 的参数依次为 P1-006 `reference_constants.sv`、目标器件、时钟周期及生成的 `m6_control_params_pkg.sv`。生成步骤可从联合验证的 [命令清单](../../P4-004/20261125-navigator-projection-core/final-rtl/manifest.json) 复用。本机采用 Vivado 进程级启动路径和单线程重试。完整命令见 [原始命令](raw/command.ps1.txt) 和 [Tcl 启动脚本](raw/native-env.tcl)。检查点存于 `build/m7/projection-ooc-final-retry/`。

OOC 只约束核心时钟。系统 BD、时钟源插入、控制及 DMA 接口外部路径、部署 bitstream 和板测属于系统集成验收。
