# 工具与执行入口

[M3 文件表及目录规范](../docs/PROJECT_STRUCTURE.md) · [开发计划](../docs/AGENT_DEVELOPMENT_PLAN.md)

| 目录 | 内容 | 输出位置 |
|---|---|---|
| `model_preparation/` | M3 来源冻结、图/数值分析、改图、work 编译、pack、校验发布 | 显式 `output-dir`；最终进入 `model/` 和部署包 |
| `build/` | host/ARM32/内核/PL 构建与打包的调度入口 | `build/`，核验后进入 `artifacts/` |
| `verification/` | 文档/合同、软件、RTL 和目标机测试的统一调度与结果归档 | `build/tests/` 和 `reports/<task_id>/<run_id>/` |
| `benchmark/` | 基准运行、采样、汇总与统计 | 同一 run 的配置、原始数据和报告 |

模型算法实现位于 `model_preparation/`；测试行为本身位于 `tests/` 或 `pl/tb/`。构建描述放所属源码目录，调度脚本不成为另一份源文件清单/接口参数的权威。

执行入口的环境、工作目录、参数、产物和目标机缺口见 [P0-003 主机复现入口](../reports/P0-003/20261118-p1-host-entrypoints/summary.md)。原模型与真实波形的命令见[项目入口](../README.md#复跑原模型-pc-基线)。
