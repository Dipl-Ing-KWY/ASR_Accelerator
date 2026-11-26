# Issue #11 Conv1 DMA 缓冲区校验优化

DMA 缓冲区校验累计从 **22.821 s 降至 0.935 s（约 96%）**，Conv1 PL 回放开始至 final 从 **59.849 s 降至 35.096 s**。同轮配对中，Conv1 PL 仍比量化 CPU 慢 **5.578 s**。[优化前后独立对照](raw/comparison.json)

| Conv1 执行方式（OUT、FFN3 均在 PL） | 首条非空 | 输入结束至 final | 回放开始至 final |
| --- | ---: | ---: | ---: |
| 原 FP32 Conv | 2.873 s | 10.617 s | 29.731 s |
| 量化 CPU | 2.862 s | 10.403 s | 29.518 s |
| 量化 PL | 3.275 s | 15.981 s | 35.096 s |

相同的 19.114667 s PCM、两线程、FPGA 和 ARM32 应用用于全部组。优化前后三组各自的 30 条中间结果、唯一 final 和样本边界完全一致。量化 CPU 与量化 PL 逐条一致，两者相对 FP32 的 final 仍差 1 字。16×16 的 Conv1 完成 27,360 个 work，连同既有两投影，HP0 MM2S、S2MM、M6 三路物理 IRQ 各增加 28,800 次。[转写与物理执行](raw/verification.json)

Conv1 的 M5 ioctl 合计从 27.777 s 降至 4.287 s。复测中，DMA/M6 完成等待与状态读回占 1.959 s，是剩余最大的 M5 分段耗时。M6 START 至结果输出握手窗口仍约 0.476 s，与等待区间有重叠。[分段对照](raw/comparison.json)

## 原因

旧在线执行器为所有投影共用两块各 77,904 B 的 coherent DMA 缓冲区。每个成功 work 重新填充缓冲区，等待三方完成后，把需检查的内存以 512 B 为块拷到栈上，再比较输入字节和 canary。Conv1 每个 work 的 TX 有效长度为 4,104 B，RX 有效长度为 1,024 B。只有 RX 有效结果无需作守卫比较，因此每 work 仍读取 `2 × 77,904 − 1,024 = 154,784 B`。

基线的 27,360 个 Conv1 work 共读回 4,234,890,240 B，其中 4,122,604,800 B 是守卫填充。实测 22.821 s 相当于每 work 约 834 µs。该时间来自 M5 的缓冲区读取和比较区间。[基线分段数据](../20261126-conv1-board/raw/conv1-segment-timing.json)

## 优化及验收口径

在线执行器按投影分配 TX 缓冲区，RX 按输出 tile 大小独立分配。每个缓冲区保留 8 B 前置 canary 和 64 B 尾部 canary。RX 尾段包含既有 32 B S2MM 容量余量及其后的 32 B。TX 仍逐字节比较输入快照。选择缓冲区、启动及回收均在现有设备锁和停机证明内执行。Conv1 成功 work 的校验读取量降为 4,248 B，整段累计 116,225,280 B。

板测先用测试专用参数注入一次 RX 尾部守卫错误，检查 `EIO`、用户聚合输出保留原值、恢复后同一输入正常完成。随后关闭注入，使用此前同一份实麦 PCM、同一 FPGA 和同一 ARM32 程序对照 FP32 Conv1、量化 CPU Conv1 和量化 PL Conv1。三组使用双线程，OUT 和 FFN3 都继续在 PL。原数值检查继续验证错误长度被拒绝及一段完整 INT32 输出。[独立 PCM 来源](../../P4-006/20261126-mic16-hybrid/summary.md) · [恢复入口](../../../tests/dma/board/run_p7_002_conv1_guard_recovery.sh)

首版误将连续作业的 RUN/IDLE 判据用于首先处于 HALTED 的通道，首次 ioctl 在 DMA 提交前返回 `EBUSY`，三路 IRQ 未变化。修正状态判据后，实际 RX 守卫注入返回 `EIO`，用户 RX 哨兵、作业号和完成计数均未变化。重试的 24 个 work 与全部 6,144 个 INT32 参考匹配。故障 work 与重试共使三路 IRQ 各增加 25 次，恢复和卸载均通过。[故障与恢复](raw/p7002_conv1_guard_r2/guard-recovery.log) · [首版故障](raw/p7002_conv1_guard_r1/guard-recovery.log)

锁定源码的 ARM 构建覆盖 Conv1、旧 8×8 和双投影 16×16。以错误板级配置加载时确认设备未注册，模块可正常卸载。测试结束后恢复了原 8×8 联合镜像。[最终构建](raw/kbuild-r3.log) · [结束板态](raw/restore.log) · [Issue #11](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/11)
