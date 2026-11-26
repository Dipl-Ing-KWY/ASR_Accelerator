# Issue #11 Conv1 批量提交与耗时拆分

## 5.578 秒差距

同一 19.114667 s PCM 的既有配对中，量化 PL 比量化 CPU 多用 5.577848 s，其中 Decode 增加 5.570107 s，Decode 外净增加 0.007741 s。原 PL Conv1 Custom Op 在 30 次 Decode 中累计 6.140719 s，因此其余 Decode 路径的净差为 −0.570612 s。现有日志没有量化 CPU Conv1 MatMul 的独立节点计时，这个净差也包含其余 ORT 节点及调度变化。[已有配对与日志](../20261126-conv1-guard-opt/summary.md)

| 既有 PL Conv1 路径 | 累计时间 |
| --- | ---: |
| ORT Conv1 Custom Op 合计 | 6.141 s |
| PreparedJob 构包 | 0.679 s |
| Custom Op 输出重排、转换和发布 | 0.420 s |
| HAL 合计 | 5.038 s |
| HAL ioctl 调用区间 | 4.406 s |
| M5 内核 ioctl 区间 | 4.287 s |
| M5 三方完成等待与状态读回 | 1.959 s |
| M5 缓冲区校验 | 0.935 s |
| M5 回调同步、IRQ 同步和 ACK | 0.142 s |

表中各层时间嵌套。M6 的 START 到输出握手累计 0.476 s，与等待窗口重叠。

## 批量边界

当前镜像的 AXI Simple DMA、单 tile 缓冲区和 M6 单活跃 work 仍要求每 work 依序执行 S2MM armed、M6 START、MM2S。每 work 保留三方身份、实际长度、TX 快照、守卫、回调及 IRQ 同步和 ACK 读回。批量命令合并用户态到 M5 的 38 个分段提交，在同一个 ioctl 中序列运行这 38 段。只有全部成功才将完整 tile 序列交回 HAL。其目的在于测量用户态到内核往返和分段搬运可节省的开销。

批量入口使用 `ASR_PROJECTION_EXEC_CONV1_BATCH`，Linux HAL 通过 `ASR_CONV1_BATCH=1` 启用。标准分段命令默认生效。驱动对批量输入检查总长度，在首段前、相邻段之间和输出发布前观察同一个取消标志。板测失败注入覆盖无效总长度、预取消、运行中取消和第 19 段第 0 个 work 的 RX 后守卫故障。

## 正确性与恢复

独立 ARM32 程序给 38 段构造不同的输入和参考结果。错误长度返回 `EMSGSIZE`，预取消和运行中取消返回 `ECANCELED`，守卫故障返回 `EIO`。失败请求没有发布完成结果，用户态输出仍是预填充值。运行中取消完成 72 个 work 后停在段边界。守卫故障发生在已完成 19 段后的首个 work。两次失败后均使用原文件描述符成功重试，全部 933,888 字节输出与参考一致。TX、RX 和 M6 完成中断在两个子试验中分别各增加 1,369 和 984 次，与注入位置及重试计数一致。

- [第 19 段守卫故障及重试](raw/p7002_conv1_batch_guard_r1/guard-recovery.log)
- [运行中取消及重试](raw/p7002_conv1_batch_cancel_r1/guard-recovery.log)
- [验证快照的构建和镜像校验](bundle-final.sha256)

## 构建与执行口径

- ARM32 内核 `6.12.40-xilinx-g31626ef92ff1`，使用目标 PetaLinux 构建目录以 `ARCH=arm W=1 modules` 编译外置模块。[Kbuild 命令及结果](raw/kbuild.log)
- 最终 ARM32 运行时使用项目交叉构建脚本的 Conv1 配置。板端以 `sha256sum -c SHA256SUMS` 校验模块、运行时、镜像、两份 Conv1 ONNX 及独立验证程序。[ARM32 构建命令及结果](raw/runtime-final-build.log) [板端 SHA 校验](raw/stage-final.log)
- 板端运行 `sh run.sh /tmp/p7002_conv1_batch_evidence_r2 --batch-compare`。对同一份 19.114667 s 实麦 PCM 按原时间轴回放，ORT 双线程，四组均固定 OUT/FFN3 走 PL。PCM 与 ORT 库校验写入板端证据。[运行日志](raw/board-run-final.log)
- 主机执行 `python -m unittest discover -s tests/dma/board -p 'test_*.py'`，43 项通过。独立日志校验和耗时汇总分别使用 `tests/dma/board/check_p7_002_conv1_streaming.py` 与 [汇总脚本](raw/check-measurements.py)。本轮覆盖目标板的流式 PCM 回放与 M5 恢复。

