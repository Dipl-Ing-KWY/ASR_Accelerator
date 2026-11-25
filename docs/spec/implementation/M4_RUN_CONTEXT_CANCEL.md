# M4.S04 / M4.S05 RunContext 取消联动

适用 M04-TM-004/005/006/007/201 与 T-RUNTIME-03 的 PS 离线子项。复用[文件输入 worker](M4_INFERENCE_WORKER_FILE.md)和[固定投影的 RunContext](M4_P5_001_FIXED_PROJECTION_BACKEND.md)，维持 P5 的成功提交边沿。

- `fixed::RunContext::wait_cancelled_until(std::chrono::steady_clock::time_point) const` 等待当前 run 的取消标志。取消已发生或在等待中被观察到则返回 true。等待结束仍未观察到则返回 false。false 只表示本次观察未得到取消信号。它不提供 DMA 终态或资源复用依据。cancel 幂等，使用与提交检查相同的短锁修改谓词，并唤醒全部等待者。
- owner 线程在每次 Decode 前，以当前 epoch、generation 和下一待提交 chunk 创建一个新的共享 RunContext。与 RESET 受理共用短锁安装 context。安装是调用许可边沿，先受理 RESET 则跳过此次 Decode。安装后受理 RESET 时，已获许可的 DecodeRun 仍可进入，支持取消的 backend 入口须检查同一 context。chunk 达到上限时走故障清理。下一次 Decode 使用独立的 context。
- `InferenceBackend::DecodeRun(const std::shared_ptr<fixed::RunContext>&)` 在 owner 线程调用。默认实现调用既有的 `Decode()`，兼容同步 CPU backend。需要 ORT 取消的适配器使用该 context 包住同一次同步 ORT Run，并在 Run 返回时收回 Compute 借用。内部 ORT 工作线程通过注册态取得该 context。
- RESET 受理后，在短锁内关闭旧结果门禁并取消当前 context。控制线程只修改控制对象。锁序为 worker 控制锁再到 RunContext 的短锁。RunContext 的操作不回调 worker 或 backend。任何库调用、等待、DMA 排空或 stream 销毁均在控制锁外。
- DecodeRun 返回或抛出后，worker 移除本次 context；此时适配器须已归还本次 Compute 的借用。后端如有实际外部资源义务，返回前须完成 M5 的安全排空或明确隔离。等待收到取消、等待超期或者 CPU 解码返回不提供真实 DMA 停写证明。worker 等同步调用返回，先按现有规则回收租约与销毁 stream，再发 ACK。

独立验证覆盖取消前后等待、超期后仍可收到取消、重复取消、两个等待者、context 的 epoch/generation/chunk，以及 RESET 唤醒后后端仍占用资源的受控场景。主 Agent 复跑已有文件路径和 P5 固定投影 ORT 回归。真实设备等槽或 WAIT 的唤醒接线、排空和隔离留待 M5 集成。

同步会话适配器使用 [固定投影 ORT Run 绑定](M4_FIXED_ORT_RUN_BINDING.md) 管理注册态借用。
