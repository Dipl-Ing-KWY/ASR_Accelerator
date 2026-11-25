# P3-005 Audio SG 与 HP1 拓扑候选

2026-11-24 · Vivado 2025.2 · XC7Z020 · **BD 校验 PASS** · `deployable=false`

在已通过领航者板测的 M6/加速 DMA BD 副本上添加独立 S2MM SG 实例。Vivado 确认 `M_AXI_SG` 描述符事务和 `M_AXI_S2MM` PCM 写入均通过单独的数据互连接入 `S_AXI_HP1`，两个地址空间均映射 `0x00000000` 起的 1 GiB PS 窗口。加速 DMA 仍使用 HP0。候选 Audio DMA 的 AXI-Lite 窗口为 `0x40410000`，S2MM 中断接 `IRQ_F2P[3]`。对应的 GIC 中断号是 64，设备树 SPI 索引为 32。[拓扑校验](raw/hp1-topology01.log) · [复跑 Tcl](raw/check_audio_hp1_topology.tcl) · [AMD UG585 中断表](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/Shared-Peripheral-Interrupts-SPI)

候选复用已验证的 FCLK0，同时为音频 DMA 和音频数据互连分配独立的 PL 复位输出。音频源的 32-bit AXIS、时钟和复位均导出，下一层会接合成 PCM 源。Vivado 对 32-bit AXIS 向 S2MM 内存端口传播的宽度发出一条告警，保留显式配置的 64-bit S2MM 内存主口。该候选还未完成 RTL 包装、实现时序、运行设备树、板测或复位隔离验证。真实 MIC 路径及生产参数仍按 P2-004 和 P3-006 取证。[导出的 BD Tcl](raw/validated_audio_sg_bd.tcl) · [SG provider 核对](../20261124-audio-sg-provider-audit/summary.md)
