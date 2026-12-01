# INT8 优化推进记录

计划为 GitHub main 55d0b34d2f488c1f41025359708531b45d8c530e，文档 d15d1529ce9067fba5e7e573ad63723e09020a06，版本 2.0。实现基线 53c3208664c4cd798eaae8079f2c6589ed9feb2d。各候选保持 16×16、100 MHz、U8 A/动态 Za、S8 B/Zb=0 和 INT32。

| 任务 | 已核验范围与剩余验收条件 |
|---|---|
| U0a | 固定主机 INT64 判据、模型输入、T5 计划和工具。48 work、18,874,368 MAC、TX 1,278,336 B、RX 49,152 B。 |
| U0b | 48 work RTL 相位独立复算。Navigator ARM32 原图单点 CPU OUT p50 5.808 ms，FFN3 1.542 ms，INT32 全量相同。同改图 CPU_CUSTOM 流式也完成独立 INT64 首样本和全文对照，纯 CPU 分母沿用原图。物理 HP0 并发矩阵待验收。 |
| U1 | 直接扫描板上 15.51→54.17 ms/Decode，已从主分支路径撤回。精确槽候选 b7f59a3 保持全量校验，板上 15.55→9.60 ms/Decode，仍需达到性能门并核对精确槽故障恢复。 |
| U2 | 06db1b7 通过独立真实 ORT 变量 B、T5 包字节及槽恢复验证。板上构包 10.50→5.96 ms/Decode，完整 Custom Op 41.78→35.47 ms/Decode，构包高于 2.10 ms 门。 |
| U3 | 独立 BTT17 原型 7dd9a19 完成 FILL→HIT 组，帧错与取消/恢复仿真通过，116,752 B TX / 2,048 B RX 与 T5 及 INT64 独立对照通过。100 MHz OOC 通过。板级 r2 完全布线但 setup 为 −0.179 ns。修正 R3 WNS +0.233 ns、WHS +0.046 ns。实读 100 MHz 下完成外部 1 START、2 work、三路物理 IRQ 各 1、Golden 与停机复位。BTT19 离线快照 bc0781f 完成四组 48 work 和三项定向异常回放，100 MHz OOC WNS +0.593 ns、WHS +0.179 ns。BTT19 整机、M5/HAL、板上错帧及同 fd 恢复待验收。 |
| U4 | 48 tile 双复用全量 INT32 对照和 688,128 B payload 账本通过。存储叶 RTL 与综合通过。完整组调度、route 与板测待验收。 |
| U5 | 隔离候选 19e664b 覆盖 K=1/63/64/65/4096、尾 tile、取消重试及 T5 全作业。排空 34,560→1,440 拍；原 T5 供数下 M6 窗口持平。 |
| U6 | 隔离候选 5c7dafe 完成 II=1 结果回收，100 MHz 整机时序通过，旧 overlay 下实际 50 MHz，板上 48 work INT32 和三路 IRQ 通过。该轮实板 M6 周期下降 5.57%。实读 100 MHz 重放亦通过 48 work 独立 INT32 对照，422,361→402,294 拍。 |
| U7 | 暂缓扩带宽。待 U3/U4 集成及真实 HP0 并发测量确定瓶颈。 |
| U8 | Navigator 旧 overlay 实际 50 MHz 的单录音 trace-off 原图 CPU 28.093 s、T5 29.165 s、U6 29.171 s，转录事件逐条一致。额外三段录音双序测试中，U1+U2 的六个配对比纯 CPU 多用 0.097–0.637 s。实读 100 MHz 的新双序对照中，原图纯 CPU 中位 28.193 s，最快 PL 配置 U1 精确槽+U2 为 28.594 s，仍未达到净加速门。 |

U0a、U0b、U2、U4、U7、U8 在此 worktree 的任务报告。U1 精确槽、U3、U5、U6 在对应 codex/int8-util 隔离 worktree。U6 原始回传位于 reports/P4-003/20261201-u6-int8/raw/u6-int8-live-01.tgz。生产 UAPI 和已批准白名单未扩展，试验候选 deployable=false。

同启动寄存器复查确认旧 overlay 的实际 FCLK0 为 50 MHz，已更正旧测量的频率标注和按周期换算的时间。R3 U3 使用独立测试 overlay 并回读实际 100 MHz。发布启动时钟问题见 [#20](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/20)。

BTT19 已修复组间偏移和尾拍同拍错误优先级。独立仿真报告位于 codex/int8-u3-btt19-20261202 隔离 worktree 的 reports/P7-002/20261202-u3-btt19-verify/，同快照的 M3 表检查和 100 MHz 综合在 reports/P7-002/20261202-u3-btt19-ooc/。
