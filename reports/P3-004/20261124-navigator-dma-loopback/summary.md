# P3-004 领航者 Simple AXI DMA 实板回环

2026-11-24 · XC7Z020 · ARM32 Linux `6.12.40-xilinx-g31626ef92ff1` · **传输子项 PASS** · `deployable=false`

板上数据路径为 `DDR → MM2S → AXIS 直连 → S2MM → DDR`。最终交付包从 SD 启动后的干净系统加载，包内四个文件均通过板端 SHA-256 校验。模块通过目标内核交叉构建、`W=1` 和 MODPOST，实板测试退出 0 并成功卸载。[探针规格](../../../docs/spec/implementation/M5_P3_004_DMA_LOOPBACK.md) · [构建日志](raw/p3004-transport-v4-build.log) · [实板运行](raw/transport-final-target.log)

| 验收 | 实板结果 |
|---|---|
| S2MM 就绪先于 MM2S | 读回接收 CR/SR、地址和 BTT，六次 armed 检查均匹配，包含无 TX 的超时用例 |
| 物理回环 | 8、13、256、4096 B 均收到两个成功回调，TX/RX cookie 完成，缓冲区逐字节匹配且保护区完整 |
| 实际长度 | RX 容量分别为 40、48、288、4128 B，完成后 S2MM_LENGTH 分别读回 8、13、256、4096 B。13 B 通过非整拍数据检查 |
| RX-only 超时 | 未提交 TX，RX 等待到探针期限。双通道终止、同步并读回 `HALTED=1, RS=0, RESET=0` 后，确认 RX 整块及 TX 内容保持初值 |
| 恢复后首包 | 重新获取两个通道，读回两边 IOC/ERR 中断使能，256 B 回环通过。最终再次证明双向停写，再回收缓冲区、释放通道、卸载模块 |

Simple 模式的 Linux provider 将 residue 置零。探针在复位或重装 RX 前读取 S2MM_LENGTH 取得实际接收字节数。双向终止后重取通道，使每一方向恢复自己的中断使能。探针的 50 ms 等待值用于触发无发送源超时，生产 deadline 仍待测。[固定 provider 审查](raw/reference-kernel.log) · [AMD LENGTH 寄存器说明](https://docs.amd.com/r/en-US/pg021_axi_dma/S2MM_LENGTH-S2MM-DMA-Buffer-Length-Register-Offset-58h)

早期构建将设备树 compatible 的匹配评分直接累计，导致合法设备在任何 DMA 启动前被拒绝。将评分转为布尔值后，诊断版本连续通过两轮，最终版本再从重启后的环境证明初始和恢复两个 READY 判据。另验证了启用参数、run ID 及日志去重的拒绝路径。独立脚本负例测试覆盖缺行、乱序、重复、失败和隔离。[初始拒绝](raw/transport-v2-target.log) · [重复运行](raw/transport-v3-repeat.log) · [日志校验负例](raw/runner-fake.log)

最终板测结束后已重启。板卡通过 COM3 自动进入 ttyPS0 的 root 会话，临时 FPGA 固件、设备树和测试模块均已清除。[重启确认](raw/transport-final-clean.log)

## 复跑

解包测试包后校验四份文件。在干净启动的板卡上，通过 FPGA Manager 将同包固件以 `asr-p3004-loopback.bin` 加载，确认 `operating` 后用 configfs 应用同包的 `navigator-staging-test.dtbo`。验证 provider 在 `0x40400000` 绑定，再使用新的 run ID 执行下列命令。测试期间由这一个模块独占两个 DMA 通道。[交付包](../../../artifacts/board/20261124-p3-004-navigator-dma-loopback/p3-004-dma-loopback.tgz) · [运行清单与哈希](manifest.json) · [本次加载记录](raw/transport-final-provider.log)

```sh
sha256sum -c SHA256SUMS
sh run_p3_004_dma_loopback.sh ./asr_dma_loopback.ko p3004_repeat_01 --run-dma
```

完整 P3-004 仍需 P3-003 的 M6 控制实现和 M5 内核 executor。START/DONE、TX/RX/PL 三方完成、在途取消、晚到 IRQ、close/remove、停机失败注入及持续压力均待专项验证。[下一项工作](../../../docs/AGENT_DEVELOPMENT_PLAN.md#17-当前下一任务与排期方式)
