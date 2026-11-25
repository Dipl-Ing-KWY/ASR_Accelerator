# P1-003 ARM32 板上推理

**结果 PASS。** 2026-11-22 在领航者 XC7Z020、PetaLinux 2025.2、ARMv7 hard-float 上运行 `sh "$work/run.sh"`。输入是 SD 卡复制到 RAM 的 P1-003 测试包。证据为用户提供的串口输出，板端工作目录为 `/tmp/p1-003.jBRYIh`。测试脚本报告 PASS，终端日志未单独记录 shell 的退出码。[串口输出](serial-user.txt) · [板上预检与 SD 校验](../20261122-arm32-board-preflight/summary.md)

测试包 `SHA256SUMS` 的 SHA-256 为 `77d675d565d18f152a11275d3f9e5d1e54924a97b066e52edd00babf323d5ddf`，启动镜像 `image.ub` 的 SHA-256 为 `7f3e5bc08706125bc3b694c82cc8305954d410ca24df62888e2b619e4521a13c`。[测试包清单](../../../artifacts/deploy/20261122-p1-003/p1-003-smoke/SHA256SUMS) · [启动包清单](../../../artifacts/board/navigator_petalinux_20261122/SHA256SUMS)

| 核验项 | 实测结果 |
|---|---|
| 测试输入与运行库 | 12 个文件 SHA-256 全部匹配 |
| Zipformer INT8 原图、单线程 CPU | 文本与 PC 基线逐字节相同，decode 9 次，AddOne 调用 0 次 |
| 带最小 Custom Op 的探针图、单线程 CPU | 文本与 PC 基线逐字节相同，decode 9 次，AddOne 调用序列严格为 1 至 9 |

脚本比较板端实际写入的两个 stdout 和 PC 基线，检查原图 stderr 无探针调用，并逐字节比较探针 trace。串口粘贴出现了 `�`，而板端 stdout 比较已经通过。本机 Vitis 串口扩展按接收分块调用 UTF‑8 解码且没有保留跨分块序列，符合串口显示中的替代字符现象。[板端脚本](../../../scripts/verification/run_p1_003_board.sh) · [PC 参考 stdout](../../../artifacts/deploy/20261122-p1-003/p1-003-smoke/expected.stdout) · [探针参考](../../../artifacts/deploy/20261122-p1-003/p1-003-smoke/expected.trace)

证据覆盖 M4.S02、M4.S05 及 M04-IF-001、M04-IF-002、M04-TM-001 对应的 T-RUNTIME-01 最小注册和实际会话子项。探针为 `deployable=false`。完整三模式、DMA 后端及板端部署负例按后续任务验证。P1-004 接续测量 ARM32 CPU 基线与性能。[验证计划](../../../docs/verification/TEST_PLAN.md) · [开发计划](../../../docs/AGENT_DEVELOPMENT_PLAN.md)
