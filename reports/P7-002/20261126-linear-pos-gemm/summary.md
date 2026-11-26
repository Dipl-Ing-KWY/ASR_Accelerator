# 173 节点 8×8 GEMM 候选与位置投影

2026-11-26 · 本机候选 · `deployable=false` · 板测 `NOT_RUN`

以 `--linear-pos` 扩展原 161 节点映射。12 个容量内的位置投影追加为 ID 162–173，继续使用原始 U8 A、动态 Za 和各自的 S8 B。`FixedMatMulIntegerBatch` 绑定新 ID，M6 以同一 ID 选择各自的工作记录。现有 8×8、K 分片深度 64、16 位 BTT 和每 job 上限沿用。[冻结规格](../../../docs/spec/implementation/M3_FFN_BATCH_CANDIDATE.md) · [容量审计](../20261126-gemm-mapping-audit/inventory.json)

| M/K/N | 节点数 | 每节点 work | 末行 tile 有效行 |
|---|---:|---:|---:|
| 319/48/16 | 2 | 80 | 7 |
| 159/48/16 | 4 | 40 | 7 |
| 79/48/16 | 4 | 20 | 7 |
| 39/48/32 | 2 | 20 | 7 |

位置投影新增 440 work、27,936 个 INT32 元素和 454,080 B TX payload。合并后共 173 个节点、42 种形状、8,696 work 和 510,496 个 INT32 元素。新增部分占双核 A9 profile 中 0.237% 的累计 kernel 时间，合计覆盖约 15.82%。这些数据用于映射盘点，实际 DMA 和端到端性能待测。

## 改图与路由验收

真实 ORT 1.24.4 使用同一首个实录 chunk 两次运行完整候选图。每次的 173 笔提交均与本节点的参考输入包逐字节一致，75 个图输出均与原图逐字节一致。将两个 319/48/16 位置投影互换 ID 或替换成对方权重时，路由探针检出包差异。ORT 在初始化拒绝缺失 ID 或越界 ID。原 161 节点包的 ID、B 权重、工作表、TX/RX 和 8,256 条 M6 work 记录均与扩展前一致，原候选的 ORT 复跑也通过。[173 节点 ORT](host_ort.json) · [161 节点回归](regression_161.json) · [候选包清单](candidate_manifest.json)

## 独立 Golden 与 RTL

独立检查覆盖全部 173 个节点的原图绑定、INT64 Golden、8,696 个工作包及 510,496 个 INT32 输出。Icarus 的 56 个联合用例覆盖全部 42 种形状、每个新增位置投影的代表 work、同形状不同 ID 和无效 ID。四种位置投影各验证一个末行 tile，M 有效行数为 7、K 为 48、RX 为 224 B。RTL 前缀回放包含既有 ID 1 和 161。Icarus 报告夹具文件短于为多批次预留的静态数组，实际读地址均在独立核对过的夹具范围内。[独立验收与命令](../20261126-linear-pos-verify-r1/report.md) · [RTL 日志](../20261126-linear-pos-verify-r1/simulation.log) · [原 161 节点一致性](../20261126-linear-pos-gemm-candidate-r1/prefix_161_equality.json)

## 本机复跑

在仓库根目录运行，输出目录使用新路径。

```powershell
$py = 'build/host/m3_pc_venv/Scripts/python.exe'
$modelDir = 'model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01'
$candidate = 'build/tests/linear-pos-gemm-replay'
$cxx = 'build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang++.exe'
$sdk = 'build/host/p1_003_downloads/onnxruntime-win-x64-MD-Release-1.24.4'
& $py scripts/model_preparation/prepare_ffn_batch.py --linear-pos --model "$modelDir/model.int8.onnx" --audio "$modelDir/test_wavs/0.wav" --tokens "$modelDir/tokens.txt" --output-dir $candidate
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py scripts/verification/run_third_projection_graph.py --batch --model "$modelDir/model.int8.onnx" --candidate-dir $candidate --ort-sdk $sdk --cxx $cxx --output-dir build/tests/linear-pos-gemm-ort-replay
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py scripts/verification/check_ffn_batch.py --linear-pos --candidate-dir $candidate --output-dir build/tests/linear-pos-gemm-rtl-replay
```
