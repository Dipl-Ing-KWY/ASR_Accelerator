# Matrix job v1 开发合同（候选，deployable=false）

仅用于 OUT 和 FFN3；模型、shape 与一次性 Bpanel-v1 权重身份见 [M3 输入清单](../../../reports/P7-001/20261202-v06-00-baseline/manifest.json)。M8 为 INT8 16×16，目标 100 MHz。M5 独占内存租约与提交/回收，M6 独占专属 mover 两方向 CMD/STS，M7 调度局部缓冲。旧 DMAEngine、audio、T5 与 BTT19 继续使用旧 owner。新 DT 必须独立匹配 compatible/build/config；禁止旧 xilinx_dma provider 绑定该 mover。

M5 只接受白名单节点、已注册的同设备 handle 和有效字节区间；按 DMA API 取得设备地址，使用宽整数核对起点、容量、32 位末字节及互斥范围。单 job 在途；动态 A 复制至驱动池，Za 在 [0,255]；B 在模型初始化时验证并只读持有；C 写入私有映射。候选自然对齐 8 B。A 地址为 base+r*K+k，B 为 base+(j*K+k)*16+c，C 为 base+4*(r*192+n)。K 由节点限定为 2432 或 640；仅紧凑 stride。描述符字段包含 profile、node、generation、A/B/C、Za。非零 uint64 generation 与每次提交绑定。用户态只见 handle，设备侧只见解析后的地址。

START 原子锁存；BUSY 期间拒绝修改或再次提交。M6 维护每方向独立的未退休 tag，按配对 status 和真实字节数退休。完成要求所有匹配状态成功、M8 结果齐全、写响应退役，再发一次 IRQ。M5 核对 generation、身份、实际长度并同步 C 后一次发布。首错停发，ABORT 后分别证明两方向静止、无挂起写与 IRQ 退休，失败进入 OFFLINE 并保留引用及映射。仅复位或孤立状态不能授权释放。

候选为 AXI DataMover v5.1 Full，HP0 单时钟、32-bit 地址、64-bit stream/MM、固定非零 BTT、INCR、无 DRE；末拍须有正确 TLAST/TKEEP。保守按地址 4 KiB 边界分段。候选 BTT 23、burst 16，本次 Windows 生成实例已确认两方向 CMD72、STS8 与同步 CMD/STS，S2MM IBTT 关闭，两方向 SF 与状态 FIFO 启用。实例模板筛选未见 halt；运行时不得假设该端口存在。实际时钟连线、频率及停写仍待验证。须用 wrapper 与实际仿真核对正常退休、status/tag、abort 时仍在途的写响应及停写。参见 AMD [命令](https://docs.amd.com/r/en-US/pg022_axi_datamover/Command-Interface)、[读停机](https://docs.amd.com/r/en-US/pg022_axi_datamover/MM2S-Soft-Shutdown) 和[写停机](https://docs.amd.com/r/en-US/pg022_axi_datamover/S2MM-Soft-Shutdown)。

寄存器候选组为 ID/BUILD/CONFIG、descriptor shadow、START/ABORT/ACK、状态/首错、完成 generation、IRQ 与按方向的命令/字节/在途计数、AXIS/M8 周期计数。ABI 号、寄存器偏移、BD 地址/IRQ/DT compatible、build/config 数值待集成分配，禁止用旧 ioctl 启动。生成与核验入口见[V06-01 报告](../../../reports/P7-002/20261202-v06-01-contract/summary.md)。

### 无法证明排空时的最小合同

在途命令可能等不到 AXI 响应。取消仅阻止后续命令；禁止用超时、局部复位、单个成功状态或有限静默窗口解锁映射。不能证明双向退役时置 OFFLINE，保留 DMA backing、映射和 generation，禁止复用、提交与发布。恢复授权需另有覆盖 master、互连和 IRQ 的停机见证；当前没有受验恢复入口。

后续用 M5/M6 定向 mock 或联合 RTL 故意扣留最后 B 或 R，触发取消并注入旧 generation 的迟到 IRQ。断言无 DONE/成功输出、无 unmap/free、无新 START；迟到或重复 IRQ 只能处理其所属 generation。再对正常完成检查两方向已发/退役与所有数据一致，IRQ ACK 与 handler 退出后仅一次回收。独立 IP 脚本不能观察上述上层事件。