## 最终版上板结果

| Conv1 路径 | 首条非空结果 | 音频结束至 final | 从回放开始至 final | Decode 累计 |
| --- | ---: | ---: | ---: | ---: |
| FP32 CPU | 2.868 s | 10.401 s | 29.515 s | 28.020 s |
| 量化 CPU | 2.871 s | 10.393 s | 29.508 s | 28.084 s |
| 量化 PL 分段 | 3.298 s | 16.186 s | 35.300 s | 33.651 s |
| 量化 PL 批量 | 3.278 s | 16.226 s | 35.341 s | 33.783 s |

两种 PL 路径与量化 CPU 的 30 条 partial 和唯一 final 的文本及样本边界逐条一致。FP32 对照有 4 条 partial 各差 1 字，final 差 1 字。两种 PL 各完成 27,360 个 Conv1 work 和 1,440 个 OUT/FFN3 work，TX、RX、M6 中断各增加 28,800 次。每个批量 ioctl 的 HAL 和内核作业 ID、工作数量和长度一一对应。[独立验收](raw/verification.json)

| Conv1 累计分项 | PL 分段 | PL 批量 |
| --- | ---: | ---: |
| Conv1 ioctl 次数 | 1,140 | 30 |
| ORT Custom Op 总时间 | 5.868 s | 6.162 s |
| ORT PreparedJob 构包 | 0.687 s | 0.683 s |
| ORT 输出重排与发布 | 0.430 s | 0.416 s |
| HAL 合计 | 4.748 s | 5.059 s |
| HAL 构包与分配 | 0.368 s | 0.577 s |
| HAL 调用 ioctl 的墙钟区间 | 4.093 s | 4.226 s |
| M5 内核 ioctl 区间 | 3.963 s | 4.218 s |
| M5 DMA 描述符准备 | 0.492 s | 0.458 s |
| M5 START 和 TX 提交 | 0.209 s | 0.198 s |
| M5 等待循环 | 1.416 s | 1.565 s |
| M5 DMA/M6 状态与计数寄存器读回窗口 | 0.076 s | 0.073 s |
| M5 回调与 IRQ 同步 | 0.106 s | 0.097 s |
| M5 M6 ACK 写入与读回 | 0.050 s | 0.047 s |
| M5 长度检查后的缓冲区校验 | 0.948 s | 0.905 s |
| M5 用户输入快照 | 0.146 s | 0.259 s |
| M5 拼接及缓冲拷贝 | 0.342 s | 0.419 s |
| M5 用户输出拷贝 | 0.031 s | 0.060 s |
| M6 START 至输出握手 | 0.477 s | 0.473 s |

计时按层嵌套。M6 的硬件窗口与等待区间重叠。状态读回条目覆盖 DMA 状态与实际 RX 长度、M6 状态与字节计数的固定 MMIO 读回窗口。其余完成判定和读回仍计入驱动聚合的等待阶段。HAL ioctl 墙钟区间减 M5 区间包含 syscall 边缘、内核日志和调度，分段约 0.130 s，批量约 0.008 s。[原始累计值](raw/measurements.json)

批量减少了 97.4% 的 ioctl。固定硬件按 work 同步退休，描述符、完成等待、回调及 ACK 都随 work 数量保留。最终版额外构包 0.209 s，输入快照增加 0.113 s。就本样本，等待循环和拷贝开销抵消了提交边缘的节省。批量首条快约 19 ms，尾部增加约 40 ms。用相同内核的预跑版尾部也增加约 94 ms。两次对照均未观察到端到端改善。最终批量相对量化 CPU 多用 5.833 s，Issue #11 保持打开，批量路径保持显式选择。

板端测试后已恢复 8×8 joint 空闲镜像并确认无设备节点残留。设备树 overlay 的已有内核警告继续由 Issue #10 跟踪。本轮以配速 PCM 回放核对时延，未重跑现场麦克风采集、完整 FPGA 回归或多语料验收。[恢复日志](raw/restore.log) [正式证据归档](raw/board-evidence-final.tgz) [文件快照](snapshot.sha256)
