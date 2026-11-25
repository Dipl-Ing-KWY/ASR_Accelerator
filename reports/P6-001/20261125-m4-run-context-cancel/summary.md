# M4.S04/S05 RunContext 取消联动验收

InferenceWorker 为每次 Decode 安装独立的 RunContext，以 epoch、generation 和下一 chunk 标识。RESET 受理时关闭旧结果的发布门禁，并唤醒该 context 上的等待者。受控后端在收到取消后继续持有清理门，期间无旧结果、无 Destroy、无 ACK。后端返回或抛出后，worker 先销毁 stream，再发 INTERRUPTED 和 RESET ACK。现有同步 CPU backend 继续走原来的 Decode 接口。[实施合同](../../../docs/spec/implementation/M4_RUN_CONTEXT_CANCEL.md) · [Worker](../../../ps/app/runtime/inference_worker.cc) · [共享 RunContext](../../../ps/include/asr_fixed_projection_backend.h)

| 验证范围 | 结果 | 证据 |
|---|---|---|
| T-RUNTIME-03 独立软件测试 | Windows C++11、Ubuntu ASan/UBSan、QEMU Cortex-A9 ARM32 全部通过。覆盖预取消、重复取消、等待超期、双等待者、chunk/generation 绑定、RESET 清理门和后端异常。 | [测试源码](../../../tests/ps_only/runtime/test_inference_worker.cc) · [Windows](raw/m4-windows-results.json) · [Ubuntu 与 ARM32](raw/m4-vm-worker.log) |
| 唤醒判据反例 | 临时构建副本中禁用 `notify_all`，断言在期望位置失败。项目源码使用启用通知的版本。 | [反例记录](raw/missing-notify.json) |
| 真实 sherpa 文件回放兼容性 | Windows 原版 Zipformer Small CTC INT8 的两段锁定输入转写与基线逐字相同，每段 9 次 Decode。 | [第一段](raw/sherpa_sample_1.log) · [第二段](raw/sherpa_sample_2.log) |
| P5-001a 固定投影回归 | Windows 和 QEMU Cortex-A9 的真实 ORT CPU 会话通过双节点、独立参考数值、取消及错误回归，使用显式合成后端。 | [Windows](raw/p5-windows-results.json) · [ARM32](raw/p5-ort-a9-run.log) |
| 生产集成与实板 | NOT_RUN。Worker 到固定投影 ORT Run 的实际绑定待接入，真实 DMA 等待唤醒、停写/隔离及 MIC→ASR→PL 端到端待验。 | [开发计划](../../../docs/AGENT_DEVELOPMENT_PLAN.md#17-当前下一任务与排期方式) |

Astra 审查了 worker 控制锁到 RunContext 短锁的顺序、取消谓词及同步调用的所有权。Luna 分别实现功能与独立测试。主 Agent 复核关键边沿，并以源码与规格 SHA-256 固定正式快照。命令、退出码、输入及日志摘要见[验收清单](manifest.json)。
