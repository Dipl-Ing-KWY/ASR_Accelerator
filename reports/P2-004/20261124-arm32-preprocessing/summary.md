# P2-004 ARM32 前处理重放

领航者 XC7Z020 在 `armv7l`、Linux `6.12.40-xilinx-g31626ef92ff1` 下通过三组前处理测试。使用 PetaLinux 目标 sysroot 和 GCC 13.4.0 生成 Cortex-A9 hard-float 可执行文件。串口传输和板上解包均校验了 SHA-256。[构建与输入身份](manifest.json) · [ARM32 实测](raw/board.log)

| 验证 | 实测结果 |
|---|---|
| T-PRE-01/02 跨 RTL 与 ARM32 重放 | 上一轮 RTL 仿真导出的 80 个 I²S/XPM/AXIS PCM 样本生成 27 个 WaveBlock 样本及一次 EOF，双精度 sinc 参考最大绝对误差 `5.86583e-08`。 |
| T-PRE-01/02/03 M2 集成重放 | 97 个 PCM32LE 样本分成 5 个不等长 period，输出索引连续，EOF 仅一次，双精度参考最大绝对误差 `1.19209e-07`。重试、迟到的失败身份、整 epoch RESET 和超期 ABORT 均通过。 |
| T-PRE-01/03 M2.S03 | 六种输入长度、任意切块、空输入与短输入 EOF、RESET 丢弃旧尾部、非法数值和非法配置均通过。 |

重放输入使用 `deployable=false` 的合成配置。实际 MIC→SG→DDR→WAV、采样率与丢样、正式模型 Fbank 生效配置仍待验收。[RTL 仿真来源](../20261118-host-bridge-final/summary.md) · [开发计划](../../../docs/AGENT_DEVELOPMENT_PLAN.md)
