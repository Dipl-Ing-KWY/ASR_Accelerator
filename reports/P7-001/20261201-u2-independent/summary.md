# U2 同边界主机构包抽样

基线 53c3208664c4cd798eaae8079f2c6589ed9feb2d，候选 5a2c91813939b79d7fb999b9145ec79c4570bf57。使用同一份冻结 T5 表、真实输入权重和独立 U0a 预期字节。MinGW 6.3 mingw32，Windows QueryPerformanceCounter，基线显式包括原 Custom Op 的完整权重比较。两侧均衡量稳态 PreparedJob 及 packet snapshot 生命周期，各 6 轮交错 A/B，预热 20 次后每轮各取 200 项，动态交替 A 与 Za。两投影首份输出均与同一独立 Golden 字节一致。

| 节点 | 原 p50 | 预分配 slot p50 | 原 p95 | 候选 p95 |
|---|---:|---:|---:|---:|
| OUT | 408.4 µs | 83.1 µs | 632.2 µs | 115.8 µs |
| FFN3 | 27.7 µs | 20.9 µs | 32.8 µs | 31.4 µs |

已消除热路径的 1,278,336 B/Decode 连续模板副本。仍保留完整 M5 用户输入快照及 AXIS 实际 TX。保留槽累计 1,278,336 B，短时并发备用槽、真实 ARM32 RSS/PSS/CMA 和完整 Custom Op 需要分开测量。此主机微基准没有 ORT/mutex/DMA/ASR 墙钟，2.10 ms/Decode 的板级目标待测。

初步原生 chrono 时钟粒度过粗而作废，样本在 raw/coarse-clock。之后仅计 PreparedJob 的粗边界数据在 raw/prepare-only，其基线省略原 Custom Op 的每次权重比较，故未引用。正式复跑用 raw/run.ps1，传入 T5 源 worktree、其 build/t5-product-final 生成物和 U2 t5-byte-02 输入目录。全部原始纳秒样本和输入哈希落在 raw。
