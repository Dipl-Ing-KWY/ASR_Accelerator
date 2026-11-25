# P1-004 ARM32 CPU_ONLY 基线

**探索性板测完成。** 2026-11-22 在领航者 XC7Z020 双核 Cortex-A9、1 GiB DDR、PetaLinux 2025.2 上执行。实际加载器、共享库路径、ARMv7/NEON 和板端内存均有原始记录。sherpa-onnx v1.12.40 使用 CPU EP，ORT 1.24.4 顺序执行，inter-op 为 1。固定 Zipformer Small CTC INT8 原模型与 P1-003 一致。基线和 profiling 的四个进程退出码均为 0。[环境](baseline/environment-before.txt) · [加载器](baseline/loader.txt) · [构建与复跑](reproduce.md)

## 离线基线

语料是 P1-002 锁定的 8 条 FLEURS 原始 float32 WAV。每遍 1,683,520 个 16 kHz 单声道样本，共 105.22 秒。每档先预热一遍，再测两遍，依次运行 intra-op 1 和 2。每条使用新 stream，以 100 ms 提交，末尾追加 660 ms 零样本并 finish 一次。计时从首次提交到取得 final 文本，含音频提交、特征、解码和尾处理。WAV 预读、会话初始化及日志分别记录。RTF 分母采用真实输入音频时长。基线期间关闭 ORT profiler。[语料核验](corpus-check.json) · [板端命令](baseline-command.txt) · [逐遍结果](baseline-repeats.json)

| 指标 | intra-op 1 | intra-op 2 |
|---|---:|---:|
| 进程实际线程数 | 1 | 2 |
| 测量音频时长 | 210.44 s | 210.44 s |
| 累计服务时长 | 430.462 s | 296.736 s |
| 加权离线 RTF | 2.0455 | 1.4101 |
| 会话初始化 | 16.110 s | 16.560 s |
| 峰值进程 RSS | 83,708 KiB | 84,508 KiB |
| Decode p50 / p95 | 1,279.69 / 1,280.50 ms | 876.86 / 877.89 ms |
| Decode 数 | 332 | 332 |
| CER | 116 / 602，19.27% | 116 / 602，19.27% |

每档 16 条输出均与 PC 基线逐字节相同，两档解码次数和语料顺序相同。双线程比单线程累计服务时长降低 31.1%，峰值 RSS 增加 800 KiB。本配置的两档离线 RTF 均大于 1。当前样本量和固定运行顺序用于探索。板端快照未提供 CPU 实测频率或温度，板端日历时间未同步。所有服务区间使用 `CLOCK_MONOTONIC`。固定模型 batch=1 的 74 个状态输入共 2,479,624 字节，这是张量有效载荷，运行库分配和缓存开销由进程 RSS 单独体现。[判定与原始记录索引](baseline-summary.json) · [单线程 JSONL](baseline/intra1.jsonl) · [双线程 JSONL](baseline/intra2.jsonl) · [状态张量载荷](stream-state-payload.json)

## ORT 节点

单独使用随包 `0.wav`（5.6115 秒）执行 profiling。两档均解码 9 次，CPU EP 各产生 3,786 个优化图节点的 34,074 次 kernel 调用。累计 kernel 事件耗时分别为 12.917 s 和 10.657 s，此处的比例以各档 kernel 事件累计时间为分母。[原始 trace 压缩包](profile.tar.gz) · [逐节点 intra-op 1](profile-intra1-summary.json) · [逐节点 intra-op 2](profile-intra2-summary.json)

| 算子类型 | 调用数每档 | intra-op 1 累计 | intra-op 2 累计 |
|---|---:|---:|---:|
| Conv | 486 | 3.763 s | 1.985 s |
| DynamicQuantizeMatMul | 1,638 | 3.035 s | 2.197 s |
| Log | 576 | 1.180 s | 0.830 s |

双线程下按算子类型聚合，`DynamicQuantizeMatMul` 和 `Conv` 合计占 kernel 事件累计时间约 39.2%。按单个节点排序，双线程下最耗时的四个节点均为 Conv。P1-005 可使用逐节点名称、shape 与调用数，对比矩阵和卷积候选的搬运与封装成本。[热点和输入 shape](profile-hotspots.json)

## 证据与范围

覆盖 M4.S02、M4.S04 的 CPU 流回放子项、T-RUNTIME-02 与 T-PERF-01 探索性 B1、BENCH-001/005/006。板上文件经 COM3 双向 SHA-256 核验。模块负责人独立重编 runner，哈希与板上版本一致。验证器复跑主机正负例并对实际板端 JSONL、CPU provider 和两档 ORT trace 逐项核查。配置阈值、队列/RESET、PL 搬运和正式配对性能按后续任务验证。[runner ELF 证据](arm-source-binary.sha256) · [验收夹具](checker-fixtures.log) · [上传记录](uart-upload.log) · [基线读回](baseline-download.log) · [trace 读回](profile-download.log) · [实测部署包](../../../artifacts/deploy/20261122-p1-004/p1-004-overlay.tar.gz)
