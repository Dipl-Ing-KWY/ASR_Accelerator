# P5-001a 固定投影 ORT 与 HAL 离线验收

真实 ONNX Runtime 1.24.4 CPU EP 调用测试域的固定投影。算子以同源生成的映射识别 `out` 和 `ffn3`，将输入交给 `PreparedJob`，再由显式注入的主机后端解包计算并组装完整 INT32 输出。[实现合同](../../../docs/spec/implementation/M4_P5_001_FIXED_PROJECTION_BACKEND.md) · [复跑入口](../../../scripts/verification/run_p5_001_fixed_projection_backend.py)

| 验收 | 实际结果 |
|---|---|
| 固定包和整数输出 | 192 个 work 的 TX 和 RX 按字节匹配独立参考。两种投影的各 6,144 个 INT32 元素与从原 A/B/Za 独立计算的 INT64 结果一致 |
| 同一次 ORT Run | 两个节点共享同一 RunIdentity，使用两个不同 invocation sequence，完整输出均正确 |
| 输出保护 | 两种投影通过错误预分配输出、非法输入、11 类后端异常或协议错误、预先取消与执行中取消。拒绝时预分配输出保持原值 |
| 同源生成与兼容性 | adapter 按显式投影身份生成 shape 映射，host backend 使用同一包的分片和拷贝计划。既有 HAL 默认生成表哈希和两投影打包回归均通过 |

Windows x64 与 QEMU Cortex-A9 上的 ARM32 都通过相同源码和夹具的真实 ORT 测试。报告保存交叉编译、ARM hard-float 属性及 ORT 库身份。设备提交、DMA、板上性能和生产 HYBRID 验收仍待后续集成。[Windows 验收](raw/windows-ort.log) · [ARM32 验收](raw/ort-a9-run.log) · [原 HAL 回归](raw/hal-regression.log) · [命令和哈希](manifest.json)
