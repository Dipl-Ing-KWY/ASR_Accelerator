# U1 直接缓冲区核验候选

状态：实现候选完成；HOST_TEST=PASS；ARM32_KBUILD=PASS；PERF=NOT_RUN；BOARD=NOT_RUN；DEPLOYABLE=false。

## 身份与依据

- 任务输入基线：dc5dc52e934d5825425d86250ee38384beaf823a；指定执行计划：55d0b34，吞吐优化计划 §5；HEAD 在任务启动后由同工作区其他任务推进到 dad7e37723a365154aa8179d13fd031da2d90903，U1 输入代码 blob 在两个提交上相同（3090c7ce06b483e5692d794f995d5b46c7b5af43）。
- 规格：`docs/spec/05_SHARED_MEMORY_DMA.md` v0.4 与公共接口 M05-TM-001/M05-TM-002；U0a 冻结主机判据见 `reports/P7-001/20261201-u0a-int8/summary.md`；prior M5 TX init/日志试验见 `reports/P7-002/20261129-t5-m5-tx-init/summary.md`。
- 分配类型由源文件 `dma_alloc_coherent()` 可见；读屏障 `dma_rmb()` 在核验前执行。修改仅将 scratch 分块 memcpy→memcmp/memchr_inv 改成直接 span 对比。TX 前 guard、当前 work 输入、TX 尾 guard、RX 前 guard、RX 尾 guard 的五段扫描和边界检查均未删改。Golden、完成/长度检查、异常停机和恢复不变；无 UAPI 或规格修改。

## 实现与成本归因

每个 T5 双投影 Decode 有 24 个 OUT work 与 24 个 FFN3 work。按原分配式，OUT 每 work TX/RX scan spans 为 77,904+49,224 B，FFN3 为 20,560+49,224 B，合计完整扫描 4,725,888 B/Decode。旧路径还将每个待检字节复制到 512 B scratch 并再次从 scratch 比较；候选免去相应 4,725,888 B scratch 写和 4,725,888 B scratch 读，估计核验路径减少 9,451,776 B 内存操作/Decode（按这两段中转流量计算，不含耗时测量）。缓存属性与缓冲实测计时尚未做板上 A/B，因此不报告时间收益，也不宣称达到 15.497→1.55 ms 目标。

## 检查结果

- HOST_TEST：PASS。`tests/dma/u1_verify_scan_test.c` 用独立 host harness 覆盖有效 TX span、TX/RX 前后 guard、512 B 分块边界附近输入字节突变及长度越界。命令和原始输出见 `raw/host-build-command.txt`、`raw/host-build.log`、`raw/host-run.log`。该 harness 检查语义边界；内核候选另由 ARM32 Kbuild 编译。
- ARM32_KBUILD：PASS，Linux 6.12.40+git+v2025.2，ARCH=arm，目标 PetaLinux toolchain，`W=1 modules`。候选 `asr_projection_exec.ko` SHA-256 为 `4a4654e1e7ebf6fd0929759c1ad2e929c2cc3ed2b26996efd51a5d46cc75750d`。原始 Kbuild 输出、命令、输入头 hash 和模块 hash 分别见 `raw/arm32-kbuild.log`、`raw/arm32-build-command.sh`、`raw/arm32-module.sha256`。
- PERF：NOT_RUN。完整 Custom Op/Decode verify-only 配对计时需要目标板和固定镜像，不能由 host harness 推断。
- BOARD：NOT_RUN。未加载模块、未触碰 DMA/寄存器，也未使用串口；独立保护区故障注入/恢复和完整 T5 数值板测仍是启用性能候选前的门。

## 下一步

请独立 reviewer 对本报告绑定的候选提交执行源差异审查。通过后可安排同镜像、quiet console 的诊断 A/B：保持全部五段扫描与现有 guard fault injection，记录每 work `full_buffer_verify_ns` 及整 Decode 时间；随后运行 T-DMA-01/02 相关边界和恢复板测。候选仍标记为 deployable=false。
