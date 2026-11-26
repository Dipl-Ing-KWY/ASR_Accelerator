# P6-003 HP0 DMA 描述符复用与 CMA 复测

旧 M5 执行器每笔成功投影后都停止两条 HP0 DMA 通道、复位 M6、释放并重新申请通道。匹配板卡的 Xilinx provider 会为每条 Simple AXI DMA 通道申请一块 64 KiB 描述符表和一页 cyclic 辅助内存。重建两条通道每笔共周转约 136 KiB。共享 DMA 复位会清除对侧中断使能，恢复时仍要重新准备两条通道。[M5 实现](../../../ps/driver/asr_m6_joint_probe.c) · [构建与 provider 版本](raw/module-build.log) · [Linux DMAEngine API](https://docs.kernel.org/6.12/driver-api/dmaengine/client.html)

新版仅在双向 DMA 空闲、此次完成回调退出且 M6 已确认结束后发布成功，保留通道供同一文件会话的下一笔投影复用。关闭文件时证明双向已停止并复位 M6，下一会话首次提交前按需重新申请通道。硬件失败仍立即走停机证明和本地复位，证明失败时隔离并保留资源。

## HP0 实板对照

同一领航者 XC7Z020、联合镜像和 Linux 6.12.40-xilinx-g31626ef92ff1 上，旧版和新版交替各启动、卸载六次。每轮在同一文件描述符交替提交三组 OUT/FFN3，再关闭并重开，完成一笔 OUT。固定表每笔 96 项，使用 P1-006 冻结的 PARAM 头和独立生成的稀疏矩阵，检查每个 INT32 输出元素。

| 指标 | 旧版 | 新版 |
|---|---:|---:|
| OUT/FFN3 数值通过 | 42/42 | 42/42 |
| 同一会话内 coherent 映射改变 | 30/30 | 0/30 |
| 卸载后恢复原有三条映射 | 6/6 | 6/6 |

每轮 MM2S、S2MM、M6 各增加 672 次硬件中断。新版在同一会话内的映射逐条一致，重开后的首次作业重新申请通道并成功。前两次对照中新版全板 `CmaFree` 差额均为 0 KiB。旧版差额分别为 200、0 KiB，首轮先跑旧版。改用同源生成表读取投影长度后的复测重现两版的映射差异。本组数据证明了映射周转减少及资源回归，也保留了全板空闲计数随起始状态波动的证据。[映射与 IRQ 检查](raw/verification.json) · [最终版本对照](raw/board-generated.log) · [原始板上快照](raw/board-evidence.tgz)

ARM32 目标内核 `W=1` 构建、C11 测试程序交叉编译及 40 项主机验收判据单测通过。测试程序和板端测量入口可独立复跑。[数值检查](../../../tests/dma/board/p6_003_projection_cma.c) · [测量入口](../../../tests/dma/board/run_p6_003_projection_cma.sh) · [主机回归](raw/host-unittest.log)

## 原短实麦 HYBRID 启停复测

沿用同一音频模块、联合镜像、已验收的模型和两条 ORT intra-op 线程，只替换 HP0 执行器。原启停脚本六轮均完成。每轮采集两个音频 period、完成两笔真实 M5 投影、发布唯一 final，并正常卸载两个模块。全板 `CmaFree` 从 16,096 降为 15,780 KiB，316 KiB 的差额全部发生在第一轮，后五轮数值不变。64 KiB 原门槛本次仍为 **FAIL**。[板上快照](raw/hybrid-restart-memory.log) · [原判据复核](raw/hybrid-restart-verification.json)

启停脚本和独立检查器现同时核对每轮前后 DMA coherent 映射。使用新判据再跑六轮，功能和映射均通过，观察到的 DMA 映射每次都逐条恢复。全板 `CmaFree` 差额为 196 KiB，仍高于 64 KiB，所以本轮整体结果仍为 **FAIL**。两轮 316/196 KiB 差额的具体物理页归属仍待确认。HP0 在途故障恢复和长实麦运行也留待独立验收。[新判据复核](raw/hybrid-maps-verification.json) · [验收脚本](../../../tests/dma/board/check_p6_003_restart.py) · [版本与复现命令](manifest.json)
