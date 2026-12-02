# U3 BTT17 独立板测

R3 位流与 R4 ARM32 模块来自离线交付 9fb84d0，基于计划 v2.0 55d0b34 和 T5 53c3208。R3 的 100 MHz 整机时序 WNS +0.233 ns，WHS +0.046 ns，TNS/THS 为 0，35,465 条可布线网络全部布通。资源为 15,193 LUT、11,057 FF、20 RAMB36、4 RAMB18、192 DSP。

原 T5 overlay 在这一轮相同 Linux 启动时的实际 FCLK0 为 49,999,999 Hz。U3 测试 overlay 用 Linux 时钟框架明确请求 100 MHz，DMA provider 绑定后、发包前由实际寄存器确认 99,999,999 Hz。IOPLL 反馈 54，两个分频值 18 和 1，时钟已打开。通过有效 GPIO 回读确认主核复位，退出卸载 overlay 并回到 T5 idle。通过临时 T5 overlay 将频率恢复到 49,999,999 Hz，等效分频为 36 和 1。

## 独立复核

- 一个 START 推进 OUT M0,N0 和 M0,N16 两个作业，先 FILL 再 HIT。TX 116,752 B、RX 实收 2,048 B。两个作业全部 INT32 字节及 TX/RX 缓冲守卫匹配冻结向量，三路物理 IRQ 各增加 1，tag/epoch 一致。
- 同一试验完成 S2MM→START→MM2S，DMA 停止、回调和 IRQ 排空、复位期间 GPIO 变化及复位后寄存器清零。退出恢复检查通过。
- 第一轮在串口打印日志时通过功能复核，START 与 MM2S 提交之间的串口开销影响周期。第二轮抑制串口打印，保留内核环形日志，M6 20,732 拍，约 207.32 μs。PS START 到三路完成读回为 396.792 μs。计数保留原始开销边界。
- BTT17 正向单组合格。板上错帧、取消、背压与同 fd 恢复，以及 BTT19 四组和整 job 发布，继续单独验收。

[时钟问题 #20](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/20) · [精确板端 SHA](live-device-identity.sha256) · [安静回放的独立解析](board-quiet-result.json) · [用例和复跑入口](run_u3_live.sh)

- [首次原始回传](u3-clocked-live-01.tgz)，SHA-256 6e41d6497fed6f5e4e9f05953f85a88a6f0fccca0f51d22f0aea49c826f2ad01。
- [重测原始回传](u3-clocked-live-02.tgz)，SHA-256 c630821271fd48995cd528ecebae5f3a932ccb397866a12b22c062f167060957。
