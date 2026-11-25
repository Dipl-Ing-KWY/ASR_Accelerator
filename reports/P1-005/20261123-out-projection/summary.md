# P1-005 首个 PL 候选与 CPU Reference 验收

2026-11-23 · M3.S03、M3.S04 · `T-MODEL-02` 改图与状态子项 PASS · `deployable=false`

本轮选择 Zipformer 输出投影 `/out/MatMul_quant`，并用原图、改图和独立宽整数参考证明 CPU 路径等价。模型锁定为 P1-001 的 Zipformer Small CTC INT8 发行版，ONNX 标准域 opset 13。[固定来源](../../P1-001/20261118-model-source/summary.md) · [改图模型](../../../model/prepared/20261123-p1-005-reference/model.fixed_ref.onnx) · [CPU Reference DLL](../../../model/prepared/20261123-p1-005-reference/reference_kernel.dll) · [交付 manifest](manifest.json)

## 候选选择

下表使用 P1-004 板上双线程的同一次 ORT profile。时间为对应节点的 9 次 CPU kernel 累计，矩阵运算量来自原图权重和实际 trace shape。两条 MatMul 路径的时间涵盖 ORT 融合的动态量化、矩阵乘法和缩放。[P1-004 基线](../../P1-004/20261122-navigator-b1/summary.md) · [逐次时间与维度](numeric_contract.json)

| 原图候选 | 板上累计 | 每次 MAC | 选择依据 |
|---|---:|---:|---|
| `/out/MatMul_quant` | 102.492 ms | 14,942,208 | 固定 `M=32, K=2432, N=192`，一次矩阵乘法，标量零点，可逐元素精确复现 |
| `/feed_forward3/out_proj/MatMul_quant` | 38.508 ms | 3,932,160 | 同类整数路径，权重开销较小，留作后续候选 |
| `/pointwise_conv1/Conv` | 429.206 ms | 29,884,416 | 1×1 卷积可映射为矩阵运算，原图计算为 FP32，迁移到当前整数阵列需要新的量化与精度证据 |

所选融合节点平均 11.388 ms/次，约占该次 profile 记录的总 kernel 时间 0.96%。这为首个真实算子的选型提供实测依据。对其整数核心单独加速的收益仍待测。

## 数值与搬运边界

