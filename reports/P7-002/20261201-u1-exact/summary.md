# U1 精确 TX 分配候选

以恢复原有比较行为的 3e75765 为基础。保留 T5 scratch、TX 数据全比较、8 B 前界和 64 B 尾界、RX 完整守卫、snapshot、三方完成及内核发布。用冻结的 T5 OUT 和 FFN3 表为较短 HIT work 各预分配一个精确 coherent TX 槽。较长 FILL 继续使用原槽。每个 work 提交前按已验表的 block/cache_cmd/长度选槽，前工作经三方成功并 ACK 后才推进。错误时不切换下一槽，既有停止与隔离路径继续持有所有分配。仅 T5 profile 生效，通用调用维持原容量。

48 work 账本确认每 Decode 避免扫描原先确实存在的 1,081,344 B 大槽尾 padding。额外请求 coherent 内存 49,312 B，实际 CMA 对齐消耗需实测。输入完整有效 payload 与 guard 继续全检。未调整 UAPI、DMA 作业数量、DDR/PL 发送字节与用户超时。

ARM32 W=1 Kbuild 通过，编译命令、模块身份及对照账本均在 raw。候选等独立复核并用实板对照，deployable=false。

## Navigator 配对

Sol high 技术裁定允许受控 smoke。复核了精确槽选择、全量 payload 与实际 guard 的覆盖，以及同步、ACK 和隔离对五个槽生命周期的保护。原始 T5 与候选 b7f59a3 同一启动、同一按 100 MHz 实现的 T5 16×16 R2 bitstream、BTT17 和固定双投影模型。此轮旧 overlay 的实际 FCLK0 为 50 MHz，已在同一启动回读确认。候选模块 SHA-256 为 f01bf0a91c139577f4d2229292cc5324bf1aa17e772e7bb374d5a52bed427d7e。

两次 trace-on 运行均完成 30 次 Decode、31 个与纯 CPU 逐条一致的输出事件及 305,835 样本。MM2S、S2MM、M6 三路各 1,440 次物理 IRQ。缓冲验证从 15.554 降至 9.597 ms/Decode，下降 38.3%。完整 Custom Op 从 41.788 降至 33.968 ms/Decode。单次开始到 final 从 28.847 变为 29.045 s，单轮 trace-on 不用于整机净收益裁定。完成后卸载测试模块和 overlay。

该版本保留为隔离候选。90% 性能门未达；精确槽注入故障、同 fd 恢复与数值逐值采集仍待验证。本次仅在相同 T5 数值路径上核对转录事件与物理完成，无独立候选 INT32 输出快照。

- [独立解析结果](raw/board-result.json) · [解析命令](raw/check_u1_exact_board.py) · [板端执行器](raw/run-u1-exact.sh)
- [实板原始回传](raw/u1-exact-live-01.tgz)，SHA-256 cc26369d92aa5f6cc237e242f1154db3c083be17ffb8d5bc65be3265d31fe5d3。
