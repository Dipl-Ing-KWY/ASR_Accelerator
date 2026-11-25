# P2-004 PS 有限录音前处理离线验收

`mic_finite_replay` 接受完整的 24 位符号扩展 PCM32LE 文件，复用现有 AudioFrontend 的租约复制、归一化、流式重采样和 EOF。输出为 16 kHz 小端 IEEE float32。程序校验每期租约只归还一次、样本索引连续和 EOF 只出现一次，然后发布输出。目标目录需支持同目录硬链接，以保证已有文件不被覆盖。[构建入口](../../../scripts/build/build_mic_finite_replay.py) · [实现](../../../ps/app/audio/mic_finite_replay.cc)

| 模式 | 输入 | 输出 | 双精度参考检查 |
|---|---:|---:|---:|
| short | 8,192 样本，2 个 period | 2,731 样本 | 145 点，最大误差 `2.10432e-7` |
| long | 262,144 样本，64 个 period | 87,382 样本 | 292 点，最大误差 `2.27994e-7` |

Windows x64、Ubuntu x64、目标 PetaLinux 工具链构建的 Cortex-A9 ARM hard-float 可执行文件在 QEMU 6.2 上均通过。同一版本测试在三个环境的完整输出 SHA-256 一致。错误用例覆盖输入过长或截断、24 位符号错误、无效模式和 epoch、输出已存在以及输入与输出同路径。Windows 并发写同一新路径时仅有一个进程发布完整文件。[交叉一致性](raw/platform-compare-final.log) · [Windows](raw/windows-final-results.json) · [Ubuntu](raw/ubuntu-final-results.json) · [ARM32 QEMU](raw/arm-qemu-final-results.json) · [并发检查](raw/windows-concurrent.log)

本次只运行 `deployable=false` 的合成输入。实测录音文件和真实 Cortex-A9 Linux 执行仍属于接板后的验收。[构建、版本和哈希](manifest.json)
