# P4-005 领航者真实 8×8 GEMM 板端回放

在领航者 ARM32 Linux 实板通过冻结的 P4-005 回放。FPGA 真正执行 OUT work 0 和 FFN3 work 0，两个 256 B tile 都与独立 P1-006 Golden 逐字节匹配。完成证据包括 MM2S、S2MM 和 M6 三方事件、无 TX 超时中止、局部复位、重试和安全释放。修复后的独立 AWK 判据全部通过，驱动正常卸载。[目标日志](raw/replay-native02.log) · [三方事件](raw/native02/trace.log) · [停止证据](raw/native02-cleanup.log)

| 项目 | START 到三方最后完成事件 |
|---|---:|
| OUT work 0 | 306.35 µs |
| FFN3 work 0 | 188.92 µs |
| FFN3 work 0 恢复后重跑 | 181.89 µs |

这些时间包含 DMA 和 IRQ 观测。完整投影各有 96 个 work，工作循环、拼接和 ORT 接入属于后续范围。原始模块的兼容性诊断把 Linux 的正匹配分数写成整数，独立判据因此拒绝第一次日志。第二轮只规范化了三处诊断为布尔值，保留原有校验和验收条件。[首轮](raw/run.log) · [修复后的 ARM32 模块构建](raw/dt-trace-fix-build.log) · [计时](raw/native02/work-times.json) · [固件与输入身份](raw/native02/package_identity.txt)
