# 模型与离线数据

[M3 实现规格](../docs/spec/implementation/03_MODEL_PREPARATION_IMPL.md) · [目录与产物流向](../docs/PROJECT_STRUCTURE.md)

| 目录 | 内容与生命周期 |
|---|---|
| `original/` | 下载后校验并只读保留的模型、tokens 和原始配置；按来源 revision 区分 |
| `prepared/` | 每个候选/已校验版本的改图、pack 和部署模型文件；不覆盖已发布版本 |
| `metadata/` | 可评审的小型 manifest、算子清单、数值/布局/work/profile 和 hash；格式必须符合 M3 合同 |
| `metadata/schemas/` | 以上元数据的版本化 schema，先定义再由生成器/消费者共用 |
| `golden/` | 从真实模型及固定输入生成的 logits、state、Tensor、byte stream，按 run/version 隔离 |

规格中的 `model/metadata/implementation_profile.json` 等名称为联合输入/交接文件，尚未生成；其他模型产物按 M3 的显式 manifest 和 output-dir 定位。每次发布在 manifest 内绑定准确相对路径和内容 hash，不靠一个可变的“latest”目录辨别版本。未完成模型分析的数据继续 TBD，不能用空 JSON 或猜测数值补齐。

`tests/golden/` 保存小型人工构造/合成回归输入与预期值；真实模型大规模 Golden 放这里的 `golden/`。消费端通过 manifest 引用同一份数据，不复制到每个测试目录。

原始/准备后模型和大 Golden 默认忽略版本控制；下载入口、revision、校验值、许可证、生成命令及小型元数据应保留。当前原模型已按 [固定来源](../configs/model_preparation/fixed_source.json) 校验至 `original/`。通过 [模型来源验收](../reports/P1-001/20261118-model-source/summary.md) 和 [实际文件清单](metadata/model_source_manifest.json) 复跑或恢复。
