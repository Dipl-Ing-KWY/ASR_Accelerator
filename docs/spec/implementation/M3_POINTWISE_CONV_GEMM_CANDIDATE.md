# 点卷积 GEMM 与量化候选规格

## 首个替换节点

候选针对冻结 Zipformer Small CTC INT8 模型中的 FP32 `/pointwise_conv1/Conv`。属性为 group=1、kernel=1×1、stride=1、dilation=1、无 padding。固定单流 chunk 边界为输入 NCHW `[1,128,32,19]`、输出 `[1,384,32,19]`，bias 为 384 个 FP32 值。行为由 [候选运行器](../../../scripts/verification/run_pointwise_conv_candidate.py) 校验。候选标记为 `deployable=false`。

| 步骤 | 布局与算术 |
|---|---|
| A | 对原始激活的全张量计算一个 FP32 scale 和一个 UINT8 零点 `za`。量化后直接写成连续 `[608,128]`，行索引 `m=h*19+w`，列索引为输入通道。 |
| B | 固定权重从 `[384,128,1,1]` 重排为 K-major `[128,384]`。每个输出通道用独立正 FP32 scale，INT8 对称范围 `[-127,127]`，零点 0。全零权重通道取 scale=1。 |
| GEMM | 单个结果 `C[m,n]=sum((A[m,k]-za)*B[k,n])`。两段 K=64，最后一段结束时提交 INT32 结果。8×8 和 16×16 均采用 [既有 M8 接口](M8_SYSTOLIC_PROTOTYPE.md)。K 或 M 方向的 A 填充用 `za`，B 填充用 0，M/N 无效 lane 不提交。 |
| 反量化 | 每次调用计算 `gain[n]=fp32(scale_A*scale_B[n])`。结果以 FP32 `fp32(fp32(C)*gain[n])+bias[n]` 写入 NCHW，FP32 乘法和加法各自舍入。后接原图浮点激活。 |

