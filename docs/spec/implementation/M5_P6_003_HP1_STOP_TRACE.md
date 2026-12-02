# P6-003 HP1 停采分阶段诊断

适用于领航者 XC7Z020 的有限实麦探针、224-period 夹具及原联合镜像。以 Linux `6.12.40-xilinx-g31626ef92ff1` 和 `build_navigator_mic_live_probe.sh` 锁定的 provider 为基线。关联 [M05-ERR-001/002](../05_SHARED_MEMORY_DMA.md#m05-err-001)、T-DMA-04 和 [Issue #2](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/2)。

探针用单调时钟为每个 `ASR_MIC STOP_STAGE` 记录 `begin` 和 `end`。`end` 的 `rc` 是该阶段已知的返回值或轮询结果。

| 阶段 | 可据日志确认的动作 |
|---|---|
| `source_abort` | 在已有错误路径写入 ABORT 并读回 GPIO。该读回证明访问返回，源关闭仍需独立状态证据。 |
| `provider_terminate` | DMAEngine 调用 Xilinx provider 的停止入口返回。该版本内部依次尝试 halt、reset 和描述符清理，入口返回 0 时仍须检查寄存器。 |
| `provider_drain` | provider 首次 tasklet 同步返回，对应原 `dmaengine_terminate_sync()` 中的同步步骤。 |
| `halt_readback` | 轮询 RUN 和 RESET 清零、HALTED 置位。 |
| `irq_sync` | HP1 中断处理同步返回。 |
| `callback_drain` | IRQ 同步后再次等待 provider tasklet 退出。随后用 `DMA_STOP` 记录最终 CR/SR。 |
| `source_reset` | 在错误路径取得 DMA 停写证据后，执行源局部复位并读回 ready、空闲和无待交付 beat。 |

在串口或完整内核日志里定位最后一个没有配对 `end` 的 `begin`。若停在 `provider_terminate`，后续应在匹配的诊断内核分别对 `xilinx_dma_stop_transfer`、`xilinx_dma_chan_reset` 和 `xilinx_dma_free_descriptors` 取证。若停在 `provider_drain` 或 `callback_drain`，则收集 tasklet 与回调执行证据。结论须记录内核版本、provider 哈希和日志是否有缺口。

## 基线与实板验收

先复跑 `tests/dma/board/run_p6_003_mic_close.sh <module.ko> <new-directory> fixed`，再用 `python3 tests/dma/board/check_p6_003_mic_close.py --require-stop-trace <evidence-dir>` 核对阶段顺序、224 个有效回调、无迟到回调和卸载后映射回归。这一用例验证读端先关闭、后台采完后停机的行为。历史日志可用原命令复核。

即时停止的实板验收继续按开发计划，先在 HP0 无作业时分别证明停止请求命中了半个 period 和 `TVALID=1`、`TREADY=0` 的待交付 beat。在冻结期限内核对停写、回调排空、卸载和重开。若 provider 可能永久阻塞，需要独立监督报告 `OFFLINE` 并确认 DMA 资源仍被保留。即时停止触发入口、独立实板超期监督和期限参数仍待完成，本增量保留未知期限为 TBD。
