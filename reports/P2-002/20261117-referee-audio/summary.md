# 首轮音频子模块验收

**日期** 2026-11-17 · **范围** P2-002 的 M1.S02/M1.S04，P2-003 的 M2.S02 · **配置** synthetic，`deployable=false`

两个 GPT-6 Luna Max 子 Agent 分别交付功能代码和独立测试。主 Agent 对照公共合同、行为规格及实现规格审查双方交付，独立复跑。三个叶子子项获准进入后续集成。验证记录详见[运行清单](manifest.json)和[日志](verification.log)。

| 子项 | 交付与验证 | 结果 |
|---|---|---|
| M1.S02 · T-AUDIO-01/04 的接收器子项 | [I²S 接收](../../../pl/rtl/audio/i2s_rx.sv)。仿真覆盖 W=8 上升沿、W=32 下降沿、两种 LRCK 选择、符号/位序、填充位、FIFO 满时丢当前样本和后续索引、LRCK 早晚边界。依据 M00-IF-002、M01-IF-002、M01-TM-004/005。 | PASS |
| M1.S04 · T-AUDIO-01/04 的分包子项 | [PCM 分包](../../../pl/rtl/audio/pcm_packetizer.sv)。仿真覆盖 P=1/P=5、有无 TLAST 的背压、输入停收后保持待发送数据、复位后的首拍与清理残留。依据 M00-TM-004/005、M01-TM-003/006 和实现入口第 4 节。 | PASS |
| M2.S02 · T-PRE-01 的主机数值子项 | [PCM 归一化](../../../ps/app/audio/pcm_normalizer.cc)。C++11 测试覆盖 W=1～32 边界、非对齐 little-endian 输入、最大正值舍入为 `1.0f`、非法符号扩展和整块失败原子性。依据 M00-IF-002、M02-NUM-001。 | PASS |

## 裁定与复现

| 分歧 | 裁定与处理 | 证据 |
|---|---|---|
| 起草阶段 I²S 激励在 LRCK 翻转后多等了一拍。分包激励已经放行 AXIS 数据，计分板才开始看。 | **验证错误。** I²S 以采样沿计数确定 e0，修正相邻 slot 的间隔和丢样索引预期。分包计分板从首拍开始记录每次实际握手，按全局握手序号判断 TLAST。 | [修订后的 RTL 测试](../../../pl/tb/audio/tb_audio_leaf.sv) |
| 分包器在 `rst_n` 释放后的首个活动沿可以接收 FIFO 数据。 | **实现错误。** 首活动沿只建立接收资格，下一沿才允许握手。用同一个两边沿用例，原实现退出 1，修订实现退出 0。 | [复现和通过日志](verification.log)、[最小用例](raw/check_reset_release.sv) |
| FIFO 满之后，`overflow_fault` 阻止了接收器处理后续完整样本。 | **实现错误。** M01-TM-005 要求每个实际完成的选中通道样本推进位置。同步 `capture_enable` 撤销前，叶子记录每个事件并按实际 `fifo_full` 决定接纳。禁止向软件发布健康 period 是 S05/M5 的 epoch 职责。恢复旧门控后，计分板期望写入索引 0、2，实际仅写入一次，退出 1。最终实现通过同一计分板。 | [复现和通过日志](verification.log)、[重建旧门控的复现 RTL](raw/i2s_rx_overflow_gate_repro.sv) |

M2 数值代码审查同时消除了 C++11 将已回绕的无符号指数转为有符号数的写法。测试以精确的 double 分数作为数值参考。包含一个有效前缀与一个坏样本的同一块输入检验了输出原子性。

## 复跑与范围

Windows 主机使用 Icarus Verilog 12.0、MinGW GCC 6.3.0 和 Python 3.11.5。项目根目录运行以下命令，脚本会为每次运行分配单独目录，并记录步骤、退出码和输入 SHA-256。

```powershell
python scripts/verification/run_audio_leaf_tests.py
```

Vivado 2025.2 对两个 RTL 顶层分别执行了 XC7Z020CLG400-2 的独立综合。合成输入固定为本次合成用例，I²S 为 W=24、slot=32、delay=1、下降沿、index=32 位，分包为 P=3。综合退出 0。分包的常量 TKEEP 告警符合 `4'b1111` 合同。命令见[综合脚本](raw/synth_audio_leaves.tcl)，工具原始记录见[综合日志](raw/audio_leaves_synth.log)。

随机 AXIS 背压、索引位宽耗尽、I²S 复位及启动位置组合仍待扩大仿真覆盖。实际异步 FIFO、时钟和约束、ES8388 MIC、DMA、ARM32 和重采样仍依赖对应任务。P2-002/P2-003 整项、G1 和板级时序状态继续待验收。
