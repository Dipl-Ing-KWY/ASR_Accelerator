# P3-005 M5.S08 音频 period 所有权核心

2026-11-24 · **纯 C 逻辑子项 PASS** · `deployable=false`

`asr_audio_period.c` 维护描述符、完成事实和 CPU lease 三者的生命周期。SG 完成可乱序到达，交付始终按 epoch 内的期望序号。CPU 显式归还与描述符退役各有独立记录，两者都归还才允许该 slot 重挂。旧 epoch 的合法 lease 保留原地址和归还权。适配层停止和排空后，内核才能回收无引用的缓冲区。[实现合同](../../../docs/spec/implementation/M5_P3_005_AUDIO_SG_PERIOD.md) · [源码](../../../ps/driver/asr_audio_period.c)

| 验收 | 结果 |
|---|---|
| 顺序与背压 | 后序先完成时 `acquire` 保持 EMPTY。前序到达后按期望序号交付。槽耗尽、lease 未归还或描述符未退役均不重挂。 |
| epoch 与错误 | 短包、长包、DMA 错误、早到完成和身份冲突触发失效。旧 epoch 的未消费数据撤销，已有 lease 和合法退役继续安全归还。 |
| 停机与关闭 | 覆盖全部不完整 proof 组合、恢复截止恰边和迟到 ALL。迟证明解除设备义务后，仍需等旧 lease 归还才开放整池释放。OFFLINE 不自动恢复。 |
| 数值与平台 | 覆盖允许的最大 `4*P`、epoch 上界及恢复期限相加溢出。Windows、Linux ASan/UBSan 和领航者 ARM32 的同版测试通过。目标 Linux `W=1` ARM 对象编译通过。 |

独立测试发现重复非零 epoch 的返回码与规格不符，修正为 STALE 后复跑。裁判额外枚举 30 个非空不完整停止证明，在精确截止边沿核对 OFFLINE、旧 lease 和独立释放权。`sequence` 与 lease serial 的实际 u64 耗尽未通过有限公开调用触及，边界由源码检查并保留待验记录。[Windows 回归](raw/windows-results.json) · [裁判验证](raw/referee-proof.log) · [Linux Sanitizer](raw/linux-sanitized.log) · [ARM32 重放](raw/armhf-board.log) · [内核编译](raw/arm-kbuild.log)

```powershell
python scripts/verification/run_p3_005_audio_period_tests.py --cc clang --output-dir build/tests/p3-005-audio-period-replay
```

下一阶段使用独立 HP1 上的合成 PCM 和真实 S2MM SG 描述符验证同一核心。目标 SG IRQ、实际 residue/字节数、缓存一致性、真实 buffer 持有和加速并发仍需运行证据。[HP1 拓扑](../20261124-audio-sg-hp1-topology/summary.md) · [命令与哈希](manifest.json)
