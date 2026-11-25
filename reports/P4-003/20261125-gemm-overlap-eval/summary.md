# 8×8 GEMM 装载重叠 PPA 对照

2026-11-25 · P1-006 双投影 · `deployable=false`

通过 `m7_projection_work.OVERLAP_LOAD=1` 选择候选。输入解析和计算各自跟踪片号，下一片可以装载到另一逻辑 bank。原 A/B 地址增加页位，物理深度从 A `8×64 bit/行` 和 B `64×64 bit` 增到 A `16×64 bit/行` 和 B `128×64 bit`。V1 串行模式为默认值。工作表、包字节、64 个 MAC 单元和 INT32 输出布局沿用已验收配置。[候选合同](../../../docs/spec/implementation/M7_8X8_OVERLAP_CANDIDATE.md)

## 相同真实输入的 RTL 周期

两种配置使用相同的输入文件和 Golden 文件 SHA-256。源持续供数，正常工作结果 AXIS 在发送时持续 ready。周期计数从送工作请求到消费成功响应，含首片装载、末片归约、结果写入和输出，以及两版相同的五拍 work 响应背压。另以间歇 AXIS ready 重跑候选，检查承诺拍的保持、取消和恢复。

| 工作 | V1 串行周期 | 双缓冲周期 | 周期减少 | 输入与 MAC 同拍 |
|---|---:|---:|---:|---:|
| `/out/MatMul_quant`，K=2,432 | 8,151 | 5,117 | 37.22% | 2,368 |
| `/feed_forward3/out_proj/MatMul_quant`，K=640 | 2,271 | 1,533 | 32.50% | 576 |

两条工作的 128 个 INT32 输出与 P1-006 Golden 逐字一致。两种配置分别接受 4,865 和 1,281 个输入 beat，MAC 向量数分别为 2,432 和 640。单片 K=1、63、64 的对照周期一致。另检查 K=65、4,096、连续工作及错误恢复。V1 的 M6/M7/M8 联合仿真通过。[串行回放](baseline/manifest.json) · [双缓冲回放](overlap-final/manifest.json) · [输出背压回放](overlap-stall-final/manifest.json) · [周期比较](cycle-comparison.json) · [V1 联合仿真](v1-board-bridge/manifest.json)

独立参考模型检查 K=195 的四片顺序、每组 A/B 数据、bank 复用、计算背压、错包及取消和复位。K=192 用例确认双 bank 写满后第三片等待，释放 bank 的响应边沿仍保持背压，随后只接受一次。当错误计算响应与合法输入同拍握手，A/B 写使能均为低，进入 fault 和丢弃状态。[命令](raw/protocol/commands.txt) · [独立验证日志](raw/protocol/simulation.log) · [源与规格校验值](raw/protocol/source_hashes.txt)

## 同约束布线结果

Vivado 2025.2，`xc7z020clg400-2`，10 ns。测量范围为 `m7_projection_work`，包括 M7 供数、M8 计算和结果输出。

| 配置 | 总 LUT | FF | DSP48E1 | RAMB36 / RAMB18 | 建立 WNS | 保持 WHS |
|---|---:|---:|---:|---:|---:|---:|
| V1 串行 | 2,273 | 2,016 | 64 | 1 / 2 | +0.724 ns | +0.063 ns |
| 双缓冲 | 2,314 | 2,042 | 64 | 1 / 2 | +0.668 ns | +0.085 ns |

两版路由错误、TNS 和 THS 均为零。候选增加 41 LUT（1.80%）和 26 FF（1.29%）。B 的两个逻辑 bank 共用一个 RAMB36，A 每行沿用相同数量的分布式 RAM 原语，全核 LUTRAM 占用保持 444 LUT。候选的建立时序余量减少 0.056 ns。OOC 约束覆盖内核时钟，系统接口时序、实际 DDR 吞吐和功耗仍待测。[串行布线](raw/serial/routed_timing.rpt) · [双缓冲布线](raw/overlap-final/routed_timing.rpt) · [实验清单](physical-manifest.json)

本机 Vivado 在完成报表和 DCP 写出后以 `EXCEPTION_ACCESS_VIOLATION` 结束。另一次进程重开两份 routed DCP，重新生成时序、资源与布线报表，数值与原始报表一致。复核进程也在写完报表并记录两个成功标记后出现相同退出异常。[DCP 复核日志](raw/recheck/recheck.log) · [复核脚本](raw/recheck/recheck_projection_routed.tcl)

## 扩展到 16×8 的判断依据

双缓冲后 `/out` 的 5,117 个工作周期中有 4,865 个输入握手，约占周期的 95%。单独增加 MAC 数对相同包布局的收益空间有限。16×8 通过较大的输出 tile 同时增加并行度并减少重复搬运。现有 P4-001 的搬运模型给出双投影 192 → 96 个 work、A/B 原始载荷 4.500 → 3.375 MiB，M8 单模块综合显示 DSP 64 → 128。推进需要独立生成 M3 工作表，支持本地 24 B/拍操作数供给和 512 B 结果 tile，并检查结果地址与字节计数宽度及 Simple DMA 长度上限。[阵列评估](../../P4-001/20261123-m8-array-sizing/summary.md)
