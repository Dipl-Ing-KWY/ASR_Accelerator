# P1-002 M3.S02 主机验收裁判

**结果：M3.S02 主机分项 PASS；G0/部署验收仍为 PARTIAL_NOT_COMPLETE。** 对应需求 `M03-IF-002`、`M03-IF-003`、`M03-TM-001`、`M00-IF-005`，测试 `T-MODEL-01`。本轮只裁定固定原模型的 Windows x64 图与流式状态证据。

## 输入与环境

固定模型 `model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/model.int8.onnx` SHA-256 `68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a`；`0.wav` 全文件 SHA-256 `668bf8df51a10027b84d5d8816a1ce11ae93545538dc05cfe2aa6811d399c250`；[canonical 来源清单](../../../model/metadata/model_source_manifest.json) SHA-256 `70577f3bb2060b6c87e4ec059fa8e7abb3ca6705ae18d72b2b9d81eb2cad8acf`。工具为 Windows x64、Python 3.11.5、ONNX 1.20.1、ONNX Runtime 1.23.2 CPU EP、sherpa-onnx 1.12.40，单线程 ORT 原图比较。独立执行环境见[最终验证摘要](../20261120-m3-referee-independent-final/summary.json)。

## 裁定证据

| 检查 | 实际结果与证据 |
|---|---|
| 来源与图 | 来源包、6 个安装文件、清单和路径负例 PASS；原图 7,996 节点、1,077 initializer。EXTENDED 图 3,786 节点；独立从两个 ONNX protobuf 重算确认 1,508 个字段完全相同、2,254 个有共享输出锚点、24 个 `UNRESOLVED`。[最终图清单](../20261120-m3-graph-final/operator_inventory.json)和[独立复核](../20261120-m3-referee-independent-final/summary.json)均保留此分类。融合内部 lineage 未证明。 |
| 真实流式输入 | `0.wav` 以 100 ms 提交，经真实 sherpa Fbank 形成 `float32[1,77,80]` 窗口，64 帧步进；0.66 s 合成零尾补后 9 个图调用，无尾补 8 个。74 个状态独立续接，每步 `processed_lens` 增加 32，ORT CTC token 与 sherpa 一致。[完整 trace](../20261120-m3-referee-trace-final/trace_stream.json)。 |
| 中间节点 | 首个真实 Fbank 窗口先探测 DQL 的 `uint8[1,32,2432]`、`float32[]` scale、`uint8[]` zero point 和 MMI 的 `int32[1,32,192]`，然后给临时图添加有实际 rank 的 ValueInfo，经 ONNX checker 完整检查后保存。原模型未改写。全部 29 个边界场景图调用中，原图与插桩图各自续接状态，逐位比较 75 个原输出，共 2,175 个张量；独立验证重新回放 116 个中间张量样本。[节点样本](../20261120-m3-referee-trace-final/node_samples.json)、[插桩图](../20261120-m3-referee-trace-final/raw/instrumented_original_graph.onnx)、[独立回放](../20261120-m3-referee-independent-final/raw/stream_trace_artifact_replay.json)。 |
| 边界与恢复 | 0.2 s 短输入无尾补 0 次、补尾后 1 次；2 s 静音加尾补 3 次且无 token；模拟上游缺口后丢弃已运行 2 块的旧流，建新流，对 3 个窗口的输入、75 原输出和 4 中间输出逐位匹配独立干净流。8 项 `trace_checks` 全为 true。 |
| 独立验证与失败检测 | [最终独立 run](../20261120-m3-referee-independent-final/summary.json) 退出码 0，来源、原图、EXTENDED 图、ORT 状态、真实 WAV、trace 回放共 8 阶段 PASS。同时篡改两个 trace JSON 副本中的首块 DQL 样本 SHA，独立 ORT 重算仍定位错误，退出码 1；[负例摘要](negative_tamper_both_summary.json)。实现方另验证过短裁剪音频未覆盖 gap 时退出码 2、保留 FAIL JSON。 |

正式复跑从项目根目录执行。以下两个命令退出码均为 **0**。

```powershell
$py = 'build/host/m3_pc_venv/Scripts/python.exe'
$model = 'model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01'
& $py -X utf8 scripts/model_preparation/trace_stream.py --audio "$model/test_wavs/0.wav" --output-dir reports/P1-002/20261120-m3-referee-trace-final
& $py -X utf8 scripts/verification/run_m3_model_verification.py --model-dir $model --archive build/host/m3_source_bootstrap/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01.tar.bz2 --manifest model/metadata/model_source_manifest.json --audio "$model/test_wavs/0.wav" --inspect-dir reports/P1-002/20261120-m3-graph-final --trace-dir reports/P1-002/20261120-m3-referee-trace-final --report-dir reports/P1-002/20261120-m3-referee-independent-final
```

上述路径是本轮已完成的 run；再次执行需另选全新输出目录，脚本拒绝覆盖。两名子 Agent 分别维护 `trace_stream.py` 与独立验证器。AGENTS.md 指定的 `gpt-6-luna/max` 不在本轮可选模型列表，创建任务时明确回退 `gpt-6.2-sol/high`，两次请求均被工具接受；本裁判另用新 run 独立复跑。

主任务另用带源清单文件 SHA-256 的最终图清单和新 trace 执行独立验收。8 阶段均通过，退出码 0。图工具在指定源清单缺失时返回 2。[主任务验收](../20261120-m3-root-acceptance/summary.json) · [最终图清单](../20261120-m3-graph-final/operator_inventory.json) · [最终 trace](../20261120-m3-root-trace-final/trace_stream.json) · [原模型 PC 与 M2 桥接](../20261120-pc-baseline/summary.md)

## 验收边界

这份 PASS 覆盖主机原图、状态与代表 DQL/MMI 节点；24 个优化节点的具体来源与融合内部 lineage 仍未证明。部署算术/量化合同、全路径有限 shape 白名单、改图 CPU Reference/PL 等价、ARM32 热点与目标机资源和性能均未在本轮验证，不据此发布 deployable 包或关闭 G0。
