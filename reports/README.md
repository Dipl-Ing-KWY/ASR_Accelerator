# 验证证据归档

[测试计划](../docs/verification/TEST_PLAN.md) · [性能口径](../docs/verification/PERFORMANCE_BENCHMARK.md) · [开发计划](../docs/AGENT_DEVELOPMENT_PLAN.md)

未来每次运行使用 `reports/<task_id>/<run_id>/`，例如合法 Task ID 配合唯一时间/配置标识。重跑创建新 run，不覆盖旧结果；当前没有创建虚假的任务报告目录。

| run 内位置 | 用途 |
|---|---|
| `manifest.json` | task/S/requirement/test ID、环境、命令、退出码、输入/源码/profile/tool hash、结果状态及证据路径 |
| `summary.md` | 本次范围、实际结果、差异、未执行内容与下一项依赖 |
| 小型日志/指标表 | 支撑结果重算的关键记录，按需版本化 |
| `raw/` | 大型波形、录音、trace、覆盖库、tensor dump；默认忽略，manifest 保存确切路径、hash 和持久副本位置 |

以上是待实际运行产生的命名约定，不是当前存在的产物。每个证据路径应可解析，日志不能只有“PASS”而缺少命令/输入/退出码。中断/缺依赖写 NOT_RUN 或 BLOCKED，未测指标保持 TBD。摘要与 manifest 不在忽略规则中；原始数据也需按报告保留期保存，不能因被忽略就认为可以删除。

构建数据库属于 `build/`，发布包属于 `artifacts/`，规格审查的设计结论属于 `docs/verification/`。本目录只记录实际执行证据，不把目录搭建计为模型、RTL 或硬件验证。
