# P7-002 Conv1 原生 16×16 流式板测

Conv1 已接入原生 16×16 GEMM 并通过板上数值、流式和物理中断检查。此次测量中，加入 Conv1 PL 后，端到端处理时间由 FP32 Conv1 基线的 **30.482 s** 增至 **59.849 s**。[独立验收](raw/verification.json)

| Conv1 模式（OUT/FFN3 均在 PL） | 首条非空 | 输入结束至 final | Decode 合计 | 从回放起点至 final |
| --- | ---: | ---: | ---: | ---: |
| 原 FP32 Conv | 2.927 s | 11.367 s | 28.867 s | 30.482 s |
| 量化，CPU MatMulInteger | 2.895 s | 10.847 s | 28.359 s | 29.962 s |
| 量化，16×16 PL MatMulInteger | 4.932 s | 40.734 s | 58.306 s | 59.849 s |

三组覆盖 305,835 个 16 kHz 样本和 30 次 Decode。量化 CPU 与量化 PL 的 30 条中间结果、唯一 final、chunk 顺序及样本边界全部一致。两种量化模式相对 FP32 的 final 均有 1 个字符差异，4 条中间结果对应文本变化，发布精度仍待多样本语料评估。

Conv1 的 30 次逻辑调用共产生 1,140 个分段 ioctl 和 27,360 个真实 work。连同既有两投影，MM2S、S2MM 和 M6 三路物理 IRQ 各增加 28,800 次。两组对照各增加 1,440 次。单段数值检查的三路物理 IRQ 各增加 24 次，错误长度未额外触发作业。[工作和中断证据](raw/board/native_pl/kernel.log) · [单段数值](raw/board/numeric/numeric.log)

Conv1 累计 M5 ioctl 时间为 **27.777 s**，其中完整 DMA 缓冲区校验 **22.821 s**，约占 82%。等待 DMA/M6 完成及状态读回为 1.611 s。M6 START 到输出握手的周期窗口按 100 MHz 折算为 0.476 s，覆盖了参与等待的部分时间。当前分段路径的主要耗时来自逐 work 的缓冲区检查，该性能问题已登记。[分段计时](raw/conv1-segment-timing.json) · [Issue #11](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/11)

## 配对方法

三组使用领航者 XC7Z020 上同一个 M6/M7/M8 镜像、同一 ARM32 程序、双线程 ORT 和同一份实麦 PCM。每组固定 OUT/FFN3 在 PL。`fp32` 保留原 Conv1，`quant_cpu` 将 Conv1 改为量化图并使用 ORT CPU 整数矩阵乘法，`native_pl` 将同一整数乘法交给 PL。两份量化图只在该节点类型和 domain 有差异。三个模型沿用相同的词表和原始图权重来源。

首条延迟从识别器初始化完毕后开始定时回放的时钟基准计算。尾部积压从 224 个输入 period 的名义结束计算至唯一 final。Conv1 支路采用原生 K=128，每次 Decode 只发生一次逻辑卷积调用，内部按 38 段完成 912 个 work，复用已验收的 16×16 GEMM。[冻结合同](../../../docs/spec/implementation/M3_POINTWISE_CONV_GEMM_CANDIDATE.md)

100 MHz 联合投影镜像的布线后 setup 裕量为 0.274 ns，hold 为 0.040 ns，时序约束全部满足。启动流式对照前，板端先执行 Conv1 的一个原生分段。首个 tile 使用真实语音的离线参考，剩余 23 个 tile 以固定种子生成并由独立 INT64 矩阵乘法求参考值。全部 6,144 个 INT32 逐字节匹配，错误长度在正常作业前被同步拒绝。[布线后时序](raw/implemented_timing.rpt) · [串口运行](raw/board-run.log)

## 已完成的离线检查

- 原始两个点卷积候选的 12 项 Python 参考检查通过。新候选将卷积的量化 NHWC 入口重排到 `[1,608,128]`，在零输入和随机输入两种情况下与预开发 Conv1 量化图的 FP32 输出逐位一致。[Reshape 对照](raw/conv1-reshape-check.log)
- ARM32 执行器与应用通过交叉编译。Linux 上用独立 ioctl 桩覆盖全 38 段结果重排、第二段和最后一段错误，以及最后一段返回后取消。出错或取消的逻辑调用均没有聚合输出。[HAL 验证](../20261126-conv1-hal-negative-r2/summary.md)

## 复现入口

- 代码基准为 `3193c98450300d4c79fd40508d4539dd7106a7bf`。用 [控制和工作表生成器](../../../scripts/model_preparation/prepare_navigator_conv1_control.py) 绑定 P4-006 冻结的 16×16 控制与向量头。用 [板级配置](../../../scripts/model_preparation/generate_navigator_m6_joint_config.py) 的 `--projection-pointwise-conv1` 生成设备树和 Vivado 配置。[最终工作表检查](raw/conv1-full-schedule-check.log)
- 用 [配对模型生成器](../../../scripts/model_preparation/prepare_navigator_conv1_models.py) 绑定既有双投影图和 P7-002 Conv1 离线候选。板端从已经校验的双投影 ONNX 重建两份图并校验 SHA-256。打包绑定图、程序、数值参考和 FPGA 固件。[板测包哈希](bundle.sha256)
- 用 [Vivado 入口](../../../scripts/build/build_navigator_m6_joint_probe.tcl) 生成镜像，用 [ARM32 执行器入口](../../../scripts/build/build_p6_002_projection_exec.sh) 和 [运行时构建](../../../scripts/build/build_p6_002_navigator_runtime.ps1) 绑定配置和模型。实际构建记录见 [Vivado](raw/vivado.log)、[内核](raw/kbuild.log) 和 [应用](raw/arm-build.log)。
- 在板端 `/tmp/p7002_conv1_r1` 调用 [运行脚本](../../../tests/dma/board/run_p7_002_conv1_streaming.sh) `sh run.sh /tmp/p7002_conv1_evidence_r1`。用 [独立检查器](../../../tests/dma/board/check_p7_002_conv1_streaming.py) 核对存档，`--pcm` 指向 [此前归档的同一份实麦 PCM](../../P4-006/20261126-mic16-hybrid/raw/live-r2/target/live/capture.pcm32le)。
- 板端各模式正常退出，普通卸载后恢复原 8×8 联合镜像及两个 overlay。旧 8×8 和双投影 16×16 内核模块重新交叉编译通过。[结束板态](raw/board-restore.log) · [兼容构建](raw/legacy-kbuild.log) · [源代码与产物哈希](snapshot.sha256)
