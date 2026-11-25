# 软件与系统验证开发区

[测试计划](../docs/verification/TEST_PLAN.md) · [需求追踪](../docs/verification/REQUIREMENTS_TRACEABILITY.md) · [目录总表](../docs/PROJECT_STRUCTURE.md)

| 目录 | 范围 |
|---|---|
| `common/` | 测试辅助、数据加载、事件记录及共享 mock；不放产品业务实现 |
| `golden/` | 小型、可版本化的合成输入/预期结果及生成依据 |
| `ps_only/model_preparation/` | M3 来源、schema、数值、work 覆盖、pack/发布校验 |
| `ps_only/preprocessing/` | M2 格式、分段重采样、队列和 epoch 协议 |
| `ps_only/runtime/` | M4 CPU_ONLY 状态、三模式选择、空 EOF、重建/结果发布 |
| `ps_only/custom_op/` | M3/M4 Reference 数学、ORT 注册与 CUSTOM_REF 对照 |
| `audio/` | M1/M2/M5 音频链、period/lease、录音与异常集成 |
| `dma/mock/` | M5 生命周期、回调竞争、联合完成、deadline/恢复的可控模型 |
| `dma/board/` | 真实 provider、Buffer、loopback、取消/恢复及容量验证 |
| `end_to_end/` | 文件/MIC、CPU_ONLY/CUSTOM_REF/HYBRID 的整链比较与长期测试 |

`ps_only` 表示不依赖 PL 计算，既可包含 host 也可包含 ARM32 执行；每条结果必须写明环境。`audio`、`end_to_end` 同时包含可离线测试的部分和需要板卡的部分，测试注册时显式声明需求，不以目录名猜测。

RTL 仿真放 `pl/tb/`，统一运行入口放 `scripts/verification/`。沿用既有 test ID，多个场景作为同一用例的子项，不能以新文件名绕过原验收范围。原始输出、录音、波形和报告放 `reports/`，不回写 Golden。当前未实现或执行这些测试。
