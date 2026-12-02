# T5 W8 A panel 复用与 Navigator 集成

计划固定为 `991af3d7bc8865ea46f7a1d227a4ef09f8a557be` §10，T5 合同冻结于 `20590b2`。实板 RTL 快照为 `f6a95ba`，ARM32 源码快照以 [构建身份](raw/arm-build-identity.json) 为准。候选 FPGA profile 为 `0xF6051000`，M6 ABI/BUILD/CONFIG 为 `0x80000002/0xF6050001/0xF6050301`，固定 100 MHz AXIS/M6 与 17-bit Simple DMA。该实验 profile 标记 `deployable=false`。

## 目标和判据

- 以此前上板的 T3 16×16 W8 重叠装载为比较基线。OUT K=2432、FFN3 K=640 各 24 work。两版各收 49,152 B INT32 输出。
- 每个投影第一和第十三个 work 是 FILL。其余 44 个 work 走 HIT，以真实 DMA 和 M6 数量核对。T5 总 TX 为 1,278,336 B，T3 为 2,359,680 B，少传 1,081,344 B（45.8%）。
- 正式板测对照原冻结独立 INT64 Golden 和逐 work L3 字节用途，检查完整 64 位 generation、提交/完成、硬件长度、保护区和整投影 hash。两版试验完成后恢复进入实验前的 joint/mic 空闲配置。
- PL 完成窗口和三方完成窗口分别由同一投影的 START、PL IRQ 和 DMA 回调的单调时间戳计算。前者仍含 DMA/中断等待，M6 硬件周期保留其独立计数定义。T0b 同条件 Custom Op 和系统指标单独验收。

## 已完成证据

| 项目 | 状态 |
| --- | --- |
| 独立主机判据 | 48 work 的 TX/RX SHA 和两个规范化 INT32 aggregate 与冻结账本一致。[生成记录](raw/firmware-generation.log) |
| T5 联合 RTL、退役和失败边沿 | 继承 [已验证功能快照](../../P4-003/20261129-throughput-t5-20261128T235649Z/summary.md)。稳态 M6 195,696 周期，源/汇背压 244,703 周期 |
| ARM32 | PetaLinux 6.12.40 内核树对诊断和 ioctl executor 的 `W=1` 构建通过。DTBO 与已验收 T3 AXI DMA 描述相同。[Kbuild 输出](raw/arm-kbuild.log) |
| 整机布局布线 | PASS，100 MHz，WNS +0.077 ns，WHS +0.020 ns，TNS/THS 均为 0 |
| 真实板级 A/B、恢复 | PASS，三轮同机同启动 A/B。T5 每轮 48 work 全部通过，三轮均恢复原 joint/mic 空闲配置 |
| HAL/ORT 完整 Custom Op 和 ASR 系统分位 | 待接入生产 pack/HAL 后测量 |

首次跨平台构建发现 Windows CRLF 使固件名匹配失败。生成的头文件统一用 LF。诊断模块随后暴露已有的 executor 计时宏保护缺失，已修正并重编。[初次 Kbuild 失败](raw/arm-kbuild-initial-failure.log)

[复现 RTL 板级构建](raw/build-board.ps1) · [复现 ARM 构建](raw/build-arm.ps1) · [复现板测打包](raw/package-board.ps1)

## 首轮 100 MHz 布线与修复

768dd11 的 35,286 条可布线网络全部完成，WHS +0.051 ns，WNS −0.854 ns，TNS −122.779 ns，534 个 setup 终点违规。最差路径为 active_block_reg[2] 经 M7 空闲描述符校验、reader 和阵列 flush，进入 DSP48E1.CEP。11 级 LUT 的逻辑延迟为 1.534 ns，布线延迟 8.574 ns，阵列 flush 网扇出 4,349。[首轮时序](raw/route-r1/implemented_timing.rpt) · [前 20 路径](raw/route-r1/top-20-setup.rpt)

f6a95ba 将 T5 空闲请求拒绝留在本地 STOP 和 panel 失效路径，移出活动 reader 的停止组合逻辑。在该边沿 FILL 和计算控制器均为空闲，没有可接受的 AXIS、读、tile 或 MAC，仍同一边沿置错并废止缓存。活动源流、错误响应、取消和重置的互锁继续由原活动停止条件控制。Steady 48 work 原样复现 195,696 拍。

原网表的 AggressiveExplore 将 WNS 改善到 −0.053 ns，TNS −0.636 ns，剩 20 个 setup 终点违规。WHS +0.015 ns。这版没有生成合格的烧录镜像。[物理优化后时序](raw/route-r1-physical/implemented_timing.rpt)

首轮还发现同频的 M6 计数及长度比较到 panel 宽 key 寄存器写使能的路径，WNS −0.571 ns，共 23 级，其中 12 个 CARRY4。2820bea 将宽 key 字段放在无效状态下提前锁存。FILL 接收时锁存 G 和几何，合法 PARAM 锁存 Za，匹配退休只发布有效位。HIT 消费的字段、发布和失效边沿保持一致。从 f6a95ba 到 2820bea，联合 RTL 的稳态和背压总周期分别为 195,696 和 244,703。T3 旧路径仍为 330,624 个 request→response 周期。[R2 仿真](raw/rtl-r2-steady/sim.log) · [R3 背压](raw/rtl-r3-stress/sim.log) · [R3 T3 回归](raw/rtl-r3-t3/simulation.log)

