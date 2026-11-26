# P6-003 领航者 HYBRID 长流、启停与恢复

沿用 P6-002 的板卡、联合镜像、模型、权重模板、Audio SG 和 M5 执行器。ORT 固定为两个 intra-op 线程。此次只验证功能、资源和生命周期。[开发计划 §11](../../../docs/AGENT_DEVELOPMENT_PLAN.md#11-p6--end-to-end-asr-integration) · [P6-002 实麦闭环](../../P6-002/20261125-navigator-mic-hybrid/summary.md)

## 启停与进程故障

- 6 次独立的短实麦会话均通过。每次收到 2 个 SG period、归档 8,192 个 48 kHz 样本、处理 2,731 个 16 kHz 样本，完成两笔 PL 投影并发出唯一 final。每轮 HP1 增加 2 个 IRQ，HP0 MM2S、S2MM 和 M6 各增加 192 个 IRQ。每轮前后模块及设备节点均不存在，同次启动中的 M5 job ID 保持单调。采集驱动的固定 epoch 仍为 1，会话隔离由进程、设备重建和 job ID 证明。[重复启停证据](raw/restart-verification.json)
- 全局 CmaFree 从 14,400 KiB 降至 13,964 KiB，差 436 KiB，超过事前设定的 64 KiB 探针门槛。SUnreclaim 增加 96 KiB，低于该项 1,024 KiB 门槛。两者是全板计数。当前目标内核没有可用的 CMA debugfs、sysfs 或 tracefs 分配跟踪入口，因此此结果保留为 FAIL，分配归因待单独测量。[各轮资源快照](raw/restart-verification.json) · [诊断能力检查](raw/fault-poststate.log)
- 在真实录音中观测到 PL 作业完成后，于开录后 2.433 秒向当前馈入器的识别子进程发送 SIGTERM。识别进程以信号 15 退出，馈入器报错并以 1 退出，旧流没有 final 或模式切换。之后 HP1 继续产生 196 次采集回调并安全停机。确认执行器无打开引用后进行普通卸载，随后重新创建短会话，实麦、两笔 PL 投影和唯一 final 再次通过。此项覆盖子进程故障和重建，DMA 传输中的注入与恢复另行验收。[故障与新会话证据](raw/fault-verification.json)

## 实麦背压

在一次 224-period 实麦 HYBRID 录音中，已有 PL 作业完成后暂停 Linux 馈入器 2.042 秒。内核在暂停窗口记录 24 次 HP1 period 回调和 3 笔完整 M5 作业。恢复后 224 个 period 全部写入，30 次 Decode 后发布唯一 final。相同归档 PCM 在板端校验哈希并由 CPU_ONLY 重放，30 条中间文本及最终文本一致。两个时序下的管道读批次不同，27 条中间结果的发布水位不同，最终均覆盖 305,835 个样本。实麦原始文件保留在板上，本机归档保留其两次校验的 SHA-256 和双模式日志。[完整验收](raw/pause02/verification.json) · [板端归档核对](raw/pause02/target/pcm-recheck.txt)

`/proc/vmallocinfo` 中的 DMA coherent 虚拟映射在开始前、暂停时和卸载后的数量分别为 3、235、3。结束后的 3 条映射逐条恢复到暂停前基线。虚拟映射回收是本次有限实麦测试的正向证据，六轮循环的全局 CMA 空闲页门槛仍标 FAIL。首轮暂停脚本使用逻辑路径匹配进程，板端 `/tmp` 为符号链接，导致注入未触发。修正为物理路径后重新运行并验收。[首次路径核对](raw/pause/path-diagnosis.log) · [复测映射计数](raw/pause02/verification.json)

## 试验边界

后续板上对照在只装卸驱动时复现 300 KiB 的 CMA 差额。每轮卸载后恢复到相同的三条 DMA coherent 映射，短实麦卸载后的 CMA 计数也出现部分回升。[CMA 差额排查](../20261125-navigator-cma-diagnosis/summary.md)

长期单会话使用 P6-002 归档的实麦 PCM 重复四次，以 48 kHz 原节奏连续馈入同一个识别会话。该子项测量推理进程 RSS、样本连续性、PL 完成和尾部排空。试验上限为 RSS 高水位 300 MiB，后半程相对其中点的 RSS 增长最多 16 MiB。缺少等价的生产长稳冻结指标，本轮数据保留为实验值。

76.459 秒名义输入窗口的双模式板上回放通过。各运行一次，完整消费 896 个输入 period 和 1,223,339 个 16 kHz 样本，各完成 120 次 Decode，120 条 partial 和唯一 final 的文本一致。HYBRID 的 240 笔真实投影与 M5 作业逐笔相符，HP0 MM2S、S2MM、M6 各增加 23,040 个 IRQ。HYBRID 进程 RSS 高水位为 89,160 KiB（约 87.1 MiB），后半程最大增量 10,044 KiB，低于两项试验门槛。HYBRID 的馈入器在名义输入结束后 57.109 秒完成所有写入与重采样尾部，证实这轮压力下处理存在积压。[长流验收](raw/long-verification.json) · [HYBRID 资源采样](raw/long/hybrid/process.csv)

当前联合镜像的真实采集上限为 224 个 period，内核探针的采集期限为 25 秒。连续实麦采集、SG 描述符耗尽、实际 DMA 中断故障和长期并发资源验收属于未闭合范围。单会话 PCM 重放、短周期重建或有限暂停均不代表整个 P6-003 或 G4 通过。[测试计划](../../../docs/verification/TEST_PLAN.md)

主机回归通过 38 项板测脚本判据，并通过前处理、Inference Worker、DMA 完成逻辑、SG period 所有权、采集会话和有限采集 RTL 回归。最后确认两个测试模块及其设备节点均已释放，联合镜像仍保持工作状态。[结束板态](raw/board-final.log) · [命令、源码和证据清单](manifest.json)
