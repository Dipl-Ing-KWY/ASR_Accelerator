# P1-005 双投影 CPU Reference 与 M8 回放

2026-11-23 · M3.S03–S05、M8.S01–S06 · CPU 等价与逻辑 RTL 仿真 PASS · `deployable=false`

将 `/feed_forward3/out_proj/MatMul_quant` 加入同一套固定整数计算路径。双投影改图仍使用 ONNX Custom Op `asr.ref::FixedMatMulInteger` v1，CPU DLL 从同一配置生成固定 shape 白名单。量化、缩放、bias、激活和流式状态仍由原图处理。[固定配置](../../../configs/model_preparation/fixed_projection_reference.json) · [改图 ONNX](../../../model/prepared/20261123-p1-005-dual-reference/model.fixed_ref.onnx) · [参考 DLL](../../../model/prepared/20261123-p1-005-dual-reference/reference_kernel.dll) · [归档 manifest](manifest.json)

| 原图节点 | A / B / Y | 展平后 M、K、N | INT32 累加绝对值上界 | 原始张量载荷/次 |
|---|---|---|---:|---:|
| `/out/MatMul_quant` | `[1,32,2432]` / `[2432,192]` / `[1,32,192]` | `32,2432,192` | 79,380,480 | 569,346 B |
| `/feed_forward3/out_proj/MatMul_quant` | `[32,1,640]` / `[640,192]` / `[32,1,192]` | `32,640,192` | 20,889,600 | 167,938 B |

两个节点均用 U8 激活和动态标量零点、S8 固定权重和零点 0。数组 A 的前两轴按行展开，B 在行之间共享，最后按原 rank-3 形状写回 Y。共用 32 位累加器覆盖两个节点的最坏整数范围。载荷包含 A、B、Y 和两个零点，未计对齐、DMA 描述符、分块重复载入或缓存策略。[输出投影数值推导](contracts/out.json) · [FFN 数值推导](contracts/ffn3.json)

## 逻辑工作表

采用存量 M8 4×4 仿真配置，每个 K 分片最多 64 项。两个节点各有 384 个输出 Tile，分别由 38 和 10 片覆盖单个 Tile 的完整 K。工作表按 `m0 → n0` 枚举 Tile，每个节点的 work ID 从 0 开始。与节点相关的 A、B 和 Za 在该 work 的首片请求前选定，后续分片保持相同参数。仿真交替运行两个节点，在最后一个 Tile 响应完毕后回到输出投影，检查旧 K、零点和部分和均已清除。[生成结果](logical_work_table.json) · [M8 接口时序](../../../docs/spec/implementation/M8_SYSTOLIC_PROTOTYPE.md)

同步请求、操作数、结果和响应直接连接现有 `compute_engine_top`。逻辑表覆盖输出坐标与 K 分片，P1-006 仍需 P3-001 的容量和 AXI DMA 约束才能形成实际字节布局、copy plan 和 ROM。M8 真实投影的板上计时、ARM32 Custom Op、DMA 端到端性能及 FP32 卷积量化继续待验。

## 验收结果

| 验收项 | 实际证据 |
|---|---|
| M03-FR-002 / M03-IF-002 改图 | ONNX checker 通过。撤销两个节点的替换和新增 domain 后，序列化 ModelProto 与原图逐字节一致。重复合同拒绝。原单算子改图的 hash 与历史交付一致，并用新 DLL 复跑通过。 |
| M03-NUM-001 / M03-TM-001 CPU 等价 | 两段真实音频各运行完整、短输入和独立新流，共 21 个 chunk。每步双投影整数结果与 INT64 oracle 逐元素一致，75 项图输出（logits 和 74 项状态）逐位一致，CTC token 与文本一致。错误 shape 组合、非零权重零点及缺少 Custom Op 注册均被拒绝。 |
| M8 数值与时序 | 使用从原图首个真实 chunk 捕获的 A 与 Za，以及原图各自的 B。两个节点的 Za 分别为 114 和 1。验证器核对坐标、tag、完整 K、接受与提交计数、结果顺序、背压稳定性和分片响应。工作表故意制造 K 空洞时在生成激励之前拒绝。 |

CPU 正式对照使用 `ORT_DISABLE_ALL`。两图在 `ORT_ENABLE_ALL` 下也逐位一致。跨优化设置的共同浮点差异继续作为独立诊断。[0.wav 对照](raw/pc_0_final/result.json) · [1.wav 对照](raw/pc_1_final/result.json) · [单算子回归](raw/legacy_final/result.json)

