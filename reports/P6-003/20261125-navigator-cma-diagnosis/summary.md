# P6-003 CMA 差额排查

此前六轮短实麦的功能证据通过。全板 `CmaFree` 由 14,400 KiB 降到 13,964 KiB，差 436 KiB，超过原 64 KiB 门槛。该门槛仍为 **FAIL**。本次在同一板卡、内核和驱动上复现了全板 CMA 差额。最可能的原因是测试把全板 CMA 空闲页的即时差额用作驱动缓冲区泄漏判据。[原始验收](../20261125-navigator-stability/summary.md)

后续修复消除了同一 HP0 会话每笔投影的描述符重复分配，并为短实麦启停新增逐轮 DMA coherent 映射核对。[修复及上板复测](../20261125-navigator-cma-reuse/summary.md)

| 上板对照 | 刷新 per-CPU 统计后的 `CmaFree` | 驱动资源证据 |
|---|---|---|
| 空闲与三轮仅创建、删除 8 MiB tmpfs 文件 | 14,096 KiB 保持不变 | 两个测试模块及设备均未加载 |
| 六轮仅装卸驱动，无实麦和 PL 作业 | 首次从 14,096 降到 13,796 KiB，随后五轮保持 13,796 KiB | 每轮映射由 3 增至 13，再回到相同的 3 条。每轮普通卸载成功 |
| 短实麦与 HYBRID，第 1 轮 | 13,796 → 13,796 → 14,000 KiB，依次为启动前、卸载后、两秒后 | 映射恢复到原 3 条，采集 2 个 period，完成 2 笔 PL 投影和唯一 final |
| 短实麦与 HYBRID，第 2 轮 | 14,016 → 13,164 → 13,592 KiB，稍后读到 13,936 KiB | 映射恢复到原 3 条，采集 2 个 period，完成 2 笔 PL 投影和唯一 final |

逐轮核对了卸载后的映射内容。两次短实麦各处理 2,731 个 16 kHz 样本，HP1 增加 2 次 IRQ，HP0 的 MM2S、S2MM 和 M6 各增加 192 次 IRQ。第二轮卸载后，原始计数与刷新后的读数分别为 13,088 和 13,164 KiB，相差 76 KiB，单次计数延迟已大于门槛。即使刷新统计，卸载后的差额仍随时间变化。[串口采样](raw/board.log) · [全板内存与映射快照](raw/board-evidence.tgz) · [独立功能复核](raw/capture-jobs-verification.json) · [结束板态](raw/final-board.log)

板上内核 `31626ef92ff1` 的 `meminfo_proc_show()` 读取全局 `NR_FREE_CMA_PAGES`。普通可迁移页也可以使用 CMA。驱动释放路径中，`cma_release()` 清理相应分配位图，并通过 `free_contig_range()` 释放页。页可能先放在 per-CPU 空闲列表，回到 buddy 空闲链表时才更新对应 CMA 空闲页计数。这与卸载后计数部分回升相符。板上缺少可用的 CMA 分配位图和跟踪入口，无法量化原差额中每类页的贡献。本次覆盖有限、正常的装卸和采集，故障路径的 DMA 回收和连续录音仍待验。[匹配内核源码摘录](raw/kernel-source.log) · [Linux vmstat 刷新说明](https://docs.kernel.org/6.12/admin-guide/sysctl/vm.html#stat-refresh)

## 另外两类现象

- 首轮读进程暂停未触发。脚本以 `/tmp/…` 匹配进程路径，`/proc/<pid>/exe` 返回 `/var/volatile/tmp/…`。已有修订改用 `pwd -P`，随后真实暂停 2.042 秒验收通过。首次 IRQ 判据也曾将每笔 96 项工作重复乘入。修订后每轮核对 192 次 HP0/M6 IRQ。[首次路径证据](../20261125-navigator-stability/raw/pause/path-diagnosis.log) · [暂停复验](../20261125-navigator-stability/raw/pause02/verification.json) · [IRQ 判据](../../../tests/dma/board/check_p6_003_restart.py)
- 长时间持续实麦受当前试验镜像边界限制。RTL 只允许有限的 224-period 实麦采集模式，Linux 探针使用有限批次和采集期限。76.459 秒记录来自同一 ARM 会话的 PCM 回放。持续采集仍需独立验收。[限长 RTL](../../../pl/rtl/integration/navigator_audio_mic_source.sv) · [采集探针](../../../ps/driver/asr_mic_live_probe.c) · [回放日志](../20261125-navigator-stability/raw/long-verification.json)

## 复现依据

在领航者 ARM32 板上通过项目的 COM3 工具上传并执行 `raw/measure.sh`，退出码 0。脚本复用 P6-002 短实麦 runner，按原计划固定两条 ORT intra-op 线程。板上模块 SHA-256 和启动 ID 见串口记录。下载证据经两端 SHA-256 验证。PCM 留在板上及本机 `build/p6003-cma-diag-01-unpacked/`，报告记录其校验值。宿主执行 `python tests/dma/board/check_p6_002_mic_hybrid.py <capture_dir> --short-only` 两次均通过，另复用 P6-003 的 `verify_jobs` 与 `check_irq` 判据检查两次复测。功能源码、测试判据及原验收报告的结论均无修改。[测量脚本](raw/measure.sh) · [下载校验](raw/download.log)
