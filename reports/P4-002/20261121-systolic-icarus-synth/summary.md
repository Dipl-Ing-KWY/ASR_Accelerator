# P4-002 脉动阵列原型验收

2026-11-21，`m8-os-systolic-synthetic-v1`，`deployable=false`。覆盖 M8.S01–S06 原型子项和 T-COMPUTE-01/02/03 的整数与接口部分。需求 ID、输入/profile 与源码 SHA-256、工具、命令、退出码和原始日志在各次 `manifest.json` 中。[原型规格](../../../docs/spec/implementation/M8_SYSTOLIC_PROTOTYPE.md) · [合成验证配置](../../../configs/verification/m8_systolic_synthetic.json)

| 检查 | 证据 |
|---|---|
| Icarus 12.0 独立整数参考 | 13/13 PASS。[复跑清单](../20261121-systolic-iverilog-scoreboard/manifest.json) |
| Vivado XSim 2025.2 交叉复跑 | 13/13 PASS。[复跑清单](../20261121-systolic-xsim-scoreboard/manifest.json) |
| XC7Z020CLG400-2 4×4 OOC 综合 | 退出码 0，2,490 LUT、1,221 FF、0 DSP48E1、0 BRAM。10 ns 探索约束下综合 WNS 为 +2.406 ns。[清单](manifest.json) · [资源](raw/m8_utilization.rpt) · [时序](raw/m8_timing_summary.rpt) |

1×1、2×2、2×3、4×4 各跑种子 `17`、`73`、`341`。额外 2×3 配置把每片和总 K 上限设成 8，单独验证合法连续分片超过总 K 上限后的拒绝。测试比较四种操作数 signedness 组合、标量非零零点、尾部行列 mask 与跨两片逐元素累加。它还检查连续供数、缺拍、输出与响应背压、顺序、非法标签与片序、取消同拍和复位后重新运行。4×4 的首组输入在边沿 10、11、15 接收，在边沿 16、17、21 提交，固定偏移 6 拍。[4×4 XSim 轨迹](../20261121-systolic-xsim-scoreboard/raw/m8_4x4_seed_17.log)

功能与验证分别由 Terra High 子 Agent 完成，Sol High 模块负责 Agent 独立复核。XSim 首轮的 1×1 实际值为 `-42933`，与独立整数计算一致，参考值却为 `X`。验证方将动态参考数组的读取、计算、写回分开，并显式检查未知值。两套仿真复跑均通过，RTL 与综合记录中的哈希保持一致。[首轮失败日志](../20261121-systolic-xsim-recheck/raw/m8_1x1_seed_17.log)

综合报告采用 OOC 约束，时钟与外部接口时序留待系统实现。当前综合把乘法映射到 LUT。完整 K=4096 仿真、部署模型的逐轴量化与后处理、M7 供数和真实向量闭环均待各自验收。
