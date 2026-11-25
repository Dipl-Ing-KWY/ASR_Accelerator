# P2-004 PS 有限采集控制离线验收

`asr_mic_finite_session` 以单张动作票据推进配置、DMA 预备、开始、复制、安全停机、复位、释放和归档发布。采集与清理证据来自现有 `asr_audio_period` 核心。状态机在确认租约、描述符和执行引用均已释放后，才接受单次发布。[采集控制合同](../../../docs/spec/implementation/M1_M5_P2_004_MIC_BOARD.md#6-linux有限sg执行与停机) · [实现](../../../ps/driver/asr_mic_finite_session.c) · [独立测试](../../../tests/dma/mock/test_mic_finite_session.c)

独立测试把 2 个和 64 个 period 按反序提交完成回调，并检查按序获取、复制、归还、归档长度、独立 CRC 和发布次数。回归覆盖错票据、时间回拨、各阶段期限前后、取消、来源故障、缺失停止证明和 OFFLINE 后迟到的清理。裁判复核发现并修正了重复采集证据漏验 period 身份与错误，以及首次达到清理期限时仍能签发动作票据的问题。同拍出现真实故障和 period OFFLINE 时，保留真实首错并进入 OFFLINE。[独立 Windows 结果](raw/independent-results.json)

| 环境 | 结果 |
|---|---|
| Windows x64 Clang 严格 C11 | 六组加总断言通过 |
| Ubuntu 22.04 x86_64 GCC，ASan 和 UBSan | 同一测试通过 |
| PetaLinux ARM hard-float 交叉编译，QEMU Cortex-A9 用户态 | 同一测试通过 |
| 目标 PetaLinux Linux 6.12.40 ARM Kbuild `W=1` | 内核对象和 `MODPOST` 链接通过 |

输入为独立 mock 的合成 period。实际 MMIO、DMA、IRQ、驱动装载和板上 MIC 尚未在此运行验证。此结果覆盖 P2-004 的离线采集时序与证据归约子项。[Windows 日志](raw/windows-session.log) · [Ubuntu、QEMU 和目标 Kbuild 日志](raw/vm-session.log) · [命令与哈希](manifest.json)
