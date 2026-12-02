# U0b Navigator CPU_CUSTOM 流式对照

测试二进制来自隔离提交 22629bd，ARM32 ELF SHA-256 为 62c502ce51237dcdbe46b0e2da665265e1ed00a36569f3123cf3c929c2866dd5。同一 Linux 启动，FPGA 上无投影 overlay、DMA provider 或 M6 IRQ。原图 CPU 和 CPU_CUSTOM 回放同一 19.115 s PCM。CPU_CUSTOM 保持精确双节点改图，直接在 U8 A/Za 到 INT32 边界进入持久 ORT CPU EP 小图，使用固定 S8 B 和 Zb=0。外层 ORT intra-op 为 2，内层两个小图各自配置 intra-op=2、inter-op=1，内层关闭 spinning。各 session 保有自身线程池。

先离开计时做动态首样本 INT64 对照。两个节点各 6,144 个 INT32 输出逐值通过，两个 ARM 优化图哈希与先前单节点测试完全一致。随后关闭此 oracle，交错运行 CPU 原图与 CPU_CUSTOM 各两次。全部 5 次完成 30 Decode、31 个相同 partial/final 事件和 305,835 样本。

| 顺序 | 原图 CPU | CPU_CUSTOM | 差值 |
|---|---:|---:|---:|
| A | 27.693 s | 28.933 s | +1.239 s |
| B | 27.642 s | 29.535 s | +1.893 s |

首版在输入元数据检查时失败，生命周期错误源于提前释放了 Ort::TypeInfo 持有者。r2 保留两个输入和一个输出的各自持有者，修复后 ARM32 重编和实板复跑通过。早期失败证据保留。端到端净收益仍以原图 CPU 为分母。

- [独立解析](raw/check_cpu_custom_board.py) · [逐运行数据](raw/cpu-custom-board-result.json) · [执行器](raw/run-cpu-custom.sh)
- [成功原始回传](raw/u0b-cpu-custom-live-02.tgz)，SHA-256 382e98ca43adfb46924111a3f86d7b7b0cc68a0b25384bf86823b08268c360f2。
- [首次失败回传](raw/u0b-cpu-custom-live-01.tgz)，SHA-256 ce0f881b8ff10639b655b585647205dfe4be8506da3c8f26810a564cbb4a55b3。
