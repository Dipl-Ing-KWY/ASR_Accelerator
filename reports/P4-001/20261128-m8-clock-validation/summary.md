# 16×32 W4A8 频率与板测验证

对象为 `xc7z020clg400-2` 的 16×32 广播阵列，`DSP_ROWS=12`，双路 W4A8，`MAX_SLICE_K=64`，`MAX_TOTAL_K=4096`。板测配置是独立算术自测，标记为 `deployable=false`。

本轮直接载入 [160 MHz 综合比较](../20261128-m8-clock160/summary.md) 的优化检查点。四个源文件与 [综合记录的 SHA-256](../20261128-m8-clock160/raw/optimized/inputs.json) 一致。原 OOC 约束只有 `clk_compute`，检查报告列出了 730 个无输入延时端口与 161 个无输出延时端口，内部未约束端点为 0。建立和保持结果按这组约束解释。[综合约束覆盖](../20261128-m8-clock160/raw/optimized/m8_timing_summary.rpt)

## 160 MHz 独立布局布线

| 阶段 | Setup WNS（ns） | Setup TNS（ns） | Hold WHS（ns） |
|---|---:|---:|---:|
| 综合 | +0.334 | 0.000 | +0.183 |
| 布局 | −2.248 | −21053.012 | +0.212 |
| 布线 | −2.012 | −27915.477 | +0.161 |

37,221 个可布线网络全部完成，布线错误为 0。布线后保留 192 个 DSP48E1，使用 26,701 LUT 和 19,311 FF。160 MHz 建立时间验收失败，保持时间无违例。最慢路径为 `cfg_q_reg[5]` 至 `rows[6].cols[8].acc_reg[24]/CE`，数据延时 8.019 ns，其中布线 6.074 ns。主要瓶颈是描述符校验到阵列累加使能的路径。按当前布线估算零裕量周期约为 8.262 ns（约 121 MHz），完整板级时钟和接口需单独核验。[布局时序](raw/routed/placed_timing.rpt) · [布线状态](raw/routed/route_status.rpt) · [布线时序](raw/routed/routed_timing.rpt) · [最慢路径](raw/routed/routed_paths.rpt) · [资源](raw/routed/routed_utilization.rpt) · [时序问题 #17](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/17)

同一综合网表重新施加 6.250、6.061 和 5.882 ns 约束，建立 WNS 分别为 +0.334、+0.145 和 −0.034 ns。仅作边界敏感性检查的 160 MHz 示例 I/O 预算使用同钟最大输入/输出延时各 1 ns、最小延时各 0 ns，得到建立 WNS +0.031 ns、保持 WHS −0.276 ns。此预算未定义实际板级接口时序。[160 MHz](raw/sweep/timing_160mhz.rpt) · [165 MHz](raw/sweep/timing_165mhz.rpt) · [170 MHz](raw/sweep/timing_170mhz.rpt) · [示例 I/O 预算](raw/sweep/timing_160mhz_io_1ns.rpt)

## 真实向量回放

独立核验重新从冻结 ONNX 和 P1-005 激活生成 4 个 16×32 work，向量与已有记录逐字节一致。OUT/FFN3 各有两个 work，每个含 512 个结果。稳态和每四拍允许一次结果握手的回放分别完成 2,048 次精确比较，检查值、坐标、标签、末项、背压保持和分片响应。配对乘法的 130,816 个独立穷举用例也通过。[独立回放报告](raw/replay/summary.md) · [输入与命令](raw/replay/result.json)

原测试平台固定等待 2,000 拍，在背压模式只能收 500 项。仓库测试平台现在以实际结果数 × 就绪间隔加排空与对齐周期计算等待上限，并保留原 2,000 拍下限。输入、输出背压和比较判据沿用原行为。修订后重新编译、完整回放 4 个 work 通过，稳态双 OUT 双 FFN3 合计 8,959 拍，背压合计 21,627 拍。[原始背压日志](raw/replay/simulation_stressed.log) · [修订后的完整背压回放](raw/replay/full_stressed.log)

## 板测自检

JTAG 已枚举目标 FPGA。独立 VIO 工程使用 Navigator 板载 50 MHz 时钟与 MMCM，合成输入覆盖全部 16 行、32 列，K=3 按 2+1 分片。行为仿真 524 拍完成，512 个整数结果和坐标逐项通过，签名 `4D385734`。[JTAG 扫描](raw/jtag_discovery.log) · [自检仿真](raw/board-behavior/simulation.log) · [整数 Golden](raw/board-behavior/golden.csv)

第一次实现因 Windows 下 Vivado 调试核临时路径超过 146 字符中止。将已生成的实现脚本放在较短的工作目录运行，继续使用原综合和 VIO 检查点。构建入口的默认工程名和子目录也已缩短。[首次实现日志](raw/board-100/initial_impl_path_limit.log)

100 MHz 独立自检工程布线通过。37,403 个可布线网络全部完成，保留 192 个 DSP48E1，建立 WNS +0.114 ns，保持 WHS +0.040 ns。该网表留作物理参考，后续以 160 MHz RTL 为优化目标。100 MHz 工程未生成 bitstream，也未执行 JTAG 下载。[板级时序](raw/board-100/timing_summary.rpt) · [布线状态](raw/board-100/route_status.rpt) · [DRC](raw/board-100/drc.rpt)

## 复跑入口

在 Windows 项目根运行 `powershell -File reports/P4-001/20261128-m8-clock-validation/raw/run_checks.ps1 -Check route`。`-Check sweep` 复核相同综合网表的频率和示例 I/O 预算，`-Check probe` 枚举 JTAG 设备。Vivado 检查点和运行工作目录位于 `build/pl/20261128-m8-clock-validation/`。[启动脚本](raw/run_checks.ps1)
