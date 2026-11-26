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

首轮量化与回放数据见 [评估报告](../../../reports/P7-002/20261126-pointwise-conv-gemm/summary.md)。实际板上性能与新的精度发布门槛为 TBD。
