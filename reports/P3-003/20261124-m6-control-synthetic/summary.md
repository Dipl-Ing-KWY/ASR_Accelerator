# P3-003 M6 控制面验证

2026-11-24 · M6.S01～S06 · `m6-control-synthetic-v1` · `deployable=false`

实现了 AXI-Lite 前端、寄存器文件、固定表校验、工作状态机、中断与计数器，并由 `accelerator_control_top` 串接。唯一 JSON profile 生成 RTL package、两条固定 ROM 记录与 C 寄存器头。FULL 和 TAIL 的编号、字节数及错误码用于合成测试。[配置与端口合同](../../../docs/spec/implementation/M6_P3_003_CONTROL_PROFILE.md) · [profile](../../../configs/verification/m6_control_synthetic.json) · [生成入口](../../../scripts/model_preparation/generate_m6_control_profile.py)

| 取证 | 结果 |
|---|---|
| Icarus 回归 | 三个叶模块测试和完整控制面 BFM 均通过。覆盖 AW/W 任意先后、R/B 背压、WSTRB 与权限、同拍读旧值、LO/HI 快照、错误/取消/正常响应竞争、首错和忙时 ERROR、终态前 quiescent、复位和丢弃字节计数。高字快照用计数器边界值定向注入。[独立复跑](raw/iverilog-results.json) |
| Slang 类型与展开检查 | 0 错误，0 诊断。[检查日志](raw/slang.log) |
| Vivado OOC 综合 | 在 `xc7z020clg400-2` 生成检查点，综合 0 错误、0 critical warnings，未推断锁存器。RTL 使用 751 LUT、708 FF。10 ns 分析约束下 WNS −0.017 ns，6 个端点未达标，时钟树估算缺少板级缓冲位置。此结果用于后续布局布线和时序收敛。[综合日志](raw/vivado.log) · [资源](raw/m6_utilization.rpt) · [时序](raw/m6_timing_summary.rpt) |

M7 响应在有效时独立握手，M6 在 `quiescent` 成立后发布 DONE。若等待期间出现错误或取消，按公共优先级处理。综合试跑发现 Vivado 在 `default_nettype none` 下要求显式输入 net 类型，改成 `input wire logic` 后复跑通过。Vivado 在写出最终检查点和日志后进程退出时异常，保留了该退出状态。[父规格时序](../../../docs/spec/06_ACCELERATOR_CONTROL.md#m06-tm-004) · [综合试跑](raw/vivado-trial-port-error.log)

本轮完成 P3-003 的合成配置控制面与定向验证。真实工作表、M6 反馈与 DMA 的三方完成及板级时序交给 P3-004 联合验证。运行命令和文件哈希见[运行清单](manifest.json)。

```powershell
python scripts/verification/run_m6_control_tests.py --output-dir build/m6/m6-control-rerun
```
