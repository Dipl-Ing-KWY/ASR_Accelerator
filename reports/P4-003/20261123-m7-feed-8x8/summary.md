# P4-003 8×8 M7 输入子路径验收

2026-11-23 · M7.S02–S04 与本地分片调度 · `deployable=false`

8×8 M7 从 P1-006 的 64-bit AXIS 包解析 Za 和 K 分片，以八个 A 行 bank 和一个 B bank 供数。两信用队列同时跟踪在途读和待发送向量。两个真实投影各回放首个 work，分别完成 K=2432 和 K=640 的归约，64 个 INT32 结果逐个等于 P1-006 Golden。结果通道由测试接收器消费。[供数合同](../../../docs/spec/implementation/M7_8X8_PROJECTION_FEED.md) · [P1-006 参考包](../../P1-006/20261123-navigator-8x8-reference/summary.md) · [运行清单](manifest.json)

## 仿真与综合

| 范围 | 结论 | 需求追踪 |
|---|---|---|
| 输入解析、向量与数值 | 两个真实 work 连续执行，Za 改变。合成用例覆盖 K=1/63/64/65/4096、不同 M/N、有内容的尾部 padding。对照每个向量字节、分片身份及有效 INT32 结果 | T-DATA-01 · M07-FR-001/003、M07-IF-001/002/201、M07-NUM-001/002 |
| 无背压与停顿 | A/B 装载阶段每拍接收 8 B。无背压时末 B 写入边沿 L 后 L+1 接受 Tile 请求。请求边沿 T 后 T+3 发出第一组 MAC 向量，随后每拍一组 16 B。Tile 和 MAC 背压期间整组 payload 保持。用独立响应驱动覆盖 AXIS valid 空拍和提前呈现的响应，确认末次 MAC 后相邻边沿接受响应 | T-DATA-03 · M07-FR-002、M07-TM-003/004/005 |
| 错包与停止 | 覆盖非法 descriptor、错误 TKEEP、提前或缺失 TLAST、非法 PARAM、响应错配。取消覆盖装载、MAC 停顿、读在途、WAIT_RSP 和 DONE。检查在途读排空、同步复位和恢复后的 work | T-DATA-02/03 · M00-IF-016、M00-TM-007、M07-ERR-001、M07-TM-002/006 |
| 单模块综合 | Vivado 2025.2 对 `xc7z020clg400-2` 进行 OOC 综合。997 LUT（含 444 LUTRAM）、748 FF、1 RAMB36E1、0 DSP。B bank 映射到 RAMB36E1，A 行 bank 映射到 LUTRAM | M7.S03/04 · [资源明细](raw/m7_utilization.rpt) |

10 ns 时钟约束下，OOC 综合网表估计 WNS 为 +0.003 ns。关键路径从 K 描述符寄存器经包尾判定到 A bank 写使能。OOC 缺少顶层时钟缓冲位置，时钟延迟和偏斜未估计。LOAD 和 FEED 互斥，上述吞吐量按各阶段计，8×8 联合布线后频率和 DMA 实测带宽仍待验证。[时序报告](raw/m7_timing_summary.rpt) · [综合日志](raw/vivado.log)

P1-006 独立主机 oracle 和现有 M8 回归均复跑通过。[本次联合仿真](raw/simulation.log) · [参考包复验](raw/reference_recheck.json) · [M8 回归清单](raw/m8_regression.json)

## 复跑

在项目根目录执行。仿真需 Icarus Verilog 12.0。综合需 Vivado 2025.2。每次为仿真与综合使用新目录。

```powershell
python scripts/verification/run_m7_projection_feed.py --output-dir build/tests/m7-feed-replay
$root = (Get-Location).Path
$package = Join-Path $root 'model/prepared/20261123-navigator-8x8-reference/reference_constants.sv'
New-Item -ItemType Directory -Path 'build/pl/m7-feed-ooc-replay'
Push-Location 'build/pl/m7-feed-ooc-replay'
try {
    vivado -mode batch -source "$root/scripts/build/synth_m7_projection_feed.tcl" `
        -tclargs $package 'xc7z020clg400-2' 10
} finally {
    Pop-Location
}
```

## 剩余验收

- P1-006 的全部 192 个真实 work 已通过主机包验证。本轮 RTL 回放其中 2 个，尚未覆盖全部工作表。
- 独立响应驱动覆盖 K=1。端口级背压验证检查顺序与数据稳定性，内部信用占用及所有复位与协议交错的穷举检查待补。
- T-DATA-01/02/03 的完整验收还包括 M7.S05 结果写提交、M7.S06 S2MM 输出字节流、完整 S01/S07、M6 的 work 响应及系统恢复。输入子路径的 `feed_done` 只表示本地馈送结束。
- DMA 回环、板上运行及全路径时序与性能待验证。K=4096 的合成包用于离线边界检查，其 65,544 B 包长度超过当前参考 profile 的 65,535 B BTT 上限。
