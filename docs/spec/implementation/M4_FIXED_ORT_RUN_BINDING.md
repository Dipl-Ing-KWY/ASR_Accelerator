# M4.S04/S05 固定投影 ORT Run 绑定

本子项验证 T-RUNTIME-03 的 PS 路径。沿用 [RunContext 取消联动](M4_RUN_CONTEXT_CANCEL.md)和[固定投影合同](M4_P5_001_FIXED_PROJECTION_BACKEND.md)。

- `Registration::run_with_context(std::shared_ptr<RunContext>, const std::function<void()>&)` 由唯一 session owner 调用。回调同步执行当前 Registration 对应的 ORT session。session/options 与该 Registration 的既有生命周期保持不变。
- 空回调在绑定前拒绝。`begin_run` 成功后，在调用回调前检查 context 的取消标志。已取消时抛出 `std::runtime_error`，消息为 `asr.fixed/cancelled`。`begin_run` 失败时保留原绑定，绝不调用 `end_run`。已绑定路径在回调正常返回或抛异常后都显式 `end_run`，之后才返回或传播异常；已有 `end_run` 的在途借用保护仍适用。
- 回调自己的结果留在私有暂存，调用方在同步接口正常返回后才可消费。已经通过入口检查的 Run 由 Custom Op 在既有检查边沿观察取消。晚到 RESET 与文本发布的裁定沿用 worker 的结果门禁。回调不得安排异步 Run、手工改变当前绑定或吞掉需要向上报告的 ORT 异常。
- 独立验收使用真实 ORT、固定双节点图与可控 PS 后端。验证一次 Decode 的两个节点使用同一 context 及递增 invocation，取消后受控后端先保留借用，期间没有旧结果、Destroy 或 ACK；释放后观察 ORT 取消、借用归还及解绑，再观察 Destroy 和 ACK。检查进入前取消、异常后的另一次绑定和绑定冲突不解绑原 context。

生产 sherpa 推理调用点和真实 M5 等待、排空或隔离另行接入。本子项由受控音频 backend 驱动实际 ORT 图，合成夹具保持 `deployable=false`。
