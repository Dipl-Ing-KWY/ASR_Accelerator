# P3-005 状态流配置问题的实板定位

领航者板在 `AUDSG20261124C1` 执行第一批 Audio SG 时进入 OFFLINE。两条描述符已排队，源接受了 GO，但 Linux IRQ 44（GIC 64）增量为 0，驱动也没有收到 DMAEngine 回调。独立监督发现停止证明未完成，保留了模块和缓冲区引用。[串口记录](raw/target.log) · [隔离后状态](raw/post.log)

只读检查确认源已发送 132 拍，其中两个 64 拍 period 已完整到达 DDR，剩余 4 拍停在 DMA 输入。独立检查逐字匹配两个 period 的 128 个 PCM 样本。两条描述符的 `S2MM_STATUS` 均为 `0x00000000`。停止时 `DMACR.RS=0`，`DMASR.Halted=0`，所以驱动没有取得安全释放所需的停写证明。[DMA/GPIO 读回](raw/mmio.log) · [DDR 状态和 PCM](raw/payload-read.log) · [独立数据检查](raw/payload-check.log)

Vivado 生成的 `hw2` Audio DMA 保留了 `C_SG_INCLUDE_STSCNTRL_STRM=1`，而系统没有提供状态流，生成的实例将 `s_axis_s2mm_sts_tvalid` 固定为 0。AMD PG021 说明，启用状态流时，收到完整的状态包后才会更新 RXEOF 描述符。该配置与板测合同冲突，并解释了 PCM 已写入而描述符未写回、DMA 未停稳的现象。构建脚本已显式关闭状态流及状态包长度，并在 Vivado 生成前后检查有效设置和 VHDL generic。[生成配置摘录](raw/ip-settings.log) · [AMD PG021](https://docs.amd.com/r/en-US/pg021_axi_dma/AXI-Status-Stream)

本次保留失败证据，用正常系统重启清理隔离现场。重新运行使用新 bitstream 和新 run ID。[构建与证据哈希](manifest.json)
