# 领航者 HYBRID 配对流式板测

该入口使用验收过的 HP0 GEMM 和 HP1 Audio SG 联合镜像。测试工作流限定为 Zipformer Small CTC INT8 的 OUT 与 FFN3 两处固定投影，以及与本轮硬件身份匹配的派生图。板测配置 `deployable=false`。`/dev/asr-staging` 继续提供快照语义，板测执行的入口为 `/dev/asr-projection-exec`。[固定投影合同](../spec/implementation/M4_P5_001_FIXED_PROJECTION_BACKEND.md) · [联合镜像与整投影验证](../../reports/P6-002/20261125-hybrid-enablement/summary.md)

## 绑定和验收

- HAL 使用已冻结的工作表和 `PreparedJob`，按 work 顺序取出 96 个精确 TX 包。M5 按相同工作表验证投影、长度和设备身份，并从自己的输入快照逐块执行。用户只提供虚拟地址，M5 独占 DMA 编程。
- 每个 work 都要有 TX、RX 和 M6 成功完成，返回 96 个定长 INT32 tile。HAL 用 `copy_row()` 拼接完整输出并交给 ORT。任一个失败使当前投影失败。唯一 `job_id` 用于关联 M5 与 ORT 的 `chunk` 和 `invocation`。
- 启用 `HYBRID` 的 ARM32 程序在初始化前检查派生图和词表身份。固定运行入口不在设备缺失或执行错误时改用 CPU 参考后端。还未覆盖生产部署门禁、独立进程共享、故障注入矩阵和长时间实麦联合负载。
- 独立数值测试先用冻结包比较每处投影的全部 24,576 个输出字节，再把动态 A 设为新的 Za，核对缩放前 INT32 累加全部为零。最后给每行设置一个不同的非零中心化输入，用一次有符号乘法独立算出各输出元素的期望值。异常包长必须拒绝，输出哨兵保持原值。[板端数值用例](../../tests/dma/board/p6_002_projection_exec_numeric.c)

## 运行

1. 用板卡对应的内核和绑定的 M6 生成头构建执行模块。普通 sherpa 构建可以通过 CMake 的 `ASR_ENABLE_NAVIGATOR_HYBRID` 显式启用 Linux 后端。当前固定 ARM32 交叉构建使用项目里的 Ubuntu 虚拟机和锁定运行库。[模块构建](../../scripts/build/build_p6_002_projection_exec.sh) · [应用构建](../../scripts/build/build_p6_002_navigator_runtime.ps1)
2. 保持联合 bitstream 和两个 overlay 已加载。使用原模型、已验证的派生模型、同一 PCM 和运行库，执行板端数值测试、模式拒绝检查、`CPU_ONLY` 和 `HYBRID` 配对重放。默认两种模式各使用 2 个 ORT 计算线程，同一二进制和同一 4,096 样本分块节奏。[板端入口](../../scripts/benchmark/run_p6_002_navigator_hybrid.ps1) · [同一 PCM 的来源](../../reports/P6-001/20261125-navigator-cpu-backlog/summary.md)
3. 首条非空转写以开始重放为起点。尾部积压以最后一块的名义可用时刻为起点。该对比使用录音后的定速输入，权威时钟为板端 `CLOCK_MONOTONIC`，应用模型初始化在输入窗口之前。采集与推理分别写入 `ingest.log` 和 `recognizer.log`，保持每条时序记录完整。主机验收独立检查输入哈希日志、实际线程设置、转写、每个 Decode 的两笔 PL job、物理 IRQ 增量和没有缺失的内核事件。[主机验收](../../tests/dma/board/check_p6_002_hybrid_comparison.py)

固定 PCM 的实板配对、数值测试和时序证据见 [P6-002 验收报告](../../reports/P6-002/20261125-navigator-hybrid-ab/summary.md)。

CPU_ONLY、HYBRID 8×8 与 HYBRID 16×16 使用同一实录 PCM 的定时回放和相同的 ORT 双线程设置，逐条比对文本、样本边界、M5 作业、物理 IRQ 和时间。16×16 启用投影专用镜像，结束后恢复联合镜像。[三模式板测与复现入口](../../reports/P4-006/20261126-issue9-streaming/summary.md)

