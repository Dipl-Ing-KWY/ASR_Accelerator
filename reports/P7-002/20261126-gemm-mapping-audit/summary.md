# GEMM 映射范围与扩展候选

2026-11-26 · 固定 Zipformer Small CTC INT8 · 本机审计 · `deployable=false`

以原始 ONNX 的整数计算边界为准，将 CPU profile 中的融合节点逐一关联回原图。核对源模型锁、实际输入输出形状、固定 S8 权重、标量 Zb=0、动态 U8 Za 和 INT32 累加边界。8×8 容量用现有 M3 工作表编译器逐 shape 试算，包含尾 tile、包及槽位对齐和 4 MiB staging。双线程 A9 profile 包含 9 次 Decode，累计 kernel 时间为 10,657,438 µs。[审计入口](../../../scripts/model_preparation/audit_gemm_mapping.py) · [逐节点清单](inventory.json) · [板上 CPU 基线](../../P1-004/20261122-navigator-b1/summary.md)

## 当前板上范围

| 原图节点 | 展平 M/K/N | 8×8 work | CPU 融合 kernel 均值 |
|---|---:|---:|---:|
| `/out/MatMul_quant` | 32 / 2432 / 192 | 96 | 11.388 ms |
| `/feed_forward3/out_proj/MatMul_quant` | 32 / 640 / 192 | 96 | 4.279 ms |

两节点各在该 profile 调用九次，累计 141 ms，占全部 kernel 时间 **1.32%**，占同整数边界 218 个矩阵乘节点基线时间的 **5.89%**。每次 Decode 的一组双投影合计 18,874,368 MAC、4,720,128 B TX。板上 HYBRID 的 60 笔 PL 作业来自这两个节点，前置动态量化、后置反量化、bias、激活和 CTC 仍由 CPU 图执行。16×16 现有证据覆盖 M8 模块，板上映射来自 8×8。CPU profile 的计时包含 ORT 融合，PL 对照应使用完整 Custom Op 路径。[固定白名单](../../../configs/model_preparation/fixed_projection_reference.json) · [HYBRID 证据](../../P6-002/20261125-navigator-mic-hybrid/summary.md) · [16×16 原型](../../P4-001/20261126-m8-array-16x16/summary.md)

## 可扩展的原图节点

182 个 `DynamicQuantizeMatMul` 和 36 个 `MatMulIntegerToFloat` 对应原图的 218 个 `MatMulInteger`，均识别到同类定点边界和单一观测 shape。它们合计为 profile 的 **22.45%**。现有 8×8 容量下共 173 个通过，其中 2 个已映射、171 个候选（另占 **14.50%**）。剩余 45 个均越过 96 work 上限（另占 **6.63%**）。表中各行互斥，耗时占比包括该行的已映射节点。

| 原图族 | 总节点 | 已映射 | 8×8 容量内新增 | 8×8 超 work 上限 | CPU kernel 占比 |
|---|---:|---:|---:|---:|---:|
| 输出投影 `/out` | 1 | 1 | 0 | 0 | 0.96% |
| FFN1/2/3 `out_proj` | 36 | 1 | 35 | 0 | 7.16% |
| FFN1/2/3 `in_proj` | 36 | 0 | 12 | 24 | 4.47% |
| 顶层 `/in_proj*` | 72 | 0 | 52 | 20 | 5.99% |
| 顶层 `/out_proj*` | 60 | 0 | 60 | 0 | 3.41% |
| 位置投影 `/linear_pos*` | 12 | 0 | 12 | 0 | 0.24% |
| CTC 输出 | 1 | 0 | 0 | 1 | 0.22% |

16×16 采用 17-bit BTT、K=64、相同 96 work 与 4 MiB staging 的试算覆盖 **218/218**，最大 80 work、1,894,912 B staging。例 `/feed_forward3/in_proj/MatMul_quant` 的 M/K/N 为 32/192/640，8×8 有 320 work，16×16 预计 80；CTC 的 16/256/1000 对应 250 → 63，需验最后一列 tile。16×16 的可用性依赖 M3/M6/M7、DMA 和整机集成验证。

60 个 FP32 `MatMul` 另占 **2.61%**，观测到带 batch/head 轴的动态操作数，需另立算术和布局合同。FP32 卷积与激活融合同样属于独立路径。现有 profile 即使把 218 个整数矩阵乘的全部融合耗时计为可消除，累计 kernel 时间的 Amdahl 上界也只有 **1.29×**。这是该 profile 的覆盖上界，板上墙钟与实际收益需另测。

## 离线接入顺序

1. **同形状新节点** `/feed_forward3/out_proj_1/MatMul_quant`。M/K/N 为 32/640/192，CPU 均值 4.202 ms，96 work、983,808 B TX，可复用现有分片布局。先用独立候选配置为该节点绑定自己的权重、零点和 Golden，验证多节点同形状时按节点身份选择 work 和权重。
2. **不同形状新节点** `/feed_forward3/out_proj_3/MatMul_quant`（16/960/256，CPU 3.867 ms，64 work）和 `/feed_forward2/out_proj_1/MatMul_quant`（32/512/192，CPU 3.445 ms，96 work）。扩展固定节点配置、M3 同源表、ORT 注册、HAL 路由及 M6/M5 身份。检查每个节点的反量化、bias、共享量化输出与流状态，沿用独立整数、logits/state 与 token 对照。
3. **批量扩展 FFN `out_proj`**。其余 35 个节点合计占 **6.80%**，在这份 profile 每次 Decode 合计 80.527 ms CPU 融合 kernel 时间。按节点各执行一次，8×8 有 1,824 work 和 20.27 MB TX；16×16 预计 600 work 和 13.67 MB TX。容量通过后仍需按同 PCM 的完整投影和墙钟收益决定启用范围。小 M 或窄 N 节点须考虑尾 tile 利用率和调度开销。
4. **扩 FFN `in_proj` 和其他投影**。优先选容量内且 profile 热的节点。超 96 work 的节点优先复用 16×16 候选，或在架构评审后单独验证拆 job 重组。原图之外的 FP32 量化与融合，各自建立误差与 CER 判据。

本轮完成本机盘点，清单两次生成的 SHA-256 一致。新增节点的改图、独立数值对照与 RTL 回放可离线完成，实际 DMA 与 ASR 配对性能待开发板可用后验证。[性能验收约定](../../../docs/verification/PERFORMANCE_BENCHMARK.md#bench-004)

## 复跑

在仓库根运行，`--output` 使用尚未存在的文件。原模型须与配置锁 SHA-256 一致。

```powershell
$profile = 'reports/P1-004/20261122-navigator-b1'
$model = 'model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/model.int8.onnx'
& build/host/m3_pc_venv/Scripts/python.exe scripts/model_preparation/audit_gemm_mapping.py --model $model --trace "$profile/profile/ort-intra2_2018-03-09_13-29-59.json" --summary "$profile/profile-intra2-summary.json" --output build/host/gemm-mapping-audit/inventory.json
```
