# P1-003 实际 sherpa 会话验收

**Windows x64 实测 `PASS`。** 使用锁定的 sherpa-onnx v1.12.40 源码、ORT 1.24.4 SDK 和 LLVM-MinGW Clang 22.1.8，从干净工作目录构建带补丁的 C API。构建和验证命令、输入与二进制哈希、退出码见[构建记录](build_manifest.json)及[执行记录](manifest.json)。

| 对照 | 实际结果 |
|---|---|
| 带补丁 sherpa 运行固定原图 | 退出 0，解码 9 个块，`AddOne` 调用 0 次，识别文本与 P1-002 独立基线一致 |
| 带补丁 sherpa 运行非部署探针图 | 退出 0，解码 9 个块，`AddOne` 调用序列逐次为 1 至 9，识别文本与独立基线一致 |
| 未打补丁的发行库 | 固定原图退出 0，解码 9 个块且文本一致。探针图创建会话失败，进程退出码为 `0xE06D7363`。该进程未输出详细诊断，独立 ORT 负例记录了缺注册错误 |
| 直接 ORT 参考 | 未注册拒绝建会话。注册后两次 Run 的 8 个 `float32` 输出与独立 `x+1` 参考一致，Compute 计数为 2。[最终复跑](../20261120-ort-direct-recheck/run.log) |

`AddOne` 注册发生在 Zipformer2 CTC 创建实际 ORT `Session` 之前，注册对象的生命周期覆盖会话和 `SessionOptions`。本次执行覆盖文件加载路径。探针在只读原图外生成，将 `asr.poc::AddOne` 与标准 `Sub(1)` 串接到特征输入。该 fixture 的判据是文本和调用计数，浮点加减会产生舍入。正式 PL 路径和部署合同按后续工作包验证。[补丁](../../../third_party/patches/sherpa-onnx-v1.12.40-zipformer2-ctc-custom-op.patch) · [直接 ORT 裁判记录](../20261120-m4-referee/summary.md)

ARM32 的运行库和两个 smoke 程序已交叉链接。板卡执行与目标 rootfs ABI 验证仍为 `BLOCKED`，P1-003/T-RUNTIME-01 的板级验收保持待完成。[ARM32 证据](../20261120-armhf-final/summary.md) · [复跑命令](../../../docs/verification/P1_003_RUNTIME_SMOKE.md)
