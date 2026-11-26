# 领航者 8×8 与 16×16 投影板测

同一次领航者 XC7Z020、ARMv7 Linux `6.12.40-xilinx-g31626ef92ff1` 启动中，先执行 8×8 基准，再切换至配套的 16×16 固件、DTBO、模块和向量。两套候选的代表性测试及主机独立复核均通过。每套测试结束后按最终停机证据正常卸载模块和 overlay。

| 配置 | 覆盖 | 结果 |
|---|---|---|
| 8×8 | OUT work 0、FFN3 work 0、无 TX 超时中止及 FFN3 重试 | 两个 256 B 结果逐字节匹配，MM2S、S2MM、M6 完成，停机与回收 PASS |
| 16×16 | 同一组受控场景，17 位 BTT，板端读回 fixture `f6001000`，BUILD/CONFIG `f6000010/f6000310` | 两个 1,024 B 结果逐字节匹配，MM2S、S2MM、M6 完成，停机与回收 PASS |

[8×8 串口](raw/board-8-corrected.log) · [16×16 串口](raw/board-16.log) · [8×8 独立复核](raw/host-8.log) · [16×16 独立复核](raw/host-16.log)

8×8 原发布包内模块打印 DT 匹配分数，严格检查器按约定拒收。相同硬件和向量用此前板测确认的布尔日志模块复跑通过。本地 R2 重新打包后，板端再次逐项校验 payload 并按其自带运行器验收通过。旧包和首轮证据保留，GitHub 包同步仍由 Issue 跟踪。[旧包故障](raw/board-8.log) · [R2 实测](raw/board-8-r2.log) · [Issue #8](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/8)

## 16×16 两个完整投影

新增全量诊断使用同一块已核验的 16×16 FPGA 镜像和 17 位 BTT，使用同一模型的冻结输入、生成工作表与独立 INT64 Golden。OUT 和 FFN3 各跑完 24 个 work。全部回传长度为 1,024 B，每笔通过 MM2S、S2MM、M6、Golden 和哨兵检查。两个聚合各 24,576 B，总计 12,288 个 INT32 输出逐字节匹配，随后证明停止、复位和回收。两轮实板执行均通过，最终版本也确认缺少执行开关或与板端 BTT 不符时在 `insmod` 前拒绝启动。[实板终态](raw/full16-guarded-board-v2.log) · [独立复核](raw/full16-guarded-host.log) · [归档](raw/full16-guarded.tgz)

目标内核 ARM32 `W=1` 构建通过，旧 8×8 冻结表兼容构建和 40 项主机板测判据单测通过。本次完整投影使用专用诊断模块。16×16 与 sherpa-onnx 在线链路及 CPU_ONLY/8×8/16×16 配对性能仍需相应 Linux 运行时。[16×16 编译](raw/full16-kbuild.log) · [旧 8×8 兼容编译](raw/legacy-full-kbuild.log) · [主机回归](raw/host-unittest.log)

## 恢复 8×8 实麦联合镜像

恢复了已有联合镜像、Audio SG overlay 与 HP0 projection overlay。使用已修复的 MIC 提前关闭模块和 HP0 通道复用版，在真实板载麦克风上执行双线程短 HYBRID。两个采集 period 处理为 2,731 个 16 kHz 样本，产生一次 final。两次 HAL 投影都和 M5 对应，HP1 增加 2 次中断，HP0 MM2S、S2MM 和 M6 各增加 192 次。两个模块正常卸载，DMA coherent 映射恢复原值。板卡保留联合镜像及 overlay，设备空闲。[短实麦验收](raw/joint-short-host.json) · [板端日志](raw/joint-short-board.log) · [结束板态](raw/final-board.log)

16×16 在线接入及加速对比已登记 [Issue #9](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/9)。即时停采、连续实麦、HP0 在途故障、全板 CMA 门槛维持各自原验收状态。[版本与证据清单](manifest.json)

## 在线任务平台核对

实际目标为双核 ARMv7/NEON，运行 SysV init，存在 hard-float loader 和 SQLite 运行库。当前只枚举 `lo` 和 `sit0`，MDIO 未见 PHY，已知系统库目录无 libwebsockets。可见 SD 的 VFAT 启动卷，业务持久卷及 HTTP/WS 远程联调保持待验。[平台快照](raw/board-platform.log) · [Issue #7](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/7)
