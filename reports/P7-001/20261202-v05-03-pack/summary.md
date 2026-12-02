# V05-03 PS 缓存构包筛选

从 `c526b718f12aa8c671750997cce2efaadfa0e0b5` 复用 U2 权重模板和持久槽。将有效 A 直接拷入包内，仅在 K、M 尾块填 Za。筛选后保留现有 U2 生产路径。

独立验收使用冻结的 U0a 输入及字节判据。基线和独立候选的 OUT、FFN3 各 24 个 work 都逐字节匹配。独立候选通过交替 A/Za、槽复用和异常释放恢复，以及 `M=3, K=5, N=3` 的 K/M 双尾块核对。ORT P5-001a 主机运行通过 INT64 对照和变量权重身份检查。BTT19 四组独立字节账本与发布判据通过，属于参考合同验证。两种实验实现分别绑定对应补丁和 SHA-256。[独立命令及退出码](raw/commands-and-status.txt) · [清单](manifest.json)

Windows x64 用同一 LLVM MinGW 22.1.8、同一 T5 OUT 输入和同一构包检查程序，交错运行基线和计时候选。每次先核对完整包、槽独占和地址，再计交替 A/Za 的持久槽重复构包。

| 循环/组 | 配对数 | 基线中位数（ms） | 候选中位数（ms） | 候选耗时变化 |
|---:|---:|---:|---:|---:|
| 2,000 | 7 | 93.403 | 92.061 | −1.4% |
| 8,000 | 6 | 335.994 | 369.489 | +10.0% |
| 16,000 | 5 | 599.211 | 667.006 | +11.3% |

较长两组均回退，构包候选撤回。Windows 结果只用于筛选，真实 ARM32 pack、verify 和完整 Custom Op 统一上板测量。[逐次计时与命令参数](raw/paired-timings.json) · [检查程序](t5_oracle_bench.cc)

复跑时在 `c526b71` 的副本上应用 [计时候选补丁](candidate.patch)，按清单将其源码转为 CRLF 可得到原编译快照。使用 `raw/paired-timings.json` 中的编译参数分别构建基线和候选，执行 `bench FIXTURE_DIR ITERATIONS` 并交错顺序。`FIXTURE_DIR` 按原 U2 工具从冻结输入重建。独立字节、尾块、槽和 ORT 使用 [独立候选补丁](raw/tested-candidate.patch) 的 LF 快照。[独立命令及退出码](raw/commands-and-status.txt)
