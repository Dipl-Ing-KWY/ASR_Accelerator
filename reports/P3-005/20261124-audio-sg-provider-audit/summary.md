# P3-005 Audio SG provider 离线核对

2026-11-24 · **候选 IP 能力 PASS** · 领航者 XC7Z020 · `deployable=false`

Vivado 2025.2 已在 `xc7z020clg400-2` 上实例化只启用 S2MM 的 AXI DMA 7.1。读回 `c_include_sg=1`、`c_include_mm2s=0`、`c_include_s2mm=1`、32-bit AXIS、64-bit S2MM 内存端口、32-bit 地址、16-bit 长度、DRE 和 Micro 模式关闭。IP 出现独立的 `M_AXI_SG`、`M_AXI_S2MM`、对应时钟和 `s2mm_introut`。这是待接线的合成测试候选参数，生产配置由板级证据确定。[Vivado 日志](raw/vivado.log) · [复跑 Tcl](raw/check_audio_sg_ip.tcl)

当前 PetaLinux 内建 `CONFIG_DMA_ENGINE=y` 和 `CONFIG_XILINX_DMA=y`。固定 BSP 的 `xilinx_dma.c` 读取 `S2MM_DMASR.SGIncld` 决定是否进入 SG，`prep_slave_sg` 用映射地址构造段，SG 完成路径可从描述符状态计算 residue。板测须对照 payload、回调和 residue 验证 `4*P` 实际长度及短包拒绝。[固定内核源码清单](raw/provider-sha256.txt) · [DMAEngine API](https://docs.kernel.org/driver-api/dmaengine/client.html) · [AMD PG021 S2MM_STATUS](https://docs.amd.com/r/en-US/pg021_axi_dma/S2MM_STATUS-S2MM-Status)

固定 provider 会将 pending 批次的末段写入 `TAILDESC`，并根据批次大小设置中断合并。SG 的期望是只处理显式挂接的 period。板测需在 period 耗尽时保留一个 CPU lease，检查 payload 不变、没有未授权新完成，归还后才能使用新 sequence 重挂。上游在 DMA 尚未准备时可能仍完成少量 AXIS 握手，判据应使用实际 DDR 写入和停止证据，同时记录背压。[AMD PG021 描述符管理](https://docs.amd.com/r/en-US/pg021_axi_dma/Descriptor-Management) · [AMD PG021 S2MM 接入](https://docs.amd.com/r/en-US/pg021_axi_dma/Typical-System-Interconnect)

同一 provider 的 terminate 路径可能返回 0，即使内部曾报告停止或复位失败。因此目标测试还需读回 SG 通道已停止并同步回调，再释放 payload 和描述符上下文。独立的 HP1 接入、设备树、SG 硬件回调、close、重挂/恢复、实际 MIC 压力均尚待验。[M5.S08 合同](../../../docs/spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s08)
