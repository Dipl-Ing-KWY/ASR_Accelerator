# U3 Simple DMA 固定组合同草案

计划 55d0b34，T5 源基线 53c3208，U0a 证据 eca2d54。DRAFT，待架构评审。独立 ABI / config ID 和 test-only profile，由 M3 同一张表生成 M6/M5/HAL/验证常量。

## 包与身份

- 首版仅 OUT M0,N0 和 M0,N16，一个 T5 FILL→HIT 组。两个 work 使用同 node/shape/M panel/输入 generation。TX 116,752 B，RX 2,048 B，在 DMA BTT17 内。组内容为原 T5 work payload 的顺序连接，无带内额外头。
- M3 ROM 固定组 ID、block/shape、首 work、数量、各 work 输入/输出长度及组合长度。拒绝未知组、溢出、无 DRE 下地址不对齐和跨 node/shape/M panel。现有 PARAM、K64、T5 数值及缓存键不变。
- 各 DMA 通道一个 descriptor。外部 TKEEP=0xff，TLAST 只在组末的真实握手，内部 work 边界按 ROM 精确长度重建。RX 保持 tile-major。早/迟/缺 TLAST、坏 TKEEP、长度或身份进错误。保持被背压的已承诺 beat。
- M5 独占设备、DMA 地址、对外提交及发布。顺序为 DMA prepare → S2MM issue → 启动 M6 → MM2S issue → 三方完成与实际字节核对 → 私有聚合 → ACK。现板 Xilinx provider 在 IOC/DLY IRQ 中可能自主启动已挂起下一描述符，候选禁止把多个未获 M6 START 的组排入该队列。

## 本地推进、错误和恢复

- START 仅在上一 IRQ 已 ACK、M7 静止、无旧 DMA/结果/RAM 应答、冻结表及请求身份全部匹配时生效。快照 group tag 与 64 位 generation。M6 每个 work 校验本地响应 tag、真实 work RX/TX 和 work 序号，再推进。组中间无外部 DONE 或 ACK，软件不可见部分结果。
- FILL 需完整装载，work 响应已确认，内部无写在途，方可退休供同组 HIT。缓存为 job 私有暂定状态。首版组结束后清除缓存，后续阶段每个 M panel 整体成组。
- 任意周期出现 ABORT 或协议错误时停止接受新 work 和新输出承诺。已有 AXIS valid 在合法握手或与 DMA 协调的复位前保持数据，停止/故障期间 M6 禁止报 DONE。STOPPING 只有在内部读写和握手完成或受控终止后才离开；M5 单独证明 provider 已停止并同步旧回调，复用前确认全部 IRQ 已排空、硬件静止、失败 job 的缓存/RX 失效。无法证明时 quarantine。
- M6/DMA 三方组级成功时结果仍在 job 私有聚合。全部组校验并且没有同步错误后，M5 才可发布整 job。最后组失败、信号、超时或错长度丢弃整个聚合。generation 和 tag 不能替代硬件停止证明。

## 分阶段验收

主机算术下界四个完整 M panel 组，BTT19 容量 524,287 B。每 Decode 4 次 START、每路预计 4 次成功 IRQ，实测尚待。构包/重排按独立 ledger 精确核对。BTT17 双 work 用于固定诊断，证明最小组合包。BTT19 必须独立验证 IP、BD、DT、provider、CMA、地址、实际 RX 长度和恢复。尾组失败、首中尾错误、任意边沿 cancel、迟到 IRQ/RAM、复位及同 fd 重试是发布前验收。

M6 work_sequencer、M7 m7_projection_feed_overlap、m7_projection_work 与 axis_tx_packer 需核对末尾语义。配置和验证需要与 U1/U2 的共享 HAL/M5 文件串行集成。当前无 U3 RTL / ARM32 / PPA / BOARD PASS。

## 拟采用的模块接缝

复用既有 M6 AXI-Lite 和外层 work_sequencer，将一组定义为一个受 ROM 校验的外部响应。新配置中 REG_WORK_ID 选择固定 group，REG_EXPECT_IN_BYTES/OUT_BYTES 为整组长度。内部 group runner 对 M7 发出 T5 work 级描述符，按每个 work 精确输入长度重建内部 TLAST，验证外部 TLAST 和 TKEEP。外部 TKEEP 错误或 TLAST 错位需作为持久 fault 锁存，禁止用内部重建掩盖。输出在 work 中间只掩掉外部 TLAST，同时保留内部帧完成语义。M6 外层控制器继续从真实外部握手独立累计字节。内部 runner 从各 work 的真实事件和响应另行校验，不能将要求值回填为实测值。

内部 work 结束时必须触发本地 T5 panel retire，且等待 owner 清空后才允许下一个 work。内部描述符的 panel_job_last 继续表示原节点最后一 tile。group 末尾使用额外空闲失效周期清掉暂定缓存，避免违反 T5 feeder 依赖坐标的 panel_job_last 合法性检查或将 invalidate 组合反馈到 work_rsp。最终 group rsp 握手之前保证该失效已处理。保留 ABORT 同周期阻止新承诺的通路。

仅用一个 group 级 tag 暂定；评审需确认按子响应串行握手、触发上一 work 静止/退休证明可安全防止误收旧 M7 响应。如需子 tag，冻结映射和可诊断性，保持对外 tag 同一。外部 reset 与 DMA 的在途 AXIS 终止必须协调，独立检查不同阶段迟到事件。现有终端 M6 ERROR poll、DMA terminate/synchronize、readback、ACK 或 quarantine 顺序为恢复基准。
