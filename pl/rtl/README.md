# RTL 层次

[逐文件归属](../../docs/PROJECT_STRUCTURE.md) · [公共通道和生成类型](../../docs/spec/implementation/00_IMPLEMENTATION_INDEX.md)

| 目录 | 内容 | 未来模块集成入口 |
|---|---|---|
| `audio/` | M1 I²S、CDC、period packet、生命周期和快照 | `audio_capture_top.sv` |
| `control/` | M6 AXI-Lite、配置/work 校验、FSM、IRQ 与计数 | `accelerator_control_top.sv` |
| `dataflow/` | M7 packet、Tile RAM、操作数、结果、输出和故障屏障 | `dataflow_top.sv` |
| `compute/` | M8 上下文、操作数锁存、折叠调度、MAC、finalize 和 response | `compute_engine_top.sv` |
| `common/` | M3 生成的 `asr_contract_pkg.sv`、work ROM 源/初始化数据及真正共享的原语 | 由集成任务登记，不复制模块 FSM |
| `top/` | 全 PL 自定义逻辑连接与板级包装；实际顶层名在 P4 集成时登记 | 尚未创建 |

模块顶层只承担清晰的连线、参数和接口适配；功能状态归对应叶子。板级 IP 连接归 `pl/bd/`。M6/M7/M8 的计算域与音频跨域边界按规格实现，不能靠目录位置推定所有模块同钟。

生成 package 与 ROM 是受控快照，记录 generator/profile/hash，并随 PS 头和测试常量一起更新；临时生成候选文件留在构建工作区，验证一致后发布。当前目录只有说明与占位，没有 RTL。
