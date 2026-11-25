# RTL 验证开发区

[测试计划](../../docs/verification/TEST_PLAN.md) · [需求追踪](../../docs/verification/REQUIREMENTS_TRACEABILITY.md) · [目录总表](../../docs/PROJECT_STRUCTURE.md)

| 目录 | 范围 |
|---|---|
| `common/bfm/` | I²S、AXI-Lite、AXIS 等接口激励与监视组件 |
| `common/scoreboard/` | 基于规格/Golden 的独立 checker 与计分板 |
| `audio/` | M1 接收、CDC、packet、时钟停止、epoch/恢复 |
| `control/` | M6 通道提交、寄存器、START、IRQ、取消与计数 |
| `dataflow/` | M7 byte parser、存储、K 分片、末 beat 背压与 fault |
| `compute/` | M8 数学、位宽、folding、提交与 response |
| `integration/` | M6→M7→M8、音频/DMA 接口模型及联合故障轨迹 |

测试顶层、序列和非侵入断言放在所属验证目录；共享断言放 `common/`。构建 filelist/仿真器入口由真实环境决定，统一调度脚本放 `scripts/verification/`。大型波形、覆盖数据库存 `reports/<task_id>/<run_id>/raw/`，摘要、种子和输入/hash 进入该 run 的 manifest。

测试从公共接口和数值合同推导，不以复制 DUT 内部算法作为唯一 oracle。可以使用明确标为 `synthetic` 且不可部署的 profile，不能将其结果记为真实模型或板测 PASS。当前没有 testbench 或已执行用例。
