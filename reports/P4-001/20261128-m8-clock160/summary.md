# 16×32 W4A8 核心的 160 MHz 探索

器件为 `xc7z020clg400-2`，16×32 广播、12 行 DSP、双路 W4A8、有符号 INT32 累加。前后两份 RTL 均用 Vivado 2025.2、6.250 ns 时钟和同一套 OOC 综合选项构建。基线从改动前工作树单独归档，源文件 SHA-256 随综合记录。测试范围为行为仿真和综合。

## 数据通路改动

结果行列内部计数使用 4 位和 5 位。合法分片描述符握手时锁存尾行尾列索引、预解码有效行列掩码。输出仍以 16 位坐标按行优先发出，最后一项随结果握手结束；行列增加和末项比较使用已锁存的窄索引。[边沿合同](../../../docs/spec/implementation/M8_SYSTOLIC_PROTOTYPE.md)

## 行为回归

- 13 组组件仿真通过，包含 `1×1`、`2×3` 非二次幂尺寸及部分有效 tile。默认 Navigator 联合仿真通过，覆盖真实投影、异常包、复位和中止。
- 16×32 W4 双路真实首 work 的结果逐项匹配已有 INT64 Golden，OUT 仍为 3,247 拍，FFN3 仍为 1,232 拍。两个 work 合计 4,479 拍。[独立核验与命令](raw/behavior/report.md) · [联合仿真日志](raw/m7-default-simulation.log)

## 160 MHz OOC 综合对照

| 指标 | 改动前 | 改动后 |
|---|---:|---:|
| Setup WNS（ns） | −0.185 | +0.334 |
| Setup TNS（ns） | −274.082 | 0.000 |
| Setup 违例端点 | 4,944 | 0 |
| LUT | 28,008 | 26,636 |
| FF | 18,837 | 18,931 |
| DSP48E1 | 192 | 192 |

输入哈希表明两次综合只更换了 `compute_engine_top.sv`。优化版综合和独立行为回放使用同一 RTL 哈希。WNS 改善 0.519 ns，最慢路径从 `nv_q_reg[7]` 到 `row_q_reg[0]/CE` 移到 `array_b` 操作数寄存器经两级 `CARRY4` 至 DSP48E1 的 A 输入。[基线输入](raw/baseline/inputs.json) · [优化输入](raw/optimized/inputs.json) · [基线时序](raw/baseline/m8_timing_summary.rpt) · [优化时序](raw/optimized/m8_timing_summary.rpt) · [最慢路径](raw/optimized/m8_timing_paths.rpt) · [资源](raw/optimized/m8_utilization.rpt)

两组回放的纯 M8 时间按周期折算，从 100 MHz 下的 44.79 µs 降至 160 MHz 下的 27.99 µs，对应 1.60× 理论吞吐。160 MHz 已满足 OOC 综合估算约束。完整 PL 集成时序、板上可达频率与端到端吞吐留待后续核验。

后续用同一检查点完成布局布线。160 MHz 布线后 WNS 为 −2.012 ns，物理时序结果及板级自测见 [频率验证](../20261128-m8-clock-validation/summary.md)。
