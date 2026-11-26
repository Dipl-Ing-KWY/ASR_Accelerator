# 37 节点 8×8 GEMM 批量接入

2026-11-26 · 本机候选 · `deployable=false` · 板测 `NOT_RUN`

同一候选图包含 OUT 与全部 36 个 FFN1/2/3 `out_proj`，比三节点候选多 34 个。8×8 排程跨 13 种 M/K/N 组合，共 2,016 个 work。按这一批节点各调用一次，TX 包有效字节合计 24,985,344 B，CPU 双线程 profile 覆盖全部 kernel 时间的 8.12%。该覆盖按同一份九次 Decode 的板端 CPU profile 计算。[容量和耗时来源](../20261126-gemm-mapping-audit/inventory.json)

批量构建由生成的节点属性、固定形状、权重、HAL 工作表及 M6 ROM 按相同 ID 绑定。输出块、调用实例和模板各自保留投影身份，同形状节点不通过 shape 路由。普通版本保留既有双节点与第三节点配置，批量只在主机显式注册。该候选用于缩短增量接入周期，真实 PL 收益取决于逐 work 调度与搬运和批量 ROM 的实现结果。[候选规格](../../../docs/spec/implementation/M3_FFN_BATCH_CANDIDATE.md)

## 主机验证

真实 ORT 1.24.4 使用同一个实录首 chunk 运行候选图两次。每次有 37 个独立投影调用，逐节点的完整 TX staging 字节均与各自参考一致，75 个图输出均与原图逐字节相同。缺失与越界 ID 被 ORT kernel 初始化拒绝。同形状错 ID 与错权重负例由独立路由探针在包字节对照时检出。原三节点候选单独回归。[批量 ORT](host_ort.json) · [三节点回归](triple_regression.json) · [候选包身份](candidate_manifest.json)

## 独立数值与 RTL 验证

从源 ONNX initializer 和实录 A、Za 独立计算 INT64，对照全部 37 节点的 122,880 个 INT32 元素和 2,016 个工作包、布局、尾 tile padding 与 M6 ROM 记录。Icarus 通过 14 条代表 work，覆盖全部 13 种几何形状、同形状不同 ID、M=4 短行及非法 ID 拒绝。仿真数组为多组候选预留，`$readmemh` 提示文件未填满数组，回放只读取夹具声明的有效范围。[独立 manifest 与命令](../../P7-003/20261126-ffn-batch-verify-r3/result.json) · [仿真日志](../../P7-003/20261126-ffn-batch-verify-r3/simulation.log)

37 个 job 的模板及 B 快照若全部命中并驻留，合计 32,053,248 B（约 30.57 MiB），该数包含槽位填充，另有在途 job、运行库和流式状态占用。正式接入需实测 ARM 内存、DMA 吞吐和两千余工作选择项的实现时序。批量图的离线通过不涉及系统综合和板级数据。[板测范围与计时标准](../../../docs/verification/PERFORMANCE_BENCHMARK.md#bench-004)

## 本机复跑

在仓库根运行，输出目录使用新路径。板上候选仍需另行构建及验收。

```powershell
$py = 'build/host/m3_pc_venv/Scripts/python.exe'
$modelDir = 'model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01'
$candidate = 'build/tests/ffn-batch-replay'
$cxx = 'build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang++.exe'
$sdk = 'build/host/p1_003_downloads/onnxruntime-win-x64-MD-Release-1.24.4'
& $py scripts/model_preparation/prepare_ffn_batch.py --model "$modelDir/model.int8.onnx" --audio "$modelDir/test_wavs/0.wav" --tokens "$modelDir/tokens.txt" --output-dir $candidate
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py scripts/verification/run_third_projection_graph.py --batch --model "$modelDir/model.int8.onnx" --candidate-dir $candidate --ort-sdk $sdk --cxx $cxx --output-dir build/tests/ffn-batch-ort-replay
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py scripts/verification/check_ffn_batch.py --candidate-dir $candidate --output-dir build/tests/ffn-batch-rtl-replay
```
