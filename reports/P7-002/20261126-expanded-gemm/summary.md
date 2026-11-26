# 161 节点 8×8 GEMM 扩展

2026-11-26 · 本机候选 · `deployable=false` · 板测 `NOT_RUN`

扩展包含原 37 个节点、新增 12 个 FFN 输入投影（FFN1、FFN2 各 6 个）、52 个顶层 `/in_proj*` 和 60 个顶层 `/out_proj*`。沿用原节点 ID 1–37，新增按完整节点名排序映射到 38–161。每次 Decode 的这批投影合计覆盖双核 A9 profile 中 **15.58%** 的累计 kernel 时间，较上一批增加 **7.46 个百分点**。这一指标描述该 profile 的覆盖范围。[容量审计](../20261126-gemm-mapping-audit/inventory.json) · [候选规格](../../../docs/spec/implementation/M3_FFN_BATCH_CANDIDATE.md)

| 项目 | 原 37 节点 | 新增节点 | 扩展合计 |
|---|---:|---:|---:|
| 投影 | 37 | 124 | 161 |
| 8×8 work | 2,016 | 6,240 | 8,256 |
| INT32 元素 | 122,880 | 359,680 | 482,560 |
| MM2S payload | 24,985,344 B | 20,660,992 B | 45,646,336 B |

原图只改指定 `MatMulInteger` 节点的算子域、类型和投影 ID，状态、动态量化、缩放与其他依赖沿用源图。每个节点继续消费自己的权重边。候选批次汇总有 38 种几何形状。单 job 约束、8×8×64 包格式与 M6/M7/M8 接口保持现有版本。

## 主机验证与快照

真实 ORT 1.24.4 用同一个实录首 chunk 运行两次，每次核对 161 个投影提交的数据包和 75 个图输出。原图输出逐字节一致。路由探针检测到同形状误路由和权重替换，ORT 拒绝缺失或越界 ID。原 37 节点的实时 ORT 回放再次通过，其在扩展包中的 ID、权重、工作表和输入输出包哈希均相同。[扩展 ORT](host_ort.json) · [37 节点回归](regression_37.json)

正式开发使用 `build/tests/expanded-gemm-candidate-r2`。实际执行绑定 r1，逐文件复核确认 r2 的 492 个生成文件与 r1 完全一致，包含 ONNX、原始捕获、全部包、HAL 表和 M6 profile。r2 的 manifest 更新了生成器身份和路径等元数据。[最终清单](final_candidate_manifest.json) · [文件等价检查](candidate_equivalence.json)

## 独立 Golden 与联合 RTL

独立检查器从原始 ONNX、固定 profile 和容量上限推导筛选集合及 ID，针对 161 个节点验证独立 INT64、482,560 个 INT32 输出以及全部 8,256 个 work 的输入、padding、输出和 M6 ROM。含槽位对齐的 TX staging 汇总为 46,108,672 B。Icarus 通过 39 个 M6/M7/M8 代表用例，覆盖全部 38 种形状、同形状不同 ID、无效 ID、M=4 和 K 尾片。相同检查器也复跑了原 37 节点候选。板上 DMA 与实际性能待测。[独立报告与命令](../../P7-003/20261126-expanded-gemm-verify-r2/report.md) · [仿真日志](../../P7-003/20261126-expanded-gemm-verify-r2/simulation.log) · [原 37 节点数值与 RTL 回归](regression_37_rtl.json)

整机实现、ARM32 资源、实际 DMA 与最终 ASR 加速待测。若全部缓存模板和 B 快照驻留，模型合计 61,089,792 B，另计在途 job 或运行库内存。[正式性能测量边界](../../../docs/verification/PERFORMANCE_BENCHMARK.md#bench-004)

## 本机复跑

在仓库根运行，输出目录使用新路径。

```powershell
$py = 'build/host/m3_pc_venv/Scripts/python.exe'
$modelDir = 'model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01'
$candidate = 'build/tests/expanded-gemm-replay'
$cxx = 'build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang++.exe'
$sdk = 'build/host/p1_003_downloads/onnxruntime-win-x64-MD-Release-1.24.4'
& $py scripts/model_preparation/prepare_ffn_batch.py --expanded --model "$modelDir/model.int8.onnx" --audio "$modelDir/test_wavs/0.wav" --tokens "$modelDir/tokens.txt" --output-dir $candidate
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py scripts/verification/run_third_projection_graph.py --batch --model "$modelDir/model.int8.onnx" --candidate-dir $candidate --ort-sdk $sdk --cxx $cxx --output-dir build/tests/expanded-gemm-ort-replay
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py scripts/verification/check_ffn_batch.py --expanded --candidate-dir $candidate --output-dir build/tests/expanded-gemm-rtl-replay
```
