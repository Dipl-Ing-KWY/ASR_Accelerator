# 点卷积 GEMM 离线评估

冻结模型含 54 个 FP32 Conv，其中 5 个为 dense 卷积，49 个为 depthwise。`/pointwise_conv1/Conv` 和 `/pointwise_conv2/Conv` 在已有双线程 A9 profile 中分别平均耗时约 47.69 ms 和 45.48 ms。首个节点使用 608×128×384 GEMM，共 29.88 M MAC/chunk。[A9 节点 profile](../../P1-004/20261122-navigator-b1/profile-intra2-summary.json)

## 量化与推理验证

- 对模型样例 `0.wav` 的 9 个 streaming chunk，ORT 和 Python 参考的激活 U8 字节、scale 和零点一致。每块全部 INT32 累加与直接 INT64 参考精确匹配。未插桩与插桩候选每块全部图输出逐字节相同，状态按自身结果递推并通过形状、dtype、有限值及 processed_lens 检查。
- 与原 FP32 卷积对比，9 块输出相对 RMSE 为 **1.54%–2.02%**，最大绝对差约 0.300。全图 log_probs 最大绝对差约 0.285。144 帧 argmax 及折叠后的 CTC 序列均一致。该结果覆盖单份 WAV。
- 每输出通道预合并 scale，FP32 执行一次乘法与一次 bias 加法。与逐元素两次乘法相比，最大绝对差为 `1.91e-6`。直接写连续 NCHW 与候选 ORT 输出逐值一致。本机 NumPy 微测中，直接写出约 0.75 ms，先写按位置排列的结果再转置复制约 1.15 ms。激活量化并写连续 A 矩阵约 0.76 ms。三者均为各 chunk 中位时间的中位数，ARM32 性能待测。
- 额外输出 U8 动态量化回环引入 1.23%–1.56% 的相对 RMSE。首块静态标定在后续数据上累计有 110 个输出饱和。候选保留 FP32 输出供原激活消费。
- Icarus 复用现有 M8 testbench 对真实数据各回放一个首 tile。8×8 精确匹配 64 个 INT32，16×16 精确匹配 256 个 INT32。Python 矩阵参考在首块对两种 tile 均覆盖所有 233,472 个输出。独立准备的主机判据及追加的连续布局用例共 10 项通过。[命令、哈希与逐块指标](results.json) · [主机单测](unittest.log)

## DMA 和阵列估算

| 阵列 | work / 固定容量分段 | 当前 TX | 当前 RX | 理想串行 DMA 下界 | 理想持续 MAC 下界 |
|---|---:|---:|---:|---:|---:|
| 8×8 | 3,648 / 38 | 7,500,288 B | 933,888 B | 10.54 ms | 4.67 ms |
| 16×16 | 912 / 10 | 3,742,848 B | 933,888 B | 5.85 ms | 1.17 ms |

DMA 假设 64-bit、100 MHz、持续 800 MB/s。计算假设满阵列持续发射。两个下界单独列出，实际还包含 DMA 逐 work 调度、DDR 等待、阵列填排、K 分片和 PS 预后处理。历史 A9 profile 可用于确定优先级，实际加速比待板测。

49,152 B 的权重在一次调用跨段保持常驻时，16×16 的模型 TX 降至 1,924,224 B。进一步让 A 跨 N tile 复用，理论 TX 可降至 134,272 B（含每 work PARAM），S2MM 仍为 933,888 B。这两个估算需要新的 M7 数据驻留及调度合同支撑。首个实现保留现有单 work DMA 布局。

下一批按 `pointwise_conv2`、`conv.7` 的顺序扩展。板上验证沿用先 8×8、后 16×16 的顺序，扩大精度验证到冻结语料，并区分纯 CPU、量化 CPU 和 PL 后端三种实测。当前完成范围为主机流式回放与代表性 M8 RTL，板测状态为 NOT_RUN。[候选规格](../../../docs/spec/implementation/M3_POINTWISE_CONV_GEMM_CANDIDATE.md)
