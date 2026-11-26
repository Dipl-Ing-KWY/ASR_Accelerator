# P6-002 音频 SG 与真实 GEMM 板级联合验证

实验镜像将现有 8×8 GEMM 接在 HP0，将 ES8388 采集的 Audio SG 接在 HP1。两个 DMA provider 已在同一启动会话绑定。Vivado setup WNS +0.101 ns，hold WHS +0.054 ns，两路均在板上完成独立验证。镜像用途为 `JOINT_PROBE`，配置 `deployable=false`。[板端加载](raw/joint/program.log) · [时序](raw/joint/implemented_timing.rpt) · [布线](raw/joint/route_status.rpt)

物理录音开始后约 2.39–2.50 秒间，P4-005 的 OUT work 0、FFN3 work 0、超时中止和恢复重跑全部完成。OUT 和 FFN3 tile 与独立 Golden 逐字节一致。同期 `CPU_ONLY` 从板载麦克风收到 224 个 SG 块和 224 次音频 IRQ，录音期间给出 13 条非空中间结果。两路驱动均正常退出，重叠关系由板上同一单调时钟验证。[GEMM 回放](raw/joint/target.log) · [重叠证据](raw/joint/overlap.json) · [音频判据](raw/joint/mic-verifier.log)

联合镜像另外通过了两组完整冻结投影。OUT 和 FFN3 每组执行 96 个 tile，共 192 个 tile，所有 TX、RX 和 M6 完成事件齐全。两个 `32×192` INT32 输出均为 24,576 B，独立验证用 P1-006 的 tile Golden 和复制表重建整张量，确认整张量 SHA-256 匹配。OUT、FFN3 的首个 work 开始到最后三方完成分别为 1,277.444 ms 和 1,180.923 ms。这是带逐 tile 日志、缓冲区哨兵检查和 Golden 对比的诊断耗时。[板测验收](raw/full/host-oracle.log) · [三方事件统计](raw/full/tripartite.json) · [OUT 证据](raw/full/asr_p6_full_out01/terminal.log) · [FFN3 证据](raw/full/asr_p6_full_ffn01/terminal.log)

联合测试把冻结投影 tile 与 CPU 转写并行运行，完整投影测试同样使用冻结输入。模型 Custom Op 的现有工厂仍为 CPU 参考后端，Linux staging 只提供快照和 token。将当前语音产生的 A 和 Za 经 M5 executor 提交、等待、拼接，并由 HAL 返回 ORT 的路径仍缺失。真实 `HYBRID` 的转写、首条延迟和尾部积压待验。同一份音频和按速重放基线已保存，板端诊断派生模型也已完成哈希核对。[CPU 基线与输入](../../P6-001/20261125-navigator-cpu-backlog/summary.md) · [M5/HAL 接手任务](PS_EXECUTOR_HANDOFF.md) · [板端收尾](raw/full/board-poststate-v3.log)

Vivado 成功写出联合镜像后以 `0xc0000005` 退出，镜像随后通过 Bootgen 转换、哈希核对及本轮板测。上传完整冻结向量时初次串口超时，已核对板端文件前缀后续传尾部，并再次核对整包。板端保留联合镜像与 overlay，三个测试模块均已卸载，启动卡未写入。[Bootgen](raw/joint/bootgen.log) · [续传完整性](raw/full/upload-joined.log) · [证据与构建清单](manifest.json)
