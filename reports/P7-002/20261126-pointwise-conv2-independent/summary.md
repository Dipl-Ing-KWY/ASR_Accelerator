# P7-002 pointwise_conv2 独立验证

## 任务与验证快照

- 范围：冻结 Zipformer 图的 `/pointwise_conv2/Conv` 离线 U8×S8 候选及其 FP32 残差分支；无板卡操作。
- 冻结依据：[点卷积 GEMM 候选规格](../../../docs/spec/implementation/M3_POINTWISE_CONV_GEMM_CANDIDATE.md)，SHA-256 `fc48812cd98addc60b1dbca8d755a08ad1ce6c2588247f2ed2d556f8ca27c509`；[测试计划](../../../docs/verification/TEST_PLAN.md)，SHA-256 `307f51a9a06a04499849dceb2d98248860187c22af0aa2f757728cf1c9bfb806`。实现计划 §14–15 按本任务包执行。
- 基准 commit：`8b0b14a79296e387e02951fcd695de4f7b1b1d7b`。工作树含未提交改动；本次通过源文件与产物哈希锁定正式验证快照，见 [snapshot_hashes.json](snapshot_hashes.json)。
- 冻结模型：`model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/model.int8.onnx`，SHA-256 `68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a`。
- 候选 ONNX：`build/tests/pointwise-conv2-replay/model.pointwise_conv_candidate.onnx`，SHA-256 `53da1f3a3e70e8a567c12f111e43b433b8a0afbcffa468893ba08ebeb18c4e47`。
- 候选生成器 SHA-256 `60aeb3058f2b2807b68c9c0317cc975e9ea2a0853bfba8a4703dded11fecafd6`；量化/GEMM helper SHA-256 `32e8cceee1dc1f5a88dab006e19714993c8b13465a4770571d2477dba9b6d0d8`。

## 独立预期与结果

从原图确认 Conv2 输入 `/activation/Sub_3_output_0`，权重 `[128,384,1,1]`、bias `[128]`，输出 `[1,128,32,19]`。紧接原始 `/Add_1` 输入顺序为 `[/Slice_output_0, /pointwise_conv2/Conv_output_0]`，两者及输出均为 FP32。独立验证逐字节比较了除 Conv2 外的图节点和原 initializer；`/Add_1` 字节完全相同，输入顺序未变。只有 Conv2 被替换，候选仅增加量化权重、scale 和零点三个 initializer。

独立测试从候选抽取量化 Conv2 和原始 Add 构成小图，用独立 DynamicQuantizeLinear 公式、逐输出通道权重量化、INT64 矩阵乘法及分开的 FP32 gain/bias/Add 建立 oracle。合成残差覆盖一个空间位置的精确抵消，并在其他位置保留不同残差值。量化激活、权重、全部累加、Conv 输出及 Add 输出均与 oracle 精确匹配；残差抵消位置 128 个输出为精确零。两项独立测试均 PASS，完整日志见 [unittest.log](unittest.log)。

运行器对 `test_wavs/0.wav` 的 9 个 streaming chunks 做完整图回放：FP32 Conv2 对比相对 RMSE 为 2.11%–3.54%，全 144 帧 argmax 未变化，CTC 序列一致。每块 77,824 个残差相加输出均以独立 FP32 `Add(skip, conv)` 逐位核对通过；skip 与原图 bitwise 相同。运行器结果和每块明细见 [replay results](../../../build/tests/pointwise-conv2-replay/results.json)。

代表性 M8 INT32 tile 回放：8×8（64 个结果）PASS，16×16（256 个结果）PASS；命令、源哈希、日志及向量见 replay results 和 `build/tests/pointwise-conv2-replay/m8_{8,16}/`。本项是离线仿真，不构成板级证据。

## 验收台账

| 验收类别 | 状态 | 证据 / 说明 |
|---|---|---|
| 独立图范围与 Add 契约 | PASS | `unittest.log`；原 `/Add_1` 节点、输入顺序及其他节点/initializer 未变 |
| 独立量化、INT64 GEMM、FP32 Conv+bias+residual | PASS | `unittest.log`；含取消与 distinct residual 用例 |
| 软件参考 / 真实语音 streaming | PASS | [replay results](../../../build/tests/pointwise-conv2-replay/results.json)，9 chunks；144 帧 argmax 与 CTC 一致 |
| M8 RTL 代表性回放 | PASS | 8×8 与 16×16 各一 tile；命令和原始仿真日志在 `build/tests/pointwise-conv2-replay/m8_{8,16}/` |
| 实板 | NOT_RUN | 本任务明确为 offline candidate；无板卡验证 |
| 完整部署 / 系统 E2E | NOT_RUN | 候选仍为 `deployable=false`；没有 DMA/PL 实际算子接入 |

## 实际命令与环境

工作目录：`D:\Github_Project\ASR_Accelerator`；Windows x64；Python 3.11 venv；ONNX Runtime 1.23.2、NumPy 1.26.4。候选生成和整 WAV 命令按冻结结果记录为：

```powershell
& build/host/m3_pc_venv/Scripts/python.exe scripts/verification/run_pointwise_conv_candidate.py `
  --node pointwise_conv2 `
  --model model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/model.int8.onnx `
  --audio model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/test_wavs/0.wav `
  --tokens model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/tokens.txt `
  --output-dir build/tests/pointwise-conv2-replay --rtl
```

Exit status: 0 (`PASS_ARITHMETIC`; both RTL replays PASS). 独立检查实际命令：

```powershell
build/host/m3_pc_venv/Scripts/python.exe -X utf8 -m unittest -v tests.ps_only.model_preparation.test_pointwise_conv2_candidate
```

Exit status: 0，2 tests。完整日志在本目录 `unittest.log`。候选输出、tile packets/goldens、RTL vectors/logs 留存于 `build/tests/pointwise-conv2-replay/`；主机运行器逐 chunk 明细为 `build/tests/pointwise-conv2-replay/results.json`。

## 限制与交接

验证仅覆盖该固定模型、单份 WAV、候选软件路径和 M8 代表性 tile；精度发布门槛、冻结多样本语料、ARM32 性能、DMA/阵列整调用时及板测仍待后续任务。该结果不把合成 profile 标为 deployable，也不据此宣称系统加速。
