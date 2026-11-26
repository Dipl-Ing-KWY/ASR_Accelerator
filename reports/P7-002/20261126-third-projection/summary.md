# 第三个 8×8 固定 GEMM 节点离线接入

2026-11-26 · 候选 `deployable=false` · 板测 `NOT_RUN`

候选为 `/feed_forward3/out_proj_1/MatMul_quant`。原图 `A[32,1,640]`、动态 `Za=6` 和 `B[640,192]` 来自实际语音首个 chunk 的原始 ONNX 边界及其命名 initializer。候选 B 为 `onnx::MatMul_9336_quantized`，旧 FFN3 为 `onnx::MatMul_9247_quantized`。[候选规格](../../../docs/spec/implementation/M3_THIRD_PROJECTION_CANDIDATE.md) · [生成清单](candidate_manifest.json)

## 改图与工作路由

候选图引入 `asr.test.hal` v1，替换三个批准的整数计算节点。恢复这三处替换和 opset import 后，序列化 ONNX 与源图完全一致。新算子 `FixedMatMulIntegerFfn3Next` 通过显式启用的测试注册取得自身 host HAL 投影身份，B 仍来自该节点的输入边。旧 FFN3 的生成工作表和解码器可复用，生成器验证候选表与旧表逐字节一致。三路候选 M6 ROM 将新增工作映射到 `block_id=3, shape_id=1, work_id=0–95`。每 work 10,248 B TX、256 B RX，独立的 B 权重位于候选包内。[M3 生成器](../../../scripts/model_preparation/prepare_third_projection.py) · [M6 配置生成器](../../../scripts/model_preparation/generate_projection_control_profile.py)

## 验证证据

- 真实 ORT 1.24.4 以同一首 chunk 输入运行候选图两次。每次的 75 个图输出与原图逐字节一致，三个投影各调用两次。两条同形状 FFN3 的完整打包分别逐字节匹配各自参考。默认注册拒绝候选图，替换成旧 FFN3 的同形状 B 后候选路由检查报出 `third-node payload mismatch`。原双投影 ORT 回归通过。[三节点 ORT](host_ort.json) · [双节点回归](host_dual_regression.json)
- 独立 INT64 复核第三节点的 6,144 个输出全部与源图匹配，核对全部 96 work、960 个 K 分片、偏移及包字节。用同一份 A/Za 和旧 FFN3 的 B 计算时有 6,142 个元素不匹配，其中 work 0 的 64 个元素均不匹配。Icarus 独立回放覆盖 block 3 的 work 0、47、95 及旧 block 2 的 work 0。[独立验证](../../P4-007/20261126-third-projection-run5-directed/result.json)
- XSIM 2025.2 装载由候选包生成的 M6 ROM，回放 block 3 的全部 **96 个 work**，随后回放旧 block 2 的 work 0。所有结果与独立 Golden 一致，并核对输入输出计数、TLAST、完成状态和 IRQ。旧版 8×8 Navigator 桥接回归通过。全量 Icarus 重复运行在 XSIM 通过后停止。[全量 RTL](full_rtl.json) · [旧版 RTL 回归](v1_rtl.json)

候选生成包位于 `build/tests/third_projection_generator_run5/`，包含改图、工作表、输入包、结果包和实际首 chunk 输入。现有 Linux 提交对第三个测试身份返回不支持，后续实板接入须绑定候选 ROM 与 M5 执行配置，按同一数据复测 DMA、完整输出与性能。

## 本机复跑

```powershell
$py = 'build/host/m3_pc_venv/Scripts/python.exe'
$modelDir = 'model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01'
$candidate = 'build/host/third-projection-replay'
& $py scripts/model_preparation/prepare_third_projection.py --model "$modelDir/model.int8.onnx" --audio "$modelDir/test_wavs/0.wav" --tokens "$modelDir/tokens.txt" --capture reports/P1-005/20261123-dual-projection/raw/capture_final.npz --output-dir $candidate
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py scripts/verification/run_third_projection_graph.py --model "$modelDir/model.int8.onnx" --candidate-dir $candidate --ort-sdk build/host/p1_003_downloads/onnxruntime-win-x64-MD-Release-1.24.4 --cxx build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang++.exe --output-dir build/tests/third-projection-ort-replay
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py scripts/verification/run_third_projection_rtl.py --candidate-dir $candidate --capture "$candidate/capture.npz" --full --output-dir build/tests/third-projection-rtl-replay
```
