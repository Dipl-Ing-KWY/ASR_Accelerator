# 吞吐优化交接

计划版本 v1.0，commit `991af3d7bc8865ea46f7a1d227a4ef09f8a557be`，blob `d16cc80c7d20c565d41d3bc00698d5eaa04b64f8`。实现从计划指定 `f31900ec87253cde0116c096d45abaf54305257a` 分出。原项目工作树未修改。此整合分支包含 T0a、T0b、T3 opt-in 和 T6 设计输入，T1、T2、T4、T5 分别保留隔离分支。

| 任务 | 本轮门 | 分支 |
|---|---|---|
| T0a | PASS，冻结输入、独立 INT64 / 事件判据、周期/字节账本及工具矩阵 | `codex/throughput-20261128T235649Z` |
| T0b | BOARD / PERF BLOCKED，Digilent 枚举但无 FPGA JTAG target | `codex/throughput-20261128T235649Z` |
| T1 | 真实 W4 四样本仿真 PASS。4×8 route FAIL，160 MHz WNS −0.971 ns | `codex/throughput-t1-20261128T235649Z` |
| T2 | 24 位累加证明、24/32 真实 W4 与定向仿真、综合 PASS。物理 A/B 证据单列 | `codex/throughput-t2-20261128T235649Z` |
| T3 | 主机、RTL 和 feeder 综合退出门 PASS。稳态 438,816→330,624 拍 | `codex/throughput-t3-20261128T235649Z` |
| T4 | 独立 compact W4 oracle PASS，24 work，TX 1,179,840 B。配置与集成门另见任务包 | `codex/throughput-t4-20261128T235649Z` |
| T5 | 独立 panel 参考 PASS，48 work、44 hit，TX 1,278,336 B。架构合同与物理实现另见任务包 | `codex/throughput-t5-20261128T235649Z` |
| T6 | Simple DMA 范围与多 BD 分组候选说明已记录，provider SG 实验与集成未运行 | `codex/throughput-20261128T235649Z` |
| T7 | 暂排在 T4/T5 后。当前记录 6,144 个输出 beat，T3 稳态仍有明显输入开销。用分阶段计数复评 |
| T8 | 完整系统 route、板级配对、W4 CER 和发布门未完成 |

T3 唯一共享数据路径改动已经以默认关闭的候选进入隔离整合分支。T4/T5 对 M7 共享文件按单一写入者顺序推进。W4 硬件候选均为 `deployable=false`。JTAG 使用原配置只读探测，未下载或改变板上镜像。GitHub #17、#18 留开，未执行远端写入。

[T0a](summary.md) · [T0b](../../P7-001/20261129-throughput-t0b-20261128T235649Z/summary.md) · [T3](../../P4-003/20261129-throughput-t3-20261128T235649Z/summary.md) · [T6](../../P4-003/20261129-throughput-t6-20261128T235649Z/task.md)