Vivado Simulator 2025.2 全量回放通过 **769 个 work**、**12,304 个 INT32 输出元素**和 **18,470 个分片响应**。包含所有 768 个逻辑 work 和一次返回首 work 的重复检查。Icarus 完成 9 个代表 work 的互操作回放和已有的 13 个合成回归配置；重复发起的 Icarus 全量作业在 XSIM 通过后结束。仿真覆盖一个首 chunk 的全输出矩阵，主机等价覆盖 21 个 chunk。[全量结果](raw/xsim/result.json) · [全量日志](raw/xsim/simulation.log)

## 复跑

Windows x64，既有 M3 Python 3.11 环境，ONNX Runtime 1.24.4 CPU EP，llvm-mingw Clang 22.1.8 与 Icarus Verilog。对每次复跑使用新的输出目录。添加 ORT 1.24.4 的本地 wheel 目录到当前 PowerShell 的 `PYTHONPATH`。

```powershell
$py = 'build/host/m3_pc_venv/Scripts/python.exe'
$src = 'model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01'
$run = 'build/host/p1_005_dual_reproduce'
$profile = 'reports/P1-004/20261122-navigator-b1/profile/ort-intra2_2018-03-09_13-29-59.json'

& $py scripts/model_preparation/derive_numeric_contract.py --model "$src/model.int8.onnx" --arm-profile $profile --node '/out/MatMul_quant' --output "$run/out.json"
& $py scripts/model_preparation/derive_numeric_contract.py --model "$src/model.int8.onnx" --arm-profile $profile --node '/feed_forward3/out_proj/MatMul_quant' --output "$run/ffn3.json"
& $py scripts/model_preparation/compile_projection_work.py --contract "$run/out.json" --contract "$run/ffn3.json" --output "$run/work.json"
& $py scripts/model_preparation/rewrite_fixed_subgraph.py --model "$src/model.int8.onnx" --contract "$run/out.json" --contract "$run/ffn3.json" --output-dir $run
& $py scripts/build/build_p1_005_reference.py --output-dir $run

$ort = 'build/tests/p1_005_verify_ort124'
if (-not (Test-Path "$ort/onnxruntime-1.24.4.dist-info")) {
    & $py -m pip install --no-deps --target $ort onnxruntime==1.24.4
}
$previousPythonPath = $env:PYTHONPATH
$env:PYTHONPATH = (Resolve-Path $ort).Path
try {
    & $py scripts/verification/run_p1_005_reference.py --dual --original "$src/model.int8.onnx" --rewritten "$run/model.fixed_ref.onnx" --dll "$run/reference_kernel.dll" --audio "$src/test_wavs/0.wav" --tokens "$src/tokens.txt" --output-dir "$run/pc_0" --capture-first "$run/capture.npz"
    if ($LASTEXITCODE) { throw '0.wav 验证失败' }
    & $py scripts/verification/run_p1_005_reference.py --dual --original "$src/model.int8.onnx" --rewritten "$run/model.fixed_ref.onnx" --dll "$run/reference_kernel.dll" --audio "$src/test_wavs/1.wav" --tokens "$src/tokens.txt" --output-dir "$run/pc_1"
    if ($LASTEXITCODE) { throw '1.wav 验证失败' }
} finally {
    $env:PYTHONPATH = $previousPythonPath
}
& $py scripts/verification/run_m8_projection_replay.py --full --table "$run/work.json" --capture "$run/capture.npz" --model "$src/model.int8.onnx" --output-dir "$run/rtl"
```

已归档的全量激励可直接在 XSIM 复跑。下面的命令使用新建目录和参数文件，适用于 Windows 上的 Vivado 2025.2。

```powershell
$repo = (Get-Location).Path
$stim = (Join-Path $repo 'reports/P1-005/20261123-dual-projection/raw/rtl_final/vectors.txt').Replace('\','/')
$xsim = 'build/tests/dual_projection_xsim_replay'
New-Item -ItemType Directory -Path $xsim -ErrorAction Stop | Out-Null
Push-Location $xsim
try {
    & xvlog -sv "$repo/pl/rtl/compute/systolic_array.sv" "$repo/pl/rtl/compute/compute_engine_top.sv" "$repo/pl/tb/compute/tb_projection_replay.sv"
    if ($LASTEXITCODE) { throw 'xvlog 失败' }
    & xelab --timescale 1ns/1ps tb_projection_replay -s dual_replay
    if ($LASTEXITCODE) { throw 'xelab 失败' }
    @('dual_replay','--runall','--onerror','quit','--testplusarg',"STIM=$stim",'--log','simulation.log') | Set-Content -Encoding ascii args.txt
    & xsim --file args.txt
    if ($LASTEXITCODE -or -not (Select-String 'PASS projection replay works=769' simulation.log -Quiet)) { throw 'XSIM 回放失败' }
} finally {
    Pop-Location
}
```