将 `-ProfileProjection` 传给配对入口可启用 ORT 与 HAL 的分阶段采样，并在基础配对验收后执行独立的剖析判据。输入保持双线程、同一 PCM 和联合镜像。M5 复用既有 M6 busy 计数器及 DMA callback，输出有重叠的诊断时间和可分解的 CPU 墙钟时间。[板上剖析、优化和复测](../../reports/P6-002/20261125-navigator-hybrid-profile/summary.md)

ARM32 运行时默认复用固定 B 模板。用 `ASR_PROJECTION_LEGACY_PACK=1` 启动板端配对脚本可选直接构包基线。与 `ASR_PROFILE_PROJECTION=1` 一起使用时记录构包的各阶段和缓存命中；比较端到端延迟时两边关闭这一细分开关。结果由板端配对检查和构包日志检查共同验收。[固定权重预打包报告](../../reports/P6-002/20261125-navigator-hybrid-prepack/summary.md) · [配对检查器](../../tests/dma/board/check_p6_002_hybrid_prepack.py)

## 板载麦克风整链

在同一联合镜像上，将 `asr_mic_live_probe.ko`、`asr_projection_exec.ko`、`mic-live-stream` 和 `asr-sherpa-hybrid` 与板端脚本放入一个目录。运行 `short` 并用检查器的 `--short-only` 验收，然后运行 `live`。Windows 启动器根据本轮采集启动和关闭标记播放指定 WAV，同时保存串口和 SHA-256 校验过的源 PCM 归档。板端在正常排空和安全卸载后，将归档的同一份 PCM 交给 CPU_ONLY。两种模式使用相同的前处理和两个 ORT intra-op 线程。[板端入口](../../tests/dma/board/run_p6_002_mic_hybrid.sh) · [Windows 启动器](../../scripts/benchmark/run_p6_002_navigator_mic_hybrid.ps1)

Mic 驱动保留早期诊断的 `CONFIG mode=CPU_ONLY` 字段，实际推理模式按 ORT 配置和 PL 作业确认。以板端 `last_open_ns` 为已确认的在录边界，必须看到非空中间结果变化和已完成的 PL 工作。音频关闭后的 PL 工作计入同一次流的排空，完整性由样本边界及唯一 final 证明。核对回放时分别验证 live 与 replay 的样本顺序以及各 chunk 文本。[独立检查](../../tests/dma/board/check_p6_002_mic_hybrid.py) · [板测报告](../../reports/P6-002/20261125-navigator-mic-hybrid/summary.md)

16×16 采用联合镜像。板端运行器与宿主验证器分别选择 `-ArraySide 16` 和 `--array-side 16`，先完成 2 个 period 的短采集，再做 224 个 period 的实麦语音采集及同 PCM 的双线程 CPU_ONLY 回放。16×16 使用真实 PL 身份、每个作业 24 个 work、HP0/HP1 四路物理 IRQ 及逐 work 时间戳核对并行。[16×16 实麦验收与证据](../../reports/P4-006/20261126-mic16-hybrid/summary.md)

同一执行器文件会话内，成功作业在检查双向 DMA 空闲、完成回调排空和 M6 完成应答后，保留两条通道及其 coherent 描述符内存。关闭文件时证明两条通道已停止，再复位 M6。出现硬件错误时立即走停止和隔离路径。共享 DMA 复位清除对侧中断使能，下一会话首次提交前才重新申请通道并证明就绪。性能日志兼容字段 `stop_reset_reacquire_ns` 在复用路径上记录作业的完成态读回，在错误路径上也包含恢复收尾。

## P6-003 稳定性试验

按 P6-002 的已校验资产运行独立短会话、识别子进程故障、有限的读取暂停以及持续 PCM 回放。重复启停查设备节点、独立会话、作业 ID、IRQ 和内存快照。进程故障只发信号给本次进程，采集安全停止后保留退出证据。长流使用归档 PCM，调用更新后的 feeder 时可为 replay 指定 896 个 period，默认的 short、live 和普通 replay 时长保持原配置。试验限值和当前未完成的真实板级覆盖见报告。[启停入口](../../tests/dma/board/run_p6_003_restart.sh) · [故障入口](../../tests/dma/board/run_p6_003_mic_fault.sh) · [暂停读取入口](../../tests/dma/board/run_p6_003_reader_pause.sh) · [持续回放入口](../../tests/dma/board/run_p6_003_long_replay.sh) · [P6-003 报告](../../reports/P6-003/20261125-navigator-stability/summary.md)
