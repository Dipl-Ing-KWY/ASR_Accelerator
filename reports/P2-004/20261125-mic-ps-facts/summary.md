# P2-004 有限采集证据解码离线验收

PS 只读接口分开保留 CSR 原始快照、解码结果和停止证据。先读取身份、状态、错误与当前 epoch。源快照和时钟快照有效且 AXIS 已排空时，才继续读取跨两个寄存器的计数，再检查结束时的状态和 epoch。[规格](../../../docs/spec/implementation/M1_M5_P2_004_MIC_BOARD.md#671-portable最终快照与dma停止诊断桥) · [实现](../../../ps/driver/asr_mic_capture_facts.c)

独立测试覆盖完整路径的 48 次读取顺序、每个读取位置的错误及失败回调写入污染、8 次读取后的提前拒绝、前后状态与 epoch 变化、模式/profile 身份、零掉样、数量、CRC、时钟整数边界及停止证据的各项缺失。停止解码验证 S2MM 寄存器读回、中断和回调同步、引用归零，并保留后续源停止和双域复位的独立判断。[测试源码](../../../tests/dma/mock/test_mic_capture_facts.c) · [Windows 严格 C11](raw/windows-results.json)

Windows、Ubuntu ASan/UBSan 和 QEMU Cortex-A9 均通过同一套测试。目标 PetaLinux 6.12.40 ARM `W=1` 构建和 `MODPOST` 通过。短、长模式的时钟整数边界由合成 profile 生成，Windows 与 Ubuntu 生成头哈希一致。[同源配置](../../../configs/verification/mic_finite_board_test.json) · [生成结果](raw/asr_mic_finite_board_generated.h) · [VM、QEMU 与 Kbuild](raw/vm-facts.log) · [命令和哈希](manifest.json)

本次使用合成 CSR、provider 和引用账本输入。实际寄存器、时钟测量、IRQ 同步和 DMA 停写待实板验证。

同源配置增加执行期限派生值后，使用更新的 profile 重新生成 PS 头，并在同一组环境复跑通过。[Windows 结果](raw/windows-budget-profile-results.json) · [Ubuntu、QEMU 与目标 Kbuild](raw/vm-budget-profile.log)

前锚分类与执行次序验证共用后，对当前源码与 profile 再次执行四环境验证，全部通过。[Windows 最终结果](raw/windows-shared-prefix-results.json) · [Ubuntu、QEMU 与目标 Kbuild 最终结果](raw/vm-shared-prefix.log)
