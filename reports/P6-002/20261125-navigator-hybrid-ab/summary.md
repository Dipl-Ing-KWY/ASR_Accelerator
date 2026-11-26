# P6-002 领航者真实 PL 流式推理配对验证

在 XC7Z020、ARMv7 Linux `6.12.40-xilinx-g31626ef92ff1` 上，用现有 HP0 GEMM 和 HP1 音频联合镜像完成固定投影集成。ORT Custom Op 将 OUT 和 FFN3 的当前量化输入交给 Linux HAL。M5 接收用户态快照，按冻结工作表逐块执行。HAL 在三方完成后拼回 INT32 输出并返回 ORT。[复跑入口与验收](../../../docs/verification/NAVIGATOR_HYBRID.md) · [固定投影规格](../../../docs/spec/implementation/M4_P5_001_FIXED_PROJECTION_BACKEND.md)

## 验证范围

- 同一份已录制 PCM 以 48 kHz 名义速率进样，224 块，每块 4,096 个 PCM 样本。两种模式均用同一个 ARM32 推理程序和两个 ORT intra-op 线程。CPU 模式加载原图，HYBRID 加载同源派生图。首条结果从开始重放计时，尾部以最后一块的名义可用时刻起算，模型初始化发生在重放之前。[原始录音与时间基准](../../P6-001/20261125-navigator-cpu-backlog/summary.md)
- 板上独立算术测试覆盖 OUT 和 FFN3，每处冻结输入、中心化零输入和稀疏非零输入均比较全部 24,576 个输出字节，另验证非法包长及用户态哨兵。六次成功调用各完成 96 个 work，通过后正常卸载。无设备或加载原始 CPU 图时，显式 HYBRID 启动失败。[数值记录](raw/numeric-board-quiet.log)
- 首轮配对的采集和推理共享 stderr，一条性能记录交错。原始证据保留。复测将两路日志分别写入 `ingest.log` 和 `recognizer.log`。[首轮原始证据](raw/target-evidence.tgz)

## 配对结果

| 指标 | CPU_ONLY | HYBRID |
|---|---:|---:|
| 首条非空转写 | 1.835 s | 4.319 s |
| 19.115 s 输入窗口内的非空中间结果 | 19 | 5 |
| 输入结束到 `final` | 9.251 s | 84.290 s |
| 输入结束时尚未体现在已发布结果中的 16 kHz 样本 | 107,867 | 251,227 |
| 全轮 Decode 墙钟累计 | 26.716 s | 101.802 s |
| 输入结束后的 Decode 墙钟累计 | 8.979 s | 83.632 s |

两种模式都消耗 305,835 个 16 kHz 样本，完成 30 次 Decode，发布一个 `final`。最终文本逐字相同，30 个共同 chunk 的中间文本也逐一相同。主机独立验收退出码为 0。[完成指标](raw/paired02/comparison.json) · [CPU_ONLY 原始转写](raw/paired02/target/cpu/results.jsonl) · [HYBRID 原始转写](raw/paired02/target/hybrid/results.jsonl)

`HYBRID` 每个 Decode 都有一笔 OUT 和一笔 FFN3，60 个 HAL job ID 与 M5 完成记录逐一对应。每笔 job 的 TX、RX 和 M6 各完成 96 个 work，全部报告零错误。GIC 61、62 和 63 实测各增加 5,760 次，CPU_ONLY 无 PL 提交。正常结束后模块已卸载，FPGA 仍为 `operating`，两个 overlay 保持 `applied`。[M5 记录](raw/paired02/target/hybrid/kernel.log) · [推理记录](raw/paired02/target/hybrid/recognizer.log) · [中断前](raw/paired02/target/hybrid/irq-before.txt) · [中断后](raw/paired02/target/hybrid/irq-after.txt) · [结束状态](raw/paired02/poststate.log)

当前执行路径使首条结果晚 2.484 秒，尾部多 75.039 秒。60 次 HAL 从提交 ioctl 到组装完整输出合计 69.607 秒。该区间包含内核的快照、逐块 DMA、守卫字节校验、完成同步及通道收尾，也包含用户态输出拼装。它还不足以把耗时细分到 PL MAC 或各个 DMA 阶段。CPU_ONLY 的 9.251 秒尾部中有 8.979 秒落在模型 Decode，管道写入阻塞与 Decode 重叠。[配对指标](raw/paired02/comparison.json) · [CPU 单线程约 20 秒尾部的分解](../../P6-001/20261125-navigator-cpu-backlog/summary.md)

当前范围为保存 PCM 的实板流式重放、两处投影和单进程执行。板载麦克风实时采集与 HYBRID 同时运行、长时间循环和完整故障注入矩阵归后续验收。配置标记为 `deployable=false`。

[源文件、规格、制品和证据哈希](manifest.json)
