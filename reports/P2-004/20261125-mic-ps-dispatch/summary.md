# P2-004 PS 执行次序和证据绑定验收

可移植实现根据同源配置构造短窗、长窗参数，将真实 session 的 ISSUE 票据、period 所有权和 S2MM 读回一起分类。采集完成时，将已验证的最终快照与当前 epoch 的回调屏障及 period 状态绑定。分类成功只提交证据，状态转换由现有两个状态机执行。[接口及时序](../../../docs/spec/implementation/M1_M5_P2_004_MIC_BOARD.md#68-最小ps-caller与只读transaction-dispatcher) · [实现](../../../ps/driver/asr_mic_finite_dispatch.c)

独立模拟执行覆盖 2 与 64 个 period。所有描述符完成注册后才发出模拟 ISSUE，核对 ARM 读回后才发出 START。反序回调经 period 核心按序消费，字节与 CRC 一致，完成 STOP、RESET、RELEASE 后只发布一次。旧 epoch 的错误可被丢弃，当前录音仍能健康完成。当前 epoch 的 CSR 读取故障进入受控清理，录音拒绝发布。[独立测试](../../../tests/dma/mock/test_mic_finite_dispatch.c)

复核修正错误 action 与旧 session、epoch 或序号同时出现时的返回优先级，先拒绝非法 action。PREPARE 中途取消的回归确认，已提交描述符的引用保持到完整停止证明，期间无 ISSUE 或 START。[最终 Windows 结果](raw/windows-final-results.json) · [Ubuntu、QEMU 和目标 Kbuild](raw/vm-final-dispatch.log) · [运行清单](manifest.json)

Windows 严格 C11、Ubuntu ASan/UBSan、QEMU Cortex-A9 用户态和目标 ARM Linux 6.12.40 的 Kbuild 通过。当前执行使用合成 CSR 和模拟 provider，真实 Linux 采集调度、DMA、IRQ、时钟和 MIC 联合验收待接板。
