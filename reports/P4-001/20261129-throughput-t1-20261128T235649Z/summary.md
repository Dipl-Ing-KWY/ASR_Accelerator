# T1 的 4×8 W4 控制分组 OOC 对照

计划 v1.0 `991af3d7bc8865ea46f7a1d227a4ef09f8a557be` §6，blob `d16cc80c7d20c565d41d3bc00698d5eaa04b64f8`。基线 `f31900ec87253cde0116c096d45abaf54305257a`，候选 `76d38ffb023fca97944b9beb1637b5a29e4d5ae5`。默认 W8 不选择该路径。W4 为独立 `deployable=false` 试验。

候选在 16×32 阵列中生成 16 个 4×8 bank，保留 W4 D3、descriptor pipeline、身份检查和同拍 flush。实现者仅写计算模块，独立验证者维护定向用例，集成者执行冻结真实 work 回放和 Vivado OOC 对照。综合报告证实 16 个 bank 实例保留。

| 160 MHz OOC route，XC7Z020-2 | f319 基线 | 4×8 候选 |
|---|---:|---:|
| WNS / TNS | −0.310 / −22.151 ns | −0.971 / −2,660.486 ns |
| WHS / THS | +0.098 / 0 ns | +0.098 / 0 ns |
| Setup 失败端点 | 288 | 8,501 |
| 完全布线路径对应的可布线 nets | 40,534 / 40,534 | 40,653 / 40,653 |
| LUT / FF | 26,272 / 25,438 | 26,375 / 25,545 |
| DSP / BRAM | 192 / 0 | 192 / 0 |

两者采用同 Vivado 2025.2、同 part、4.878049 ns 综合和 6.250 ns 布线约束。基线报告是已封存的 f319，输入哈希逐个核对当前冻结源，候选执行清单另存。候选综合 WNS +0.002 ns，布线后最差路径仍是 `slice_q_reg[3]` 到 bank 内累加器 CE，数据路径 6.978 ns，其中布线 5.327 ns。无路由错误。输入端口到 DSP 与结果 mux 到输出的 OOC 路径没有系统 IO 时序约束，原始报告的 inf slack 不作为频率证据。

四个冻结真实 W4 work 经 T0a 的独立 INT64 数据逐个比较，稳态 9,151 拍，带背压 21,815 拍，结果与 D3 周期通过。Icarus 的候选重复长回放被 Xsim 完整的稳态及压力回放替代。独立定向测试在混合 DSP/LUT 上比较 737 项，覆盖 K=1/63/64/65、全部 512 累加器同拍保持、tag/slice/q 高位及非法 W4 lane、取消和新 tag 恢复。保持同一判据以完整候选的 DSP_ROWS=12、MAX_TOTAL_K=4096 重跑同样通过。[独立报告](focused-w4/report.md) · [完整配置证据](raw/focus-dsp12/simulation.log)

| 门 | 状态 |
|---|---|
| HOST | PASS，独立向量及版本已冻结 |
| RTL 真实回放 | PASS，稳态/背压各 4 work |
| SYNTH | PASS，16 bank 保留 |
| ROUTE | FAIL，160 MHz setup 退化，候选不纳入接受配置 |
| BOARD / PERF / QUALITY | BOARD/PERF BLOCKED，T0b 未取得当前板级基线。QUALITY BLOCKED，阈值仍 TBD |

[候选路径](raw/ooc/routed_paths.rpt) · [基线路由报告](raw/f319-160/routed_timing.rpt) · [候选路径分类](raw/path-classes/class_counts.txt) · [真实 work 命令](raw/xsim-replay-commands.json) · [稳态](raw/xsim-w4-steady.log) · [压力](raw/xsim-w4-stressed.log)

关联 #17、#18。下一次架构评审聚焦同拍错误逻辑和逐 PE 物理提交之间的耦合。若采用已校验输入、注册失效或 generation 隔离，须先冻结撤销、排空和结果发布语义。当前保留完整 tag 检查。

## 同一分类口径的路径

| 路径 | f319 | 4×8 |
|---|---:|---:|
| ctrl_to_ce_r | -0.310ns | -0.971ns |
| axis_operand_to_dsp | 5.830ns 数据路径（OOC 未约束） | 8.150ns 数据路径（OOC 未约束） |
| dsp_to_contribution | 2.027ns | 2.176ns |
| contribution_to_acc | 0.891ns | 0.036ns |
| feedback | 3.659ns | 3.784ns |
| result_mux_select | 20.944ns 数据路径（OOC 未约束） | 20.851ns 数据路径（OOC 未约束） |
| result_mux_data | 8.225ns 数据路径（OOC 未约束） | 8.906ns 数据路径（OOC 未约束） |

[基线路径分类](raw/f319-path-classes/class_counts.txt) · [候选路径分类](raw/path-classes/class_counts.txt)
