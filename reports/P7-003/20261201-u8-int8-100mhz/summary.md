# Navigator 实读 100 MHz 对照

源计划为 main 55d0b34 v2.0，T5 实现为 53c3208。使用同一 Navigator 启动、16×16 INT8、Simple DMA BTT17、ARM32 ORT 两线程和 19.115 s PCM。测试 overlay 通过 Linux 时钟框架设置 FCLK0。每次切换 T5/U6 镜像并绑定 DMA provider 后均读得 99,999,999 Hz。每个流程退出后卸载测试 overlay，恢复 T5 idle 及 50 MHz。部署时钟问题见 [#20](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/20)。

## 无 trace 流式性能

同一输入先预热 CPU、T5，再做顺序相反的两轮配对。计时为回放开始至 final 输出。10 个计时进程和 2 个预热进程均通过。各运行完成 30 Decode、31 个相同 partial/final 事件和 305,835 样本。PL 路径三路物理 IRQ 各增加 1,440 次，CPU 没有投影作业。

| 路径 | 两轮中位数 | 相对原图 CPU，每轮 |
|---|---:|---:|
| 原图 CPU | 28.193 s | 基线 |
| T5 | 28.945 s | +0.419 / +1.085 s |
| U2 | 28.770 s | +0.449 / +0.705 s |
| U1 精确槽 + U2 | 28.594 s | +0.208 / +0.593 s |
| U6 | 28.857 s | +0.982 / +0.345 s |

组合的中位数最接近原图 CPU，仍多用 0.401 s。该双序单录音筛选中所有 PL 候选均慢于纯 CPU。U8 净加速门未通过。独立 CPU_CUSTOM 流式对照另见 U0b。本次不包含实麦并发、U3/U4 完整组或全模型 logits/state 多语料验证。

## U6 独立 INT32 回放

同一 100 MHz 频率下，T5 和 U6 每种均通过 OUT 与 FFN3 各 24 个 work。全部 INT32 输出及聚合 SHA 与固定参考相同。每组双投影 TX 1,278,336 B、RX 49,152 B。U6 的 M6 总周期从 T5 的 422,361 降至 402,294，下降 4.75%。逐 work START 到三路完成的累加为 9.474→8.133 ms，包含 PS 启动与完成可见开销。单次作业回放用于局部分项和数值结论。

## 证据

- [配对解析](raw/check_100mhz.py) · [逐运行数据](raw/paired-result.json) · [板端执行器](raw/run-100mhz.sh) · [串口日志](raw/board-console.log)。
- [数值回放解析](raw/check_numeric_100mhz.py) · [逐作业和周期数据](raw/numeric-result.json) · [执行器](raw/run-numeric-100mhz.sh)。
- [完整流式回传](raw/u8-int8-100mhz-01.tgz)，SHA-256 e176d52ba3508f62bc60d970d2b4bdd1049523a3e0c50d0b91cc68f7598af996。
- [独立数值回传](raw/u6-numeric-100mhz-01.tgz)，SHA-256 91dd10bc30316dd56005d32d7490cab21e15fca856297b9c45a229cd568f0cbb。
- [最终闲置复查](raw/final-board-idle.log)。T5 镜像处于 operating，测试模块和 DMA 子设备均已卸载，FCLK0 恢复 50 MHz 分频及闲置门控。
