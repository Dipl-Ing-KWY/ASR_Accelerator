# Pointwise Conv2 GEMM 离线验收

使用冻结原始 Zipformer Small CTC INT8 模型和随附 `0.wav`。候选仅替换 `/pointwise_conv2/Conv`，保留 `pointwise_conv1` 和 `/Add_1`。回滚候选的 Conv 子图及三个新 initializer 后，模型序列化字节与源模型完全一致。候选标记 `deployable=false`。[节点与残差规格](../../../docs/spec/implementation/M3_POINTWISE_CONV_GEMM_CANDIDATE.md)

| 检查 | 结果 |
|---|---|
| 激活量化 | 9 个 chunk 的 UINT8、FP32 scale 和零点与 NumPy 参考完全一致。每个 chunk 的 Conv 输入与原图逐字节相同。 |
| GEMM | `M=608,K=384,N=128`，每 work 六个 K=64 分片。9 个 chunk 的 700,416 个 INT32 输出与直接 INT64 参考完全一致。首块按 8×8 和 16×16 tile 模拟的完整结果也与该参考一致。 |
| 反量化 | 每通道 FP32 合并 scale，INT32→FP32 后乘 scale、加 FP32 bias 再写 NCHW。全部 700,416 个 FP32 值与候选 Conv 输出逐位相同。对原 FP32 Conv 的相对 RMSE 为 2.11%–3.54%。 |
| FP32 残差 | skip 分支与原图逐字节一致。同形状的 skip 与已反量化、已加 bias 的 Conv 输出做独立 FP32 加法，全部 700,416 个元素与 `/Add_1` 逐位一致。相对原 FP32 残差输出的相对 RMSE 为 1.70%–2.88%，最大绝对差约 0.283。 |
| 流式推理 | 两图分别递推自己的缓存。候选图的 75 个公开输出在插桩和未插桩会话间逐字节一致，校验状态的形状、dtype、有限值和 processed_lens。与原图比较，144 帧 CTC argmax 和折叠文本一致，log_probs 最大绝对差约 0.279。 |
| M8 RTL | 从真实打包数据回放各一个 8×8、16×16 work，均跨六个 K 分片，逐项匹配 64、256 个 INT32。测试使用既有 M8 testbench 的背压覆盖。 |
| Conv1 回归 | 同一 runner 的 Conv1 路径同样完成 9 个 chunk、144 帧对照和两种阵列的 RTL 回放。Conv1 候选 ONNX 哈希与首轮一致。 |

| 阵列 | work / 96-work 分段 | 单包 TX / RX | 每 chunk TX / RX |
|---|---:|---:|---:|
| 8×8 | 1,216 / 13 | 6,152 / 256 B | 7,480,832 / 311,296 B |
| 16×16 | 304 / 4 | 12,296 / 1,024 B | 3,737,984 / 311,296 B |

独立验收抽取候选 Conv2 和原始 Add，以独立权重量化、INT64 累加和分步 FP32 参考执行比较，并构造精确抵消的残差边界。两项测试通过。[独立验收日志](../20261126-pointwise-conv2-independent/unittest.log)

代码、命令和材料 SHA-256 见 [逐块结果](results.json)。另附 [8×8 RTL 日志](m8_8.log)、[16×16 RTL 日志](m8_16.log) 和 [Conv1 回归](conv1-regression.json)。本次覆盖单份 WAV 的单节点离线替换和 M8 回放。板测、Linux PL 后端及双节点组合替换待后续验证。