## 定版与实板结果

R2 初始布线的 WNS 为 −0.062 ns，剩两个建立违规终点。AggressiveExplore 后 WNS +0.077 ns、WHS +0.020 ns、TNS/THS 0，35,259 条可布线网络全部完成，零路由错误、无未约束内部终点。R2 用 15,130 LUT、11,027 FF、20 RAMB36、4 RAMB18、192 DSP。相同板壳的 T3 为 15,588 LUT、11,709 FF、4 RAMB36、4 RAMB18、192 DSP。实板选择 R2。R3 的宽 key 切分通过 RTL 回放，但本次同频布线 WNS −0.507 ns，剩 90 个 setup 违规终点，最差路径迁移至 seam_fault 到 M6 状态寄存器 CE。当前分支的功能 RTL 已回到 R2。[R2 时序](raw/route-r2-physical/implemented_timing.rpt) · [R2 利用率](raw/route-r2-physical/implemented_utilization.rpt) · [R3 时序](raw/route-r3/implemented_timing.rpt) · [上板镜像及驱动身份](raw/board-package.json)

三轮固定顺序复测以同板、同一 boot UUID、100 MHz 和 BTT17 比较 T3 overlap 与 T5 panel。OUT 和 FFN3 各 24 work。每轮实测 T5 为 4 次 FILL、44 次 HIT。TX 比 T3 少 1,081,344 B（45.8%），两套每轮 RX 各 49,152 B。独立检查逐 work 的 DMA 长度和 TX/RX/M6 三方完成事件，并用冻结 schedule 重建规范 INT32 聚合结果的 SHA-256。四组投影的板上输出、保护区检查和聚合 hash 三轮都通过。原始回传证据包括板上数值检查和 hash，未回传原始 RX 字节。每轮 FINAL_STOP、恢复标记和末次空闲检查均通过。切换 overlay 时出现已知的 Linux OF 释放警告（#10）。[末次恢复](raw/board-postflight.log)

| 轮次 | T3 START→PL IRQ | T5 START→PL IRQ | T3 START→三方齐 | T5 START→三方齐 | T5 M6 硬件 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 01 | 9.869 ms | 7.060 ms | 14.533 ms | 11.120 ms | 310,640 拍 / 3.106 ms |
| 02 | 10.012 ms | 7.480 ms | 14.638 ms | 11.803 ms | 312,094 拍 / 3.121 ms |
| 03 | 9.936 ms | 7.440 ms | 14.637 ms | 11.714 ms | 311,855 拍 / 3.119 ms |
| 中位数 | 9.936 ms | 7.440 ms | 14.637 ms | 11.714 ms | 311,855 拍 / 3.119 ms |

诊断时间为两个投影各 work 对应区间之和。按上表中位数计算，START→PL IRQ 缩短 25.1%，START→三个完成事件齐备缩短 20.0%。实板 M6 硬件窗口三轮皆超过 300,000 拍工程目标。T3 归档诊断驱动没有运行期 M6 周期字段。T5 START 到 TX_ISSUE 跟踪点双投影的累加分别为 2.233、2.263、2.257 ms，其中含驱动调用、日志和时序重叠。下一阶段先拆分常规 M5 executor 中 DMA 描述符的准备、提交与实际启动，保持 S2MM arm → M6 START → MM2S issue 的顺序。T5 的 HAL 仍需支持 FILL/HIT 变长包，ioctl executor 输出继续采用 tile-major，HAL 负责聚合排布。完整 Custom Op 和流式 ASR 按 T0b 的口径另测。

## 证据与复现

- 原始串口回传归档 [01](raw/t5-ab-evidence-01.tgz)、[02](raw/t5-ab-evidence-02.tgz)、[03](raw/t5-ab-evidence-03.tgz)。下载时逐个核对板端 SHA-256。
- 独立检查结果 [01](raw/check-01.json)、[02](raw/check-02.json)、[03](raw/check-03.json)。命令入口为 tests/dma/board/check_t5_navigator_board_pair.py，参数为 campaign-dir、冻结 P1-006 16×16 bundle、T3 kit 与 T5 package。
- R2 复现使用 build-board.ps1 -Output build/t5-board-candidate-r2，然后运行 refine-board.ps1 -Candidate build/t5-board-candidate-r2 -Output build/t5-board-refined-r2。按报告中记录的快照检出源码。
- 实板用 package-board.ps1 -Candidate build/t5-board-refined-r2 -ImplementationRun build/t5-board-refined-r2-run。第 01 轮验证已传固定资源后调用 run-board.ps1 -UsePrestage -ResumeVerifiedStage。第 02、03 轮增加 -Run 2 或 -Run 3，并传入 -AssetRun 1。
