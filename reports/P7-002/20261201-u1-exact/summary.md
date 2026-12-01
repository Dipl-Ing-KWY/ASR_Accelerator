# U1 精确 TX 分配候选

以恢复原有比较行为的 3e75765 为基础。保留 T5 scratch、TX 数据全比较、8 B 前界和 64 B 尾界、RX 完整守卫、snapshot、三方完成及内核发布。用冻结的 T5 OUT 和 FFN3 表为较短 HIT work 各预分配一个精确 coherent TX 槽。较长 FILL 继续使用原槽。每个 work 提交前按已验表的 block/cache_cmd/长度选槽，前工作经三方成功并 ACK 后才推进。错误时不切换下一槽，既有停止与隔离路径继续持有所有分配。仅 T5 profile 生效，通用调用维持原容量。

48 work 账本确认每 Decode 避免扫描原先确实存在的 1,081,344 B 大槽尾 padding。额外请求 coherent 内存 49,312 B，实际 CMA 对齐消耗需实测。输入完整有效 payload 与 guard 继续全检。未调整 UAPI、DMA 作业数量、DDR/PL 发送字节与用户超时。

ARM32 W=1 Kbuild 通过，编译命令、模块身份及对照账本均在 raw。候选等独立复核并用实板对照，deployable=false。
