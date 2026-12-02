# T4 W4 紧凑传输候选交接

计划 v1.0 `991af3d7bc8865ea46f7a1d227a4ef09f8a557be` §9，blob `d16cc80c7d20c565d41d3bc00698d5eaa04b64f8`。T3 实现基线 `7bb6136512ad5eab55f2d5e1f4cc0ed5b0467b57`。架构合同 `65048e4`。完成功能的快照是 `8d4454f262719c0b3d2c1a44793064d6aff89480`。独立 `deployable=false`，布局版本 3，BUILD 0xF6000014，CONFIG 0xF6000314。启用参数为 `W4_COMPACT=1`，W8 的默认参数仍为原布局。

M3 生成固定表、物理包、CPU ONNX 参考图、C/SV 常量和完整 manifest。独立 oracle 从原始 W8 模型和冻结激活生成 W4 量化、逐列 nibble 布局与 INT64，不调用 M3 生产打包器。全部 24 work 的坐标、TX 和 RX 逐包相同，总 TX 1,179,840 B、RX 49,152 B。ORT 1.23.2 对候选 ONNX 的两个冻结整数边界逐项相等，实际完整编码器调用输出 75 项且数值有限。

M7 两个 bank 各装 1,024 B A + 1,024 B 紧凑 B。每个 q 将 16 B 紧凑 B 低偶高奇展开成 32 个有符号 byte。M8 16×32 D3/precheck、32 位累加、12 对 DSP 行，保持 tag/slice/q 检查。联合 M6 独立定向回放通过两个节点的表选择、实际 2,048 B 输出、无效工作拒绝、期望 TX 长度不符、畸形包、已承诺 beat 取消排空及新 tag 恢复。T4 快照重跑 W8 T3 的 48 work，通过 Golden 和 330,624 拍的稳态对照。

[架构合同](contract.md) · [M3 逐包核对](raw/m3-compare.log) · [ORT 参考](raw/cpu-graph.log) · [M7 实现](m7-implementation.md) · [M6 联合 Xsim](raw/m6-core/xsim.log)

W4 质量门需要多语料及预先冻结的 CER 退化门槛，当前 BLOCKED。真实 M5 DMA、板测、系统性能和 T8 完整系统布线未验收。W4 精度影响和硬件收益需要分开归账。


Vivado 2025.2 的 100 MHz M6/M7/M8 OOC 综合完成。映射 28,326 LUT、27,254 FF、194 DSP、2 RAMB36E1 和 2 RAMB18E1。综合估计 WNS −0.087 ns、TNS −0.956 ns、WHS +0.179 ns。该结果未经过布局布线，系统时序归 T8。[综合时序](raw/core-synth/synth_timing.rpt) · [综合资源](raw/core-synth/utilization_hier.rpt)

## 关闭主机与 RTL 门

独立 Xsim 的 24 work 在稳态 180,048 拍、带背压 198,396 拍均逐字匹配 Golden。5×31 tile 的 poison-padding 回放通过 K=1/63/64/65，含符号扩展极值、无效列和尾行数据屏蔽，奇数 155 个 INT32 只在末 beat 用 0x0f。全 24 work 的整数/字节与 M6 联合验证门 PASS。ROUTE 为 NOT_RUN，BOARD/PERF 和识别质量仍按报告所述 BLOCKED。[独立 RTL 报告](rtl-validation.md) · [四种 K 边界](raw/xsim-tail-poison/xsim.log)
