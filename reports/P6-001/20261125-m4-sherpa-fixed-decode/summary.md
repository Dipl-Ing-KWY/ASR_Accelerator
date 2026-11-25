# M4.S02/S04/S05 sherpa 固定投影 Decode 验收

`sherpa_adapter` 使用 InferenceWorker 提供的 per-Decode RunContext。固定投影由建会话前显式注入的 backend 执行，context 经 sherpa 单流 CTC 传入 Zipformer2 的实际同步 ORT Run。RESET 时控制线程只发取消，worker 等调用退出后销毁旧 stream 并发 ACK。随后同一个 recognizer 和注册对象创建新 stream，调用序号保持递增。[实施合同](../../../docs/spec/implementation/M4_SHERPA_FIXED_DECODE.md) · [适配器](../../../ps/app/runtime/sherpa_adapter.cc) · [上游补丁](../../../third_party/patches/sherpa-onnx-v1.12.40-fixed-ort-decode.patch)

Windows 使用两段 hash 锁定的 16 kHz 波形，分别对比原版图与离线派生图。每段均完成 9 次成功 Decode，每次执行两处固定投影。两段转写与原版和既有基线逐字一致。独立验证在第二处 Compute 持有借用时投递 RESET，并核对旧代无提前结果、随后按顺序得到 INTERRUPTED 和 ACK，以及新代能完整重放。[验证源码](../../../tests/ps_only/runtime/test_sherpa_fixed_decode.cc) · [Windows 构建](raw/windows-build.json) · [Windows 回放](raw/windows-replay.json) · [样本一](raw/sample_1.log) · [样本二](raw/sample_2.log)

QEMU Cortex-A9 ARM32 使用同一源码和生成表完成相同的两段语音回归。两段均收到预期取消、完成 RESET 后重放并匹配转写基线和 9 次 Decode。首轮触及 180 秒外层仿真上限，最终运行延长外层上限，保持测试二进制、输入及判据原样。[交叉构建](raw/arm-build.log) · [初次超期](raw/arm-qemu-initial-timeout.log) · [ARM32 回归](raw/arm-qemu.log)

原有 P1 AddOne 构建从源码重建后通过 smoke，原图和诊断图均保持 9 次 Decode，诊断图记录 9 次探针执行。[P1 构建](raw/p1-addon-build.json) · [P1 回归](raw/p1-addon-replay.json)

Windows 上的 ARM 编译器因加载依赖失败，切换到 Ubuntu 虚拟机的 GCC 11.4 完成交叉构建。虚拟机安装了 CMake 和 Ninja，构建后恢复了与临时 ARM GCC 冲突的原有 multilib 包。[Windows 工具失败](raw/arm-windows-tool-failure.json) · [虚拟机包恢复记录](raw/guest-multilib-restored.log)

Windows 独立状态探针通过 sherpa C++ 的只读状态入口，对比两段语音的所有成功 Decode。两段各 9 个 chunk 的 74 个循环状态张量在类型、形状和字节内容上全部一致，每步 CTC 文本与 token 序列也相同。[状态探针源码](raw/state_probe.cc) · [复跑入口](raw/replay_states.ps1) · [样本一](raw/state-1.log) · [样本二](raw/state-2.log)

固定后端工厂要求调用方先锁定并验证派生模型。当前回放入口检查原图、Reference、派生图、tokens 和语音波形的 SHA-256。生产启动的模型/工作表/库/设备组合校验、真实 M5 DMA、PL 与端到端板测待验。离线产物为 `deployable=false`。

实际命令、退出码及输入和日志哈希见[验收清单](manifest.json)。
