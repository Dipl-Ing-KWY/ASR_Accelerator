# Matrix job v1 开发接口已冻结（v1，deployable=false）

仅用于 OUT 和 FFN3；模型、shape 与一次性 Bpanel-v1 权重身份见 [M3 输入清单](../../../reports/P7-001/20261202-v06-00-baseline/manifest.json)。M8 为 INT8 16×16，目标 100 MHz。M5 独占内存租约与提交/回收，M6 独占专属 mover 两方向 CMD/STS，M7 调度局部缓冲。旧 DMAEngine、audio、T5 与 BTT19 继续使用旧 owner。新 DT 必须独立匹配 compatible/build/config；禁止旧 xilinx_dma provider 绑定该 mover。

M5 只接受白名单节点、已注册的同设备 handle 和有效字节区间；按 DMA API 取得设备地址，使用宽整数核对起点、容量、32 位末字节及互斥范围。单 job 在途；动态 A 复制至驱动池，Za 在 [0,255]；B 在模型初始化时验证并只读持有；C 写入私有映射。固定自然对齐 8 B。A 地址为 base+r*K+k，B 为 base+(j*K+k)*16+c，C 为 base+4*(r*192+n)。K 由节点限定为 2432 或 640；仅紧凑 stride。描述符字段包含 profile、node、generation、A/B/C、Za。非零 uint64 generation 与每次提交绑定。用户态只见 handle，设备侧只见解析后的地址。

START 原子锁存；BUSY 期间拒绝修改或再次提交。M6 维护每方向独立的未退休 tag，按配对 status 和真实字节数退休。完成要求所有匹配状态成功、M8 结果齐全、写响应退役，再发一次 IRQ。M5 核对 generation、身份、实际长度并同步 C 后一次发布。首错停发，ABORT 后分别证明两方向静止、无挂起写与 IRQ 退休，失败进入 OFFLINE 并保留引用及映射。仅复位或孤立状态不能授权释放。

W0 为 AXI DataMover v5.1 Full，HP0 单时钟、32-bit 地址、64-bit stream/MM、固定非零 BTT、INCR、无 DRE；末拍须有正确 TLAST/TKEEP。保守按地址 4 KiB 边界分段。固定 BTT 23、burst 16，本次 Windows 生成实例已确认两方向 CMD72、STS8 与同步 CMD/STS，S2MM IBTT 关闭，两方向 SF 与状态 FIFO 启用。实例模板筛选未见 halt；运行时不得假设该端口存在。实际时钟连线、频率及停写仍待验证。须用 wrapper 与实际仿真核对正常退休、status/tag、abort 时仍在途的写响应及停写。参见 AMD [命令](https://docs.amd.com/r/en-US/pg022_axi_datamover/Command-Interface)、[读停机](https://docs.amd.com/r/en-US/pg022_axi_datamover/MM2S-Soft-Shutdown) 和[写停机](https://docs.amd.com/r/en-US/pg022_axi_datamover/S2MM-Soft-Shutdown)。

开发接口 v1 的数值以 [M3 清单](../../../configs/model_preparation/matrix_job_v1_candidate.json) 与 [提交结构](../../../ps/include/asr_matrix_job_v1.h) 为准。仅独立 BD，GP 控制地址 0x43c40000，窗口 64 KiB，复用独占 matrix profile 的 SPI31 level-high；排斥旧 M6 overlay。两侧均使用 FCLK0 同步时钟。部署时仍须从真实 BD/DT 读回所列身份。

UAPI 32 B，仅 32 位字段，按声明顺序；OUT=1、FFN3=2，Za 高位清零，generation 单调非零；M5 解析 per-open 同设备全缓冲 handle、核对节点/权限/容量并持有引用。提交同步，成功时仅在同步 C 和 IRQ 退休后返回；隔离返回 I/O 错误。分配/装载属 M5 后端，首版不公开 mmap 或原始设备地址。所有 MMIO 字段 32 位 LE，CONTROL 为单动作写脉冲 START=1、ABORT=2、ACK=4，其他值非法。STATUS 互斥 READY=0、BUSY=1、DONE=2、OFFLINE=3。ERROR 首错锁存，0 无错、1 描述符、2 status、3 数据计数/帧、4 取消/超时。NODE 到 ZA 为 shadow，仅 READY 可写，START 锁存，DONE/隔离期间 GEN 读回当前作业。DONE 或 OFFLINE 拉高一次电平 IRQ，ACK 清中断；仅 DONE 可转 READY。隔离无软件复位/恢复入口。身份和诊断寄存器只读，计数按 job 清零，stall 为 valid&&!ready 周期。超过 32 位饱和。未分配偏移保留。

每方向首版一条在途；CMD 以 PG022 固定长度 INCR、EOF=1、DSA/DRR/保留位清零，BTT 为 8 的倍数且单命令不跨页。STS 仅在 keep=1、last=1、tag 匹配、OKAY 且无错时有效。首版任何运行中 ABORT/超时或无法证明完成的错误均永久隔离当前租约。已经置 VALID 的传输遵守 AXIS 保持规则。规格冻结只授权离线实现，不授权部署、自动恢复或资源回收测试跳关。

### 无法证明排空时的最小合同

在途命令可能等不到 AXI 响应。取消仅阻止后续命令；禁止用超时、局部复位、单个成功状态或有限静默窗口解锁映射。不能证明双向退役时置 OFFLINE，保留 DMA backing、映射和 generation，禁止复用、提交与发布。恢复授权需另有覆盖 master、互连和 IRQ 的停机见证；当前没有受验恢复入口。

后续用 M5/M6 定向 mock 或联合 RTL 故意扣留最后 B 或 R，触发取消并注入旧 generation 的迟到 IRQ。断言无 DONE/成功输出、无 unmap/free、无新 START；迟到或重复 IRQ 只能处理其所属 generation。再对正常完成检查两方向已发/退役与所有数据一致，IRQ ACK 与 handler 退出后仅一次回收。独立 IP 脚本不能观察上述上层事件。

### W0 原始矩阵装载接缝（开发 v1）

单 FCLK0 域。M7 在 req_valid/req_ready 边沿授权 M6 读取一段已由 M5 验证的 DMA range，携带 active_generation、A/B 类别、panel 和完整 extent；M7 锁定该上下文直到 committed 或 fault，每次只允许一个请求。先送 32 行 raw A，再送 Bpanel-v1 的 j=0..11。M6 按 4 KiB 页拆 CMD，每次一条，payload_valid/ready 接受 8 B 小端数据，数据按 extent 顺序无 header，命令 TLAST 在 M6 校验。最后数据及所有成功状态接受后的下一阶段给一次 committed。M7 此后方可供数，B 保持到两个 M tile 分别退休。vec_valid/ready 停顿时保持 A/B、q、panel、m、Za 与 generation。最后向量接受后等待独立 tile_retire；调用者不得在最后向量同拍提前退休。cancel 广播至两侧，停止新请求，已置 VALID 的 CMD 保持至接受；fault 或不确定退役进入隔离，局部复位不授权回收。loader done 只表示输入侧所有 tile 已退休，job IRQ 必须另等 C 写回和 M5 完成条件。
