# W0 输入入口、M7 raw loader 与 M8 单 B bank 基线

从 6e37e09 接手。0085308 记录已验证的 Windows extent 反馈并冻结单请求接缝。M6 对单个 A/B extent 逐 4 KiB 页发读 CMD，区分末拍和状态；M7 接收原始行主序 A 或一次性预布局 B，复用 U4 的 16 行同步 cache。B 每个 panel 写进两片 64-bit half bank 后向两个 M tile 供数，两次退休后才覆盖。完成态必须显式 ACK，下一 generation 重装 A。无 packet header、INT4 或旧 profile 变更。

## 复跑与判据

仓库根：`python scripts/verification/run_matrix_raw_loader.py --sim verilator`（Verilator 5.032、C++ 和 NumPy）；默认 Icarus 为较慢的备选。本次完整 M8 验证使用 Verilator。runner 从真实 V06-00 固件生成 hex，先按原始 A/B 和 Za 独立 INT64 重算并绑定旧 tile Golden。测试把 M6 reader、M7 bank/feeder 和仓库的 INT8 16×16 compute_engine_top 连接起来，使用模型化 CMD/数据/STS 响应。对每个 M8 result 的 tag、row、col 和 INT32 值逐个比较；另由 HOST 对实际发出的 A/B 向量做 INT64 重建。tile 次序为 N→M→K。不同 generation 连续执行，中间无冷复位。集成顶层 matrix_w0_projection_input 可供 BD/控制器例化，测试台负责 M8 tile 握手与退休。

| 节点 | 输入区间请求 | MM2S 命令 | payload B | 有效 K 向量 | 观测周期 | vec_valid 等待 | 核对 INT32 |
|---|---:|---:|---:|---:|---:|---:|---:|
| OUT | 13 | 146 | 544768 | 58368 | 133722 | 26 | 6144 |
| FFN3 | 13 | 48 | 143360 | 15360 | 40342 | 26 | 6144 |

每节点一份 A、12 个 B panel，各自从非页对齐的合法地址开始。第二个 panel 上故意停顿 3 拍并检查向量保持。周期从启动到最后 tile 退休，包含模型读响应、M8 描述符/计算和结果串行退休，无 C DMA 写回。第三个 generation 在读 CMD 反压时取消，已声明的 CMD 保持，随后无新请求、无有效 payload、无完成。两方向真实 DataMover 的历史 288 B 诊断见[同源 extent 账本](../20261202-v06-02-extent/summary.md)，其中 AR=7，AW=5；本表仅为 loader 联合 RTL。

W0 单 job 终态控制叶独立试验：

    iverilog -g2012 -s tb_matrix_w0_job_terminal -o build/v06-w0/terminal.vvp pl/rtl/control/matrix_w0_job_terminal.sv pl/tb/control/tb_matrix_w0_job_terminal.sv
    vvp build/v06-w0/terminal.vvp

一次 START 锁存 generation；忙时再次 START 被忽略。输入退休与私有 C 写回见证均到齐才拉起终态 IRQ；取消后 ACK 仅清 IRQ，迟到退休不能解除 OFFLINE。测试提供 C 见证，真实 C 写回路径、整机 MMIO/物理 IRQ 及 M5 生命周期留待集成。

## 存储与后续

OUT 最大 A 存储为 16×608×8 = 77824 B，B 为 2×2432×8 = 38912 B，单 B bank 总逻辑容量 116736 B。FFN3 使用其中 20480+10240 B。Vivado OOC 入口为 `vivado -mode batch -source scripts/build/synth_matrix_w0_projection_input.tcl -tclargs build/v06-loader-ooc`，需要新输出目录。Windows 独立 OOC 已完成，Vivado 2025.2 build 6299465，699 LUT、290 FF、0 DSP，46 RAMB36 + 2 RAMB18（折合 47，A 32、B 15）。10 ns 下 WNS +0.889 ns、WHS +0.186 ns，无失败端点。未设置 I/O delay 或 HD.CLK_SRC。原始报告由 Windows 端保留，报告哈希与归档身份见 manifest。整机及布线时序、双 B 收益、板上时钟和吞吐仍待验证。

## Windows 实际 IP 输入投影

Vivado 2025.2 build 6299465 与已核验的 DataMover 5.1 Rev.37 XCI，测试台 fcabb37，exit=0、passed=1。两节点合计 688128 B、5402 个读 burst、12288 个 M8 结果匹配。OUT/FFN3 仿真分别耗时 139311/41913 拍。按节点命令、向量、停顿及原始日志哈希见 manifest。此配置覆盖 MM2S 至 M8，未观测 W0 私有 C 写回。
