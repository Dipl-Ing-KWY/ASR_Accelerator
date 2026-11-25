# P1-002 原图与 ORT 优化图复核

**结果** `PASS`，退出码 0。M3.S02 使用 Python 3.11.5、ONNX 1.20.1、ORT 1.23.2 CPU EP，在 Windows x64 下以 `EXTENDED`、单线程导出执行图。M03-IF-002、M03-IF-003 和 T-MODEL-01 关联的模型与来源哈希、工具版本、图优化配置以及节点清单位置见[算子清单](operator_inventory.json)和[优化图清单](ort_optimized_operator_inventory.json)。[复跑命令](../../../README.md#复跑原模型-pc-基线)

原图通过 ONNX checker，IR 7、opset 13，有 7,996 个节点和 1,077 个 initializer。原图包含 200 个 `DynamicQuantizeLinear` 和 218 个 `MatMulInteger`。量化操作的输入来源、参数类型和静态 shape 记录在[张量合同](tensor_contracts.json)。9,548 个张量条目中有 2,839 个仍含未解析或动态 shape，保留原始符号或未知标记。

优化图的 3,786 个节点都在 [对应关系表](raw/ort_node_correspondence.json) 中有状态。1,508 个节点的所比字段完全一致，2,254 个节点与一个或多个原图生产者共享输出张量名，另有 24 个节点无输出锚点。裁判独立校验了两个节点清单和对应关系表的哈希、覆盖、ID 与共享输出。融合所包含的全部原始节点仍待证实。实际执行 dtype/shape 和单线程节点调用来自[PC 节点 profile](../20261120-pc-baseline/summary.md)。

以下命令在项目根目录运行。复跑时指定新的输出目录。

```powershell
$py = 'build/host/m3_pc_venv/Scripts/python.exe'
$model = 'model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01'
& $py -X utf8 scripts/model_preparation/inspect_graph.py --model "$model/model.int8.onnx" `
    --optimization-level EXTENDED --output-dir reports/P1-002/20261120-m3-graph-recheck
```
