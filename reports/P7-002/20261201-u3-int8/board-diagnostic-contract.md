# U3 BTT17 独立板级诊断合同

架构评审冻结于 RTL 7dd9a19，100 MHz OOC 证据 7b756b9，计划 v2.0 55d0b34 和实现祖先 T5 53c3208。目标为板级可执行诊断。候选 deployable=false。

- 固定一组 OUT M0 的 N0/N16，组选择 0x80000000，真实 T5 FILL→HIT，TX 116,752 B、RX 2,048 B。ABI 0x80000003、BUILD 0xF6060001、CONFIG 0xF6060301。原 T5 生产 UAPI/ABI 仍按公共规格 M00-IF-009/M00-TM-003 的每 work packet 与三方完成规则。
- 外层保留原组 HOST_TAG。两个叶 tag 分别等于组 tag 与组 tag XOR 0x80000000。下一叶启动需前一叶响应、实收/实发长度、owner retire 及静止都确认。每组结果仍为 tile-major。仅组末的外部 TLAST 对 DMA 可见。STOP 按 M00-TM-007 接收并丢弃迟到输入，保持已承诺的输出 beat。外部 fire 与同拍 TKEEP 各有一拍记账流水，阻止其在途时提前终止。
- M5 独占 DMA，Simple 每通道一个 descriptor，S2MM 描述符提交及 issue → M6 START/ACTIVE_TAG 读回 → MM2S 提交及 issue。禁止把未启动组预排入 provider。M6 DONE、DMA 双方向成功及实际长度、tag/epoch、逐字节 INT32 独立 Golden 同时通过才能宣布组结果正确。
- 观察错误 IRQ 可以早于排空。故障时保留 buffer，协调 ABORT/域复位，DMA terminate+sync、旧回调/IRQ 排空、M6 !BUSY 终态和计数读回全部确认后 ACK 并允许重试。没有停机证明则 quarantine，禁止释放或复用。首中末错包、背压与取消、迟到输入及读回检查均为板级测试入口。
- 同一 manifest 绑定组表、测试 bitstream/XSA、BTT17 Simple DMA/DT、ARM32 载荷、本机恢复物料。XC7Z020 100 MHz 整机 route/DRC/timing、对齐与 CMA 数据为上板前置门。该诊断不能证明 BTT19 的四组控制、生产整 job 原子发布或完整 ASR 性能。它们仍是后续独立门。

当前主 Agent 占用 COM6 做既有 T5 与 U6 单因素，以及 U1/U2 的软件候选试验。U3 只在独立 worktree 离线准备，板上通过单一 owner 调度。