动态量化包含实值 0，scale 为 `(max-min)/255`，全零激活取 scale=1、`za=0`。除法后的量化舍入为最近偶数，最后饱和到 `[0,255]`。激活为非有限值或 scale 无法表示时，候选参考拒绝输入。输出 U8 回环仅用来测量进一步重定点的误差及削顶，候选图的输出仍采用 FP32。[ONNX DynamicQuantizeLinear](https://onnx.ai/onnx/operators/onnx__DynamicQuantizeLinear.html)

## 第二个替换节点与残差

使用运行器的 `--node pointwise_conv2` 生成独立候选。冻结原图中的 `/pointwise_conv2/Conv` 接收 `/activation/Sub_3_output_0`，NCHW 输入为 `[1,384,32,19]`，输出为 `[1,128,32,19]`。GEMM 为 `M=608,K=384,N=128`。沿用激活和权重的量化规则，每个 work 累加六个 K=64 分片，最后一个分片才提交 INT32。Bias 有 128 个 FP32 值。

`/Add_1` 继续使用原图输入顺序 `[/Slice_output_0, /pointwise_conv2/Conv_output_0]`。两个操作数和输出均为有限的 FP32 `[1,128,32,19]`。先按 FP32 计算卷积反量化与 bias 加法并恢复 NCHW，再执行独立的 FP32 残差加法。验收逐位比较独立 FP32 参考与图内卷积、残差输出，核对 skip 分支与原图一致，并单独记录相对原 FP32 模型的量化误差。离线改图仅替换所选 Conv 与新增三个常量，`pointwise_conv1` 和残差节点保持原图行为。

## 传输与调度

一个 chunk 的 GEMM 为 M=608、N=384、K=128，共 29,884,416 MAC。复用原有 8 字节 PARAM、K 分片打包和 INT32 输出。现有工作表上限为 96 work，离线实验将每段固定为完整的 M tile 行，8×8 需要 38 段，16×16 需要 10 段。每段独立通过现有工作表生成器检查容量。

生产接入需要在 [公共接口](../00_INTERFACE_CONTRACT.md) 中明确一次逻辑调用跨段的状态。前置准备应固定所有段的权重、输入零点和标签。所有段成功后一次性发布完整 NCHW 输出。任一段失败时停止提交后续段，按现有 DMA 中止及排空合同回收，未完成输出不可发布。跨段 B 常驻需要独立定义加载、标识、复位失效及重载策略。A 跨 N tile 复用与 B 常驻是后续带宽优化，当前候选使用既有单 work 输入包。

## 扩展顺序

1. 完成两种阵列的 M8 INT32 对照与真实 WAV 软件精度验证。生产前用冻结多样本语料检查 CER、逐帧 argmax 和流式缓存推进，并在 ARM32 实测量化、打包、DMA、阵列及反量化的分段时间。
2. 用相同布局接入 `/pointwise_conv2/Conv`。该节点的输出进入 FP32 残差加法，按现有 bias 和 FP32 顺序建立独立参考。
3. 扩展到 `/conv/conv.7/Conv` 的 dense 3×3、stride=(1,2)。逐输出位置和 K slice 生成 tile，K 按输入通道、kernel row、kernel col 排列。输入坐标按 stride、dilation 和 padding 计算，越界位置写 `za`。参考路径用原图 FP32 Conv 和独立窗口循环。按当前固定输入 `[1,32,37,39]` 推导 M=665、K=288、N=128，验收覆盖 M 尾行和末段 K=32。
4. 对 depthwise 单独评估流式 FIR 或按通道并行数据路径。现有 dense 阵列做对角映射时，满 tile 的有效列占比约为阵列边长的倒数，且存在 K 尾段和状态缓存开销。

首轮量化与回放数据见 [评估报告](../../../reports/P7-002/20261126-pointwise-conv-gemm/summary.md)。Conv1 原生 16×16 的实测数据见 [流式板测](../../../reports/P7-002/20261126-conv1-board/summary.md)。Conv2、联合替换性能及发布精度门槛为 TBD。

## 16×16 Conv1 原生板测合同

候选固定 `fixture=0xf7001000`、M6 `build=0xf7000011`、`config=0xf7000311`，保留 OUT 和 FFN3 的既有 16×16 表。新增 `projection_id=174, shape_id=1`。每次 ioctl 提交一段 16 个连续 M 行，每段工作号为 `0..23`，N 原点依次为 `0..368`。每个 work 使用 4,104 B TX、1,024 B RX，两段 K=64；每次 ioctl 为 98,496 B TX、24,576 B RX。ioctl 请求布局、命令号、守卫检查和 M5 DMA 独占规则沿用当前接口。

ORT 对同一次动态量化得到的连续 `[1,608,128]` 激活只发起一次逻辑调用。HAL 按 38 个分段提交全部 912 个 work，段内按 N 递增。TX 暂存区有槽对齐填充，上线时逐槽取实际的 4,104 B。HAL 持有同一个设备执行锁，逐段核对作业和完成工作数，任一段错误或发现取消便停止后续提交并丢弃聚合输出。所有段成功后，HAL 按全局 M/N 坐标拼装单个 933,888 B INT32 输出，ORT 经过现有 RunContext 提交检查后才发布。失败的逻辑调用如需重新发起，从第 0 段开始并使用新调用身份。

板测用固定双投影改图作为 FP32 Conv 基线。量化 CPU 与量化 PL 的图只在 Conv1 `MatMulInteger` 的实现上有差异，A 的量化、权重、两次 Reshape、反量化和 bias 完全相同。三组都要求实测两线程、同一 PCM 和同一 FPGA 配置。先在板上对照一整段的 6,144 个 INT32，然后核对每次流式调用、38 段日志、M6 和 DMA 的物理 IRQ。量化 CPU 和量化 PL 的文本及结果边界应完全相同，FP32 与量化的差异另行记录。板测入口见 [Conv1 回放脚本](../../../tests/dma/board/run_p7_002_conv1_streaming.sh)。

在线执行器按单 work 最大 TX 长度分别分配各投影的 coherent TX，按单 tile 输出分配共享 RX。两侧均保留 8 B 前置和 64 B 尾部守卫。S2MM 容量仍为实际输出加 32 B，M6 字节计数、DMA 实际长度和完成检查沿用既有门控。正常完成仍校验整个 TX 快照以及两个分配范围的全部守卫。失败保持停机证明、回调同步、复位和无法证明时的隔离规则。[守卫恢复与优化复测](../../../reports/P7-002/20261126-conv1-guard-opt/summary.md)

### 固定批量提交候选

ARM32 的 Conv1 测试路径可通过 `ASR_CONV1_BATCH=1` 显式选择 `ASR_PROJECTION_EXEC_CONV1_BATCH` ioctl。默认路径仍按 24 个 work 提交。批量命令只接受支持 Conv1 的 `projection_id=174` 配置，固定 38 个分段和 912 个 work，TX 长度为 3,742,848 B，RX 长度为 933,888 B。新命令携带一个由进程持有的 0/1 取消字节地址。同步 ioctl 期间 RunContext 保持有效，驱动在启动前、分段边界及回传前采样取消。内核使用有界私有输入快照和暂存输出，给所有 work 分配不重复的 tag，按段保留 `work_id=0..23`。

每个 work 仍以既有顺序完成三方 DMA/M6 及全部状态、长度、守卫检查。每段退休后继续核对硬件空闲状态。失败、取消或超时停止后续提交，按既有规则停机证明和复位。确认全部 work 和最终状态通过后才回传 tile 序列。HAL 对回传继续验证作业身份、完成数量和长度，并在返回前检查 RunContext。这里只合并用户态与 M5 的提交次数，工作引擎的完成、同步和 ACK 仍按 work 退休。[批量对照与测量](../../../reports/P7-002/20261126-conv1-batch/summary.md)
