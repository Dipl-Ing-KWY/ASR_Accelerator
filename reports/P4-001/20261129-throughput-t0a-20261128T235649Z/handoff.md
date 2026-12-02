# 吞吐优化交接

计划版本 v1.0，commit `991af3d7bc8865ea46f7a1d227a4ef09f8a557be`，blob `d16cc80c7d20c565d41d3bc00698d5eaa04b64f8`。实现从计划指定 `f31900ec87253cde0116c096d45abaf54305257a` 分出。原项目工作树未修改。此整合分支包含 T0a、T0b、T3 opt-in 和 T6 设计输入，T1、T2、T4、T5 分别保留隔离分支。

| 任务 | 本轮门 | 分支 |
|---|---|---|
| T0a | PASS，冻结输入、独立 INT64 / 事件判据、周期/字节账本及工具矩阵 | `codex/throughput-20261128T235649Z` |
| T0b | BOARD / PERF BLOCKED，Digilent 枚举但无 FPGA JTAG target | `codex/throughput-20261128T235649Z` |
| T1 | 真实 W4 四样本、D3/错误边沿独立验证 PASS。4×8 route FAIL，160 MHz WNS −0.971 ns | `codex/throughput-t1-20261128T235649Z` |
| T2 | 前缀证明、24/32 功能与资源 A/B、160 MHz M8 OOC PASS。WNS +0.015 ns | `codex/throughput-t2-20261128T235649Z` |
| T3 | 主机、RTL 和 feeder 综合退出门 PASS。稳态 438,816→330,624 拍 | `codex/throughput-t3-20261128T235649Z` |
| T4 | 主机、24-work 整数 RTL、M6 以及 OOC 综合通过，TX 1,179,840 B。W4 CER 和部署仍 BLOCKED | `codex/throughput-t4-20261128T235649Z` |
| T5 | 主机、48-work M6/RTL、定向 cache 及 BRAM 映射通过。TX 1,278,336 B，195,696 拍稳态 M6 | `codex/throughput-t5-20261128T235649Z` |
| T6 | Simple DMA 边界、整 job 原子发布和 2/3/4-work 分组主机 oracle 完成。实际 SG provider 能力待证 | `codex/throughput-20261128T235649Z` |
| T7 | 暂排在 T4/T5 后。当前记录 6,144 个输出 beat，T3 稳态仍有明显输入开销。用分阶段计数复评 |
| T8 | 完整系统 route、板级配对、W4 CER 和发布门未完成 |

T3 唯一共享数据路径改动已经以默认关闭的候选进入隔离整合分支。T4/T5 对 M7 共享文件按单一写入者顺序推进。W4 硬件候选均为 `deployable=false`。JTAG 使用原配置只读探测，未下载或改变板上镜像。GitHub #17、#18 留开，未执行远端写入。

[T0a](summary.md) · [T0b](../../P7-001/20261129-throughput-t0b-20261128T235649Z/summary.md) · [T3](../../P4-003/20261129-throughput-t3-20261128T235649Z/summary.md) · [T6](../../P7-002/20261129-throughput-t6-20261128T235649Z/task.md)

后续移交点：T4 保持独立 32 位 W4；T5 保持 W8。T2 与 T4 的组合需重新绑定快照和回归。T4/T5 板端都需要对应的 ARM32 M5/HAL 域、BD/DT 和 profile 绑定，随后执行 T8 系统 route 和 T0b 同条件配对。T6 的真实 provider SG 合同冻结后才进入驱动和 M6 工作分组。T7 在观察结果阶段占比后决定是否启动。