只替换原图标准域 `MatMulInteger` 为 `asr.ref::FixedMatMulInteger` v1。节点名、有序输入、输出张量名以及原图其余部分保持一致。原图继续负责动态量化、FP32 转换、两个标量 scale 的相乘、结果缩放和沿输出通道广播的 bias。原权重 scale 为 FP32 标量。[数值合同](numeric_contract.json) · [ONNX MatMulInteger](https://onnx.ai/onnx/operators/onnx__MatMulInteger.html)

| 顺序 | 张量 | 维度 | 含义 |
|---:|---|---|---|
| 0 | A `uint8` | `[1,32,2432]` | 每次调用由原 `DynamicQuantizeLinear` 产生 |
| 1 | B `int8` | `[2432,192]` | 固定权重，逻辑索引 `B[k,n]` |
| 2 | Za `uint8` | `[]` | 本次调用的激活零点，允许 0–255 |
| 3 | Zb `int8` | `[]` | 固定为 0 |
| 输出 | Y `int32` | `[1,32,192]` | 完整 K 归约，无舍入和饱和 |

以有符号 9 位表示 `A−Za`，B 保持有符号 8 位。乘积绝对值上界为 `255×128=32,640`，2432 项累加绝对值上界为 **79,380,480**，至少需要有符号 **28 位**。CPU DLL 用 INT64 累加并写出 INT32。M8 原型已有输入 signedness 和标量零点接口，可用来核对该合同的中心化步骤。真实 profile、长 K 和 Tile 归约仍需 P1-006 与 P4 验证。[M8 实现规格](../../../docs/spec/implementation/08_COMPUTE_ENGINE_IMPL.md)

每次调用的未填充载荷估算为 A 77,824 B、B 466,944 B、两个零点各 1 B、Y 24,576 B，合计 **569,346 B**。假设 B 与 Zb 已驻留，下限为 **102,401 B/次**。两种估算均未计入对齐、分块复制、描述符、DDR 同步与重新搬运。权重驻留仅作为成本情景，工作集和 AXI DMA/HP 吞吐仍待确定。

## 验收与范围

| 检查 | 结果 |
|---|---|
| M03-IF-002 / M03-FR-002 固定图边界 | PASS。ONNX checker 通过，反向还原节点类型和新增域后，完整 ModelProto 与原图序列化一致。改图工具拒绝错误合同 shape，退出码 1 且没有生成模型。 |
| M03-NUM-001 精确整数 | PASS。每个 chunk 的原图与 DLL 输出均与独立 NumPy INT64 oracle 逐元素一致。极端输入包含 `B=-128`，得到正负 79,380,480。错误 shape、非零 Zb、缺少注册均按预期拒绝。 |
| M03-TM-001 流式状态与输出 | PASS。两段实录分别运行完整/短输入/独立新流，共 21 次推理。每步对比 75 项图输出（logits 和 74 项状态），记录输入与输出 hash，双方独立向前递推。完整文件加载与加探针的运行结果一致，CTC token 和文本一致。 |

两种模型使用相同的 CPU EP 优化设置做正式对照。另行测试 `ORT_ENABLE_ALL` 时，原图和改图的输出在同一设置下逐位相同。跨优化设置对比时，两图均出现浮点差异，所比较的 logits 和状态的最大绝对差约为 0.867，原因待定位。精确验收采用 `ORT_DISABLE_ALL`。本轮覆盖独立新建流，端点触发的运行时 reset 留待相应用例。

**待验**包括 P1-006 的 pack/unpack、work 表与容量，真实子图的 ARM32 与 PL 联调，以及端到端提速。P3-001 提供开始 P1-006 所需的 DMA/IP 能力和设计容量。[开发计划](../../../docs/AGENT_DEVELOPMENT_PLAN.md)

## 主机复跑

使用 Windows x64、Python 3.11.5、NumPy 1.26.4、ONNX 1.20.1、sherpa-onnx 1.12.40、ONNX Runtime 1.24.4 CPU EP 与 llvm-mingw Clang 22.1.8。构建脚本的 `--sdk` 和 `--cxx` 可指定同版本的本地安装位置。仅在当前 PowerShell 会话通过 `PYTHONPATH` 指向额外的 ORT wheel，项目既有的 ONNX Runtime 1.23.2 环境继续保留。[ORT Custom Op 文档](https://onnxruntime.ai/docs/reference/operators/add-custom-op.html)

在项目根目录运行。每次复跑用新的 `$run` 目录。

```powershell
$py = 'build/host/m3_pc_venv/Scripts/python.exe'
$src = 'model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01'
$run = 'build/host/p1_005_reproduce'
$profile = 'reports/P1-004/20261122-navigator-b1/profile/ort-intra2_2018-03-09_13-29-59.json'
$ort = 'build/tests/p1_005_verify_ort124'

& $py scripts/model_preparation/derive_numeric_contract.py --model "$src/model.int8.onnx" --arm-profile $profile --output "$run/numeric_contract.json"
& $py scripts/model_preparation/rewrite_fixed_subgraph.py --model "$src/model.int8.onnx" --contract "$run/numeric_contract.json" --output-dir $run
& $py scripts/build/build_p1_005_reference.py --output-dir $run

if (-not (Test-Path "$ort/onnxruntime-1.24.4.dist-info")) {
    & $py -m pip install --no-deps --target $ort onnxruntime==1.24.4
}
$previousPythonPath = $env:PYTHONPATH
$env:PYTHONPATH = (Resolve-Path $ort).Path
try {
    foreach ($sample in 0, 1) {
        & $py scripts/verification/run_p1_005_reference.py --original "$src/model.int8.onnx" --rewritten "$run/model.fixed_ref.onnx" --dll "$run/reference_kernel.dll" --audio "$src/test_wavs/$sample.wav" --tokens "$src/tokens.txt" --output-dir "$run/pc_$sample"
        if ($LASTEXITCODE) { throw "P1-005 verification failed for sample $sample" }
    }
} finally {
    $env:PYTHONPATH = $previousPythonPath
}
```

运行记录包含完整调用参数、输入和构建产物 hash、工具版本、每个 chunk 的输出与状态 hash。[0.wav 记录](raw/pc_0/result.json) · [1.wav 记录](raw/pc_1/result.json) · [改图检查](raw/reverted_graph_check.json)
