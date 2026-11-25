# M4.S04/S05 固定投影 ORT Run 绑定验收

`Registration::run_with_context` 复用固定投影的注册态，把 worker 的同一个 per-Decode context 绑定到一次同步 ORT Run。绑定前检查空回调，绑定后检查取消。回调正常返回或抛异常时先解绑，绑定冲突保留原 context。[接口规范](../../../docs/spec/implementation/M4_FIXED_ORT_RUN_BINDING.md) · [实现](../../../ps/ort_custom_op/fixed_projection_op.cc)

| 验证范围 | 结果 | 证据 |
|---|---|---|
| T-RUNTIME-03，真实 ORT 双投影测试图 | Windows 和 QEMU Cortex-A9 ARM32 通过。两个节点借用同一 worker context。第二个 Compute 收到取消并停在受控清理门时，无旧结果、Destroy 或 ACK。放行后从 ORT 收到取消错误，在 Destroy 入口证实已解绑，随后收到 ACK。同一个 worker 可进入新一代继续执行。 | [独立测试](../../../tests/ps_only/runtime/custom_op/test_fixed_projection_backend.cc) · [Windows](raw/windows-results.json) · [ARM32](raw/ort-a9-run.log) |
| 完整 Zipformer 语音探针 | Windows ORT 1.24.4，原图对比仅更换两个固定投影域的派生图。使用同一文件的三个连续语音 chunk。两边各自反馈 74 个状态输入，每 chunk 的 logits 和 74 个状态逐位一致，两处固定投影每 chunk 均执行。 | [输入和派生图哈希](raw/prepare-multi.log) · [结果](raw/probe-multi.log) · [复跑](raw/replay_full_graph.ps1) |

技术复核发现独立测试早期的 teardown 先销毁了注册对象，复跑重现了 Windows 访问异常。修正测试对象寿命并让 worker 主动完成第二次 RESET 后，使用最终快照重新验收。[早期失败记录](raw/initial-test-teardown-failure.json) · [正式验收清单](manifest.json)

完整图探针直接运行 ORT，使用显式 PS 后端和固定的测试域，标记 `deployable=false`。sherpa 的实际 Decode 调用点、完整转写、真实 M5 等待与安全排空以及实板结果待验。此次只读复用已锁定的原模型、Reference 模型和 WAV。
