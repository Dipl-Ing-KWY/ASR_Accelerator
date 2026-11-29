# T2 W4 24 位累加单因素对照

计划 v1.0 `991af3d7bc8865ea46f7a1d227a4ef09f8a557be` §7，blob `d16cc80c7d20c565d41d3bc00698d5eaa04b64f8`。实现基线 `f31900ec87253cde0116c096d45abaf54305257a`。候选功能快照 `540a3ab2faab09cbb803d2655d2981ec618910dc`。T2 未叠加 T1 分组。默认 32 位，只有 `W4_NARROW_ACC=1`、外部 INT32、无 bias 且 (0<K_{max}≤4096) 时 W4 使用内部有符号 24 位，再符号扩展到 INT32。以上两种 W4 都是 `deployable=false` 的独立核候选。

独立前缀证明采用整个 work 的累计 K，而非分片返回的计数。中心化 A∈[−255,255]、W4∈[−8,7]、每前缀 K≤4096，故最大幅值为 8,355,840，满足 24 位有符号范围。Luna 独立 INT64 标量与两种模拟器验证了 K4096 正负极值、变号、非零 Za、signed/unsigned、跨片、DSP/LUT、奇数和无效 lane、fresh work 与 cancel/reset。两级回退配置通过展开。独立定向累计 78,336 个结果检查。16×32 量化真实四 work 的 Xsim A/B 稳态均 9,151 拍，背压均 21,815 拍，输出和提交周期精确相同。

| Vivado 2025.2、XC7Z020-2 | 32 位 | 24 位 |
|---|---:|---:|
| 综合 LUT / FF | 26,901 / 25,375 | 21,691 / 21,263 |
| 综合 DSP / BRAM | 192 / 0 | 192 / 0 |
| 综合 WNS @ 4.878049 ns | −0.040 ns | −0.040 ns |
| 160 MHz route LUT / FF | 26,272 / 25,438 | 20,954 / 21,281 |
| 160 MHz route WNS / TNS | −0.310 / −22.151 ns | +0.015 / 0 ns |
| 160 MHz route WHS / THS | +0.098 / 0 ns | +0.098 / 0 ns |
| 全部可布线 nets / 路由错误 | 40,534 / 0 | 35,044 / 0 |

两次综合同脚本、同 D3/profile、相同器件与 4.878049 ns 约束，只切换缩宽开关。32 位综合结果与封存 f319 同约束结果一致，路由对照用该封存 f319 DCP。24 位独立核 f319 同策略以 6.250 ns 布线，最差路径从旧的检查到全阵列 CE 移到 `za_q_reg[4]` 至 DSP 输入。+0.015 ns 是该 OOC 布局的见证值，系统频率与 IO/CDC/AXIS 仍需 T8。综合少 5,210 LUT、4,112 FF。物理剩余端口路径和输出 mux 保留在原始报告。

| 门 | 状态 |
|---|---|
| HOST | PASS，完整 work 累计 K 和 INT64 证明 |
| RTL | PASS，极值/恢复和真实 W4 工作 A/B |
| SYNTH | PASS，实际资源对照 |
| ROUTE | 独立 M8 OOC PASS，完整系统 NOT_RUN |
| BOARD / PERF | BLOCKED，T0b 同版本配对缺失 |
| QUALITY | BLOCKED，W4 CER 门槛 TBD |

[独立定向验收](../20261129-throughput-t2-20261128T235649Z-t2verify/report.md) · [32 位综合](raw/synth-0/synth_utilization.rpt) · [24 位综合](raw/synth-1/synth_utilization.rpt) · [24 位路由](raw/route-1/routed_timing.rpt) · [16×32 稳态](raw/replay-1/steady.log) · [16×32 背压](raw/replay-1/stressed.log)

T2 供后续候选系统整合优先评估。T4 冻结合同要求 32 位累加，待其自身验证完成后可另设组合快照。关联 #17、#18 保持记录，需系统证据支持关闭。

## 160 MHz 核内分类路径

| 路径 | 32 位 | 24 位 |
|---|---:|---:|
| ctrl_to_ce_r | -0.310ns | 0.034ns |
| axis_operand_to_dsp | 5.830ns data path (unconstrained OOC) | 5.976ns data path (unconstrained OOC) |
| dsp_to_contribution | 2.027ns | 3.478ns |
| contribution_to_acc | 0.891ns | 1.888ns |
| feedback | 3.659ns | 3.683ns |
| result_mux_select | 20.944ns data path (unconstrained OOC) | 18.994ns data path (unconstrained OOC) |
| result_mux_data | 8.225ns data path (unconstrained OOC) | 9.208ns data path (unconstrained OOC) |

[24 位路径分类](raw/narrow-path-classes/class_counts.txt)
