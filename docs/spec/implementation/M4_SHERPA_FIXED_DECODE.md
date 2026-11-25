# M4.S02/S04/S05 sherpa 固定投影 Decode

适用 T-RUNTIME-02/03 的 PS 离线完整语音子项。复用 [固定投影 ORT Run 绑定](M4_FIXED_ORT_RUN_BINDING.md) 和 [文件 worker 合同](M4_INFERENCE_WORKER_FILE.md)。

- `ps/app/runtime/sherpa_adapter.h` 提供 `make_sherpa_backend(const std::string& model, const std::string& tokens, std::shared_ptr<fixed::Backend> projection_backend)`，返回 `std::unique_ptr<InferenceBackend>`，命名空间 `asr::runtime`。不注入时运行原版模型 CPU 路径。注入时固定投影 backend 由当前 recognizer 持有，选择必须显式，任何异常都不得回退 CPU_ONLY。使用现有固定 profile 的单流、16 kHz/80 维、CPU ORT 1 thread、greedy、禁用 endpoint。文件 EOF 使用既有回放合同的补静音策略，不改变模型或公共音频规格。
- 上游补丁仅在固定投影构建选项启用时生效。用显式 C++ 参数从 `DecodeRun` 传递同一 context，经过 `OnlineRecognizer` 和单流 CTC 到 Zipformer2 的同步 `Session::Run`。ORT 在 session 选项中完成注册，注册对象覆盖 options 与 session 的整个生命周期；上游其它模型、C API、批量路径不消费 context。固定路径收到空 context 或传统无 context Decode 时失败，不进入 ORT。未注入模式沿用普通 Decode。
- ORT 输出留在局部，scope 解绑成功后交还 sherpa CTC。取消或运行异常传播到 worker，旧 stream 被销毁，后续同一 recognizer 从全新 stream 初态开始。由于 sherpa 在 Forward 前转移旧状态，禁止复用失败 stream。RESET 受理和 ACK 保持既有 worker 门禁，控制线程不调用 sherpa。
- 独立验证使用两个现有 hash 锁定的 16 kHz 真实语音及同一 worker 流程。原图与离线派生图逐段比较转写和 Decode 计数，每次固定 Decode 检查两个指定投影和 RunContext 身份。用受控固定后端在真实 sherpa Decode 中触发 RESET，检查解绑/清理之后才 ACK，随后用新 stream 重放；验证中记录投影、epoch、generation、chunk 和 invocation。完整图状态张量的直接探针作为既有参考，新验证如未采集状态张量则只报告完整转写与 chunk 轨迹。

派生图仅允许把两个已核验 Reference 节点的域从 `asr.ref` 改为 `asr.test.hal`，保存到 `build/`，保留原始模型及 Reference 包。固定初版不支持批量注入、真实 DMA 或部署模式，产物标识 `deployable=false`。
