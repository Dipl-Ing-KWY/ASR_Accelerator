# P6-003 实麦 reader 提前关闭与 HP1 DMA 回收

**通过有限实麦提前关闭及回收子项。** 同一领航者 XC7Z020、联合镜像、Linux 6.12.40-xilinx-g31626ef92ff1 上，应用读取两个 16,384 字节块后关闭文件。旧模块在 `close()` 中等到 224 个块全部采完，阻塞 18.93 秒。修复版的 `close()` 实测约 0.01 秒，时间由板端 `/proc/uptime` 采样，分辨率为 0.01 秒。[旧版串口](raw/deferred-before-board.log) · [新版串口](raw/deferred-after-board.log)

实麦在途期间直接调用 Xilinx DMAEngine `dmaengine_terminate_sync()` 的实验卡在调用内部。串口记录了两个成功的 period 和 `DMA_TERMINATE_BEGIN`，在 24 秒试验窗口内缺少 `DMA_TERMINATE_END`，Linux shell 需要板级复位恢复。该 API 同时等待传输和回调停止。当前证据定位到同步停止调用，尚未分辨 provider 内部的停止、复位、硬中断或 tasklet 同步。[在途停止试验](raw/trace-after-board.log) · [Linux DMAEngine API](https://docs.kernel.org/6.12/driver-api/dmaengine/client.html)

当前一次性探针让 worker 独立持有模块及 DMA 资源。应用关闭后，有限采集继续写入预留缓冲区，收到末拍后再终止 DMA、同步 IRQ 和回调。停止证明失败时保留模块引用和资源。这条路径仍会完成已配置的物理录音批次。产品级持续麦克风的即时停采、故障恢复和描述符复用单独验收。[M5 停止合同](../../../docs/spec/05_SHARED_MEMORY_DMA.md) · [实现](../../../ps/driver/asr_mic_live_probe.c)

## 检查结果

- 独立检查器通过新模块的实板回收证据。224 个有效 period 顺序连续，文件关闭后仍有回调，DMA 停止完成后无晚到回调。关闭后模块引用仍在。停止时 CR 显示 RUN 和 RESET 清零，SR 显示 SG 和 HALTED 置位且无错误和待处理中断。普通卸载后模块、设备节点均不存在，全部 DMA coherent 映射逐条回到基线。[板端采样](raw/deferred-evidence.tgz) · [独立判据输出](raw/verification.log)
- 旧模块证据被新版判据拒绝。新模块卸载后重新加载，以两块短实麦读到正常 EOF，获得 32,768 字节。再次确认 DMA 停止、正常卸载和映射回归，联合镜像仍处于 operating。[旧版拒绝输出](raw/baseline-rejection.log) · [短实麦复测](raw/short-reuse-board.log)
- ARMv7 目标内核 `W=1` 模块构建通过，宿主的 38 项板测判据单测通过。此次验证限 HP1 实麦采集，未复测 HYBRID 推理。HP0 加速 DMA 在途故障和原全板 CMA 探针超限分别保留原状态。[模块构建](raw/module-build-deferred.log) · [宿主回归](raw/host-unittest.log) · [CMA 诊断](../20261125-navigator-cma-diagnosis/summary.md)

## 复跑

用相同联合镜像与音频 overlay，在 ARM32 板端运行 `sh run_p6_003_mic_close.sh <module.ko> <new-directory> fixed`。下载该目录中的事件、计时和资源快照，在宿主执行 `python tests/dma/board/check_p6_003_mic_close.py <evidence-dir>`。旧模块使用 `baseline` 参数取得对照。输入标识和命令退出码见随附清单。[测试入口](../../../tests/dma/board/run_p6_003_mic_close.sh) · [版本与命令](manifest.json)
