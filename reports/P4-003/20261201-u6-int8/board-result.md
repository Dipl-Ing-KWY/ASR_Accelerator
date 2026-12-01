# Navigator INT8 单因素板测

源计划为 main 55d0b34 v2.0，T5 实现基线 53c3208。Navigator XC7Z020、ARM32 Linux 6.12.40-xilinx-g31626ef92ff1、16×16、Simple DMA BTT17。Vivado 实现约束为 100 MHz，同一启动回读证明本轮旧 overlay 的实际 FCLK0 为 50 MHz，全部流式运行统一为 ORT 两线程。初始 PL 未加载；同启动内按 CPU→T5→U6→T5 顺序使用临时载荷。仅从 SD 读取固定模型、token 和运行库。运行程序的临时版本将固定线程参数从 trace 开关中解耦，基线和 U6 使用同一二进制，U2 使用 06db1b7 的 ARM32 r9。八种运行使用相同的 19.114667 s PCM 和原图/既有双投影改图及权重。

## 功能与物理证据

- 八种模式全部完成 30 次 Decode，31 个 partial/final 事件、全部文本和 305,835 样本边界逐条相同。
- T5/U6 每个投影 24 work 的板端 INT32 验证均逐项通过，独立参照固定 16×16 原始 Golden。每 Decode 真实 TX 1,278,336 B、RX 49,152 B。U6 与 T5 的诊断 M6 周期为 310,082→298,551。实际流式各 HYBRID 配置的三路 GIC IRQ 均各增加 1,440 次，CPU 无投影作业。
- 锁定了实际加载的 bitstream、DT、驱动、ORT、模型、PCM 与计时二进制。完成后卸载测试模块，去掉测试 overlay；复查设备已释放，PL 保留最后运行的 T5 镜像并处于闲置。

## 无 trace 端到端配对

| 模式 | 首条非空结果 | 开始到 final | 名义输入结束到 final |
|---|---:|---:|---:|
| 原图 CPU | 1.823 s | 28.093 s | 8.978 s |
| T5 | 1.882 s | 29.165 s | 10.051 s |
| U6 | 1.904 s | 29.171 s | 10.056 s |

U6 的 final 比 T5 慢约 5 ms，单轮样本无法从测量波动中区分。相对原图 CPU，U6 final 多 1.078 s。该候选没有达到 U8 系统净加速门。

## trace-on 归因

| 每 Decode，两节点合计 | T5 | U6 | U1 直接扫描 | U2 槽复用 |
|---|---:|---:|---:|---:|
| M6 窗口（实际 50 MHz） | 4.274 ms | 4.036 ms | 4.274 ms | 4.274 ms |
| 内核 ioctl | 29.776 ms | 28.049 ms | 66.729 ms | 27.922 ms |
| 缓冲验证 | 15.508 ms | 15.478 ms | 54.174 ms | 15.468 ms |
| Custom Op 构包 | 10.499 ms | 10.757 ms | 10.862 ms | 5.964 ms |
| 完整 Custom Op | 41.778 ms | 40.408 ms | 79.208 ms | 35.467 ms |

U6 实板流式 M6 周期 6,410,969→6,053,662，下降 5.57%。U1 直接扫描经板测拒绝，驱动已回到 T5 scratch 路径。U2 有 58 次稳态槽命中，构包下降 43.2%，仍高于 2.10 ms 门。分项有嵌套。不同候选的收益未相加。

ARM32 优化 ORT 单节点的同边界 CPU 测试逐项匹配 INT32。OUT p50/p95 5.808/5.921 ms，FFN3 1.542/1.591 ms，各 100 次稳态样本。保存优化图和原始样本，范围是 U8/S8/Za 输入到 INT32 输出的 CPU 图，尚未通过完整改图 CPU_CUSTOM 流式对照。

## 证据与复跑

- [主机独立核对](raw/live-result.json) · [板端完整原始回传包](raw/u6-int8-live-01.tgz)。回传 SHA-256 0d75a3a97824223a5ea6f561194c5ab1ee5f877ca17751369251208f985cfb34。
- [COM6 运行脚本](raw/run-u6-campaign.ps1) · [板端执行器](raw/run-u6-live.sh) · [独立解析器](raw/check_u6_live.py) · [阶段输出](raw/live-campaign-console.log) · [闲置复查](raw/live-postflight.log)。
- 解析器首次复用了 trace-on 的前端 profiler 计数判据，三个 trace-off 模式缺少该记录，故阶段性报 PARTIAL。最终按无 trace 的 replay 时间和事件水位统计，仍强制相同完整事件、线程配置、驱动身份和 IRQ，原始数据未改动。
- 本报告记录旧 overlay 的 50 MHz 实测。时钟回读证据在 U3 隔离 worktree 的 reports/P7-002/20261201-u3-independent/t5-active-fclk-decoded.log。实麦并发及 U3/U4 集成仍待测。该轮仅单录音，不包含 CPU_CUSTOM。U6 bitstream 仍是 test-only。
