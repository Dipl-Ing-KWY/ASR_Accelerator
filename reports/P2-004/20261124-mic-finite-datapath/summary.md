# P2-004 有限采集数据通路首次验证

有限采集数据通路使用已验证的 I²S 接收器、异步 FIFO 和 AXIS 分包器。Icarus 功能模型和 Vivado 2025.2 的真实 XPM 仿真库分别通过主用例。独立测试从 I²S 输入推导 PCM、计数与 CRC。[功能回归](raw/functional-results.json) · [XPM 仿真](raw/xsim.stdout.log)

覆盖半 slot 启动、精确允许最后样本、拒绝窗口外样本、最后一个 TLAST 的背压、末拍并发 ABORT 和时钟故障、FIFO 溢出以及复位期间无 BCLK。使用功能替身的两项定向测试还覆盖最后一个 FIFO 空位能写入，以及最后样本恰遇满 FIFO 时增加 drop、标记首缺样并禁止健康完成。XPM 主用例观察到真实 FIFO 模型的满边沿与替身不同，两类回归各自使用相应判据。

按板测候选 P=4096、最大 64 个 period、FIFO 深度 512 运行 XC7Z020 独立综合。原型估算使用 1,228 LUT、1,990 FF、1 个 RAMB36 和 1 个 RAMB18，综合后时序 WNS `+5.233 ns`、WHS `+0.157 ns`。Vivado 写出 DCP 后以 Windows `-1073741819` 退出。综合证据已保存。[综合日志](raw/ooc-vivado.log) · [资源](raw/utilization.rpt) · [综合时序](raw/timing.rpt)

CDC 报告发现快照故障位接入目的域控制使能，以及停止和 FIFO 就绪握手的同步器前存在组合逻辑。需修订并复核这些跨域路径，再完成控制接口、Codec 接入和完整实现。当前结果覆盖功能仿真与独立综合，真实 MIC→DDR→WAV 待验。[CDC 细节](raw/cdc.rpt) · [输入与证据哈希](manifest.json)
