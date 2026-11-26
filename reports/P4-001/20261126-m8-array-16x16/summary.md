# 16×16 GEMM 阵列与双投影性能评估

2026-11-26 · XC7Z020 · `deployable=false`

16×16 保留 256 个输出驻留 PE、K=64 分片和 INT32 累加。候选用 12 行 DSP 乘法及 4 行 LUT 乘法，目标为 192 个 DSP48E1，给器件剩余 28 个 DSP48E1。M8 接口和算术继承原型合同。[候选规格](../../../docs/spec/implementation/M8_16X16_ARRAY_CANDIDATE.md)

## 资源与时序

Vivado 2025.2 对 `xc7z020clg400-2` 做 10 ns 核心 OOC 综合与布局布线。综合使用 12,241 LUT、6,453 FF、192 DSP48E1 和 0 BRAM，建立 WNS 为 +2.602 ns。布线后使用 **11,932 LUT（22.43%）、6,453 FF（6.06%）、192 DSP48E1（87.27%）、0 BRAM**。建立 WNS 为 **+0.281 ns**，保持 WHS 为 **+0.101 ns**，TNS、THS 和布线错误数均为零。最慢建立路径从分片控制寄存器到 DSP 累加使能，数据路径延迟 9.218 ns 中约 72.5% 来自布线。以上覆盖 M8 内部路径，M7、DMA、音频和系统时钟需合并预算。[综合利用率](raw/synthesis/m8_utilization.rpt) · [布线时序](raw/implementation/m8_routed_timing.rpt) · [布线资源](raw/implementation/m8_routed_utilization.rpt)

本机 Vivado 完成报告与 checkpoint 写出后发生退出异常。已用另一进程打开 routed checkpoint 并重算时序、资源和布线状态，指标与原报告一致。[checkpoint 复核](raw/implementation/recheck.log) · [实现清单](physical_manifest.json)

## 功能验证

- XSIM 2025.2 对 `16×16, DSP_ROWS=12` 的真正 RTL 运行完整 OUT 和 FFN3，交替执行全部 48 个真实 tile，再重复首 OUT tile。用原图捕获的激活和零点、冻结权重及独立 INT64 计算的参考结果，逐项匹配 **12,544 个 INT32 输出、1,190 个 K 分片响应**。回放加入输入空拍、结果和响应背压。[全量回放](full_replay_manifest.json)
- 独立 Icarus 检查同一混合映射参数，覆盖 13×11 尾 tile、K=3、结果背压稳定、取消清空和随后 1×1 作业。[边界检查](verification/host16x16-mixed-boundary-r4/result.json)
- 默认映射的 Navigator 板级桥接 RTL 回放通过，并覆盖错包、中止排空和复位后首作业。[V1 回归](v1-regression/manifest.json)

## 双投影性能模型

两个投影均为 M=32、N=192，K 分别为 2,432 和 640，共 18,874,368 MAC。板上双线程 ARM32 的对应两个 CPU 融合节点平均合计 15.667 ms，2× 的投影级预算为 7.833 ms。[逐节点 CPU profile](../../P1-004/20261122-navigator-b1/profile-intra2-summary.json)

| 阵列 | 两投影 work | TX 字节（含 PARAM） | 单包最大 TX / RX | 64-bit MM2S 理想下界，100 MHz | M8 单独计算模型，100 MHz | 理想分阶段时间，100 MHz |
|---|---:|---:|---:|---:|---:|---:|
| 8×8 | 192 | 4,720,128 | 38,920 / 256 B | 5.900 ms | 3.809 ms | 9.771 ms |
| 16×8 | 96 | 3,539,712 | 58,376 / 512 B | 4.425 ms | 2.150 ms | 6.636 ms |
| 16×16 | 48 | 2,359,680 | 77,832 / 1,024 B | 2.950 ms | 1.229 ms | 4.240 ms |

分阶段模型将满速 MM2S、M8、满速 S2MM 三段串行相加，S2MM 为固定 49,152 B，不含软件、DDR 等待、M7 读启动和 M6/DMA 调度。双缓冲可重叠其中部分区间。8×8 串行和双缓冲的 M7/M8 RTL 外推分别是 10.005 和 6.384 ms。[8×8 RTL 对照](../../P4-003/20261125-gemm-overlap-eval/summary.md)

XSIM 连续输入和输出 ready 下，16×16 代表 OUT tile 耗 **4,055 拍**，FFN3 tile 耗 **1,256 拍**，每个 K 分片都包含三拍固定响应背压检查。各按 24 个 tile 外推，M8 合计为 **1.275 ms**。以此替换分阶段模型中的 M8 估算值，得到 **4.286 ms、4.40 GMAC/s、相对 CPU 两投影约 3.66×**。若 CPU、调度等额外计 1.0 ms，估算需约 **429 MB/s** 的有效 MM2S 才能达到投影级 2×。[连续供数仿真](raw/xsim-timing/timing.log) · [模型数据](performance_model.json)

16×16 相对 8×8 将工作项减少 75%，将输入 payload 减半，保留相同结果字节数。相对 16×8，work 再减半，输入减少约三分之一。接入须先处理 OUT 单包超出 16-bit BTT、1,024 B 响应计数宽度、M7 数据供给带宽与 M3 固定表。若采用每 work 单包，需要至少 17-bit BTT；现有 8×8 使用 16-bit BTT 与 9-bit 结果字节数。[当前 DMA 配置](../../P3-001/20261123-navigator-8x8-dma/summary.md)
