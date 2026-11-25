# M4.S04 文件输入 InferenceWorker 验收

InferenceWorker 在专用 owner 线程调用 backend，消费 M2 的有界 WaveQueue。结果使用 epoch、generation 和 chunk 绑定。RESET 受理与结果提交共用短锁，stream 退出和音频租约回收后才产生 ACK。调用方通过注入 backend 选择本次工作路径。[接口合同](../../../docs/spec/implementation/M4_INFERENCE_WORKER_FILE.md) · [源码](../../../ps/app/runtime/inference_worker.cc)

独立回归验证了空 EOF、单次 feed 产生零个或多个 Decode、非空 EOF、部分结果队列溢出顺序、重复/旧 epoch RESET、故障清理和下一代重新绑定。确定性阻塞用例覆盖 Decode、最终 Text 和 Destroy 中的 RESET。技术复核修正了绑定与 epoch 生效的顺序、EOF 清理中的控制竞态和故障结算后接收旧 RESET 的问题。最终测试按两槽控制预留核对 partial 保留顺序。[独立测试](../../../tests/ps_only/runtime/test_inference_worker.cc)

Windows 严格 C++11、Ubuntu ASan/UBSan 和 QEMU Cortex-A9 ARM32 通过相同的独立用例。Windows 真实 sherpa C API 使用原 Zipformer Small CTC INT8，重放两段已校验的 16 kHz 文件。两段均得到一次 final，各完成 9 次 Decode，转写与既有基线逐字相同。[复跑入口](../../../scripts/verification/run_m4_inference_worker.py) · [Windows 记录](raw/results.json) · [Ubuntu 与 ARM32 记录](raw/vm-worker.log) · [源码与证据哈希](manifest.json)

真实 PL 接入须为每次 Decode 绑定共享 RunContext，让 RESET 唤醒正在运行或等待设备槽的 Compute。M5 负责 cancel-and-drain 或离线隔离，所有 Compute 借用归还后再执行 Destroy 和 ACK。物理 MIC、实际 M5 DMA 和生产 HYBRID 属于后续集成验收。
