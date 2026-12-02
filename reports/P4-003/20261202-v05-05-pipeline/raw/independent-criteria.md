# V05-05 独立验证判据

## 锁定范围

验证对象是主 Agent 提供的 BTT19 U3 baseline 与 U3+U5 单因素仿真快照；两者必须使用相同 fixture、同一组 U0/U3 配置及工具参数，仅 U5 的 `CONTINUOUS_K` 开关不同。记录 baseline/candidate 源文件 SHA-256、生成常量及 fixture 的 SHA-256、工具版本、逐字命令和完整日志。历史 T5/U5/U6 报告仅作预期/比较依据，不作为本快照验收证据。

## 独立功能判据

1. 四个固定 BTT19 group 按序完成；每组回报 DONE、selector/tag 与输入输出字节计数一致。全程应为 48 个 work、73,728 个已接受 K 向量、18,874,368 个 INT8 MAC，以及 12,288 个 INT32 结果（12,288 是总量）。generation 由 TB 在每组启动时写入预期 low/high 值；此 pass 不注入旧 generation、generation 撞车或跨组乱序事件，因此不据此宣称完整 generation 故障覆盖。
2. 四组每个输出 beat 与冻结 Golden 按序逐字匹配：低/高 INT32 打包顺序正确，TKEEP 为 `8'hff`，每组仅末 beat 置 TLAST。group 输入长度/TLAST、TX/RX 字节与固定 fixture 一致。
3. 至少一处结果输出背压；VALID 未握手期间 DATA/KEEP/LAST 稳定。测试中的 bad first TKEEP、pending response 上 post-TLAST extra beat、stalled-output cancel 均应进入预期错误/abort 终态，不能发布未完成结果；已对外承诺的 stalled beat 必须维持到握手。
4. U5 对 M8 的完整 K 累加不能丢/重 MAC、跨 work 污染或提前清零；只有最后有效 K 向量与 reader/队列排空后才允许回收/排空并产生每 work 唯一最终响应。须以可观察握手/计数或对应断言证据证明，不能只由 Golden 最终值推断内部 drain 条件。

## 周期与性能判据

- baseline 和 U5 使用同一 fixture、cycle window 边界及同一计数源；核对忙周期（并与 M6 cycle register 对账）、tile retire、MAC fire/wait、drain 代理计数（`!compute_ready && accepted != committed`）及 AXIS output stall/gap。上述事件计数可能重叠，不相加冒充窗口分区；full load-only/load+MAC/MAC-only/collect/transmit 互斥分区和全套 RX/TX/MAC blocked/starved 统计 deferred。
- 记录每组和聚合窗口的周期差与百分比：`(baseline - candidate) / baseline`。区分 drain 代理变化与 M6 window 净缩短；只有同窗口实际净缩短才记本 fixture 的周期收益。任何差异应由原始 log/counter 可复算。
- 若 U5 功能通过但总周期不降，结论是本装载节奏无可证净收益，保留 opt-in/关闭；不得由历史候选、drain 子计数或叶级指标宣称系统加速。

## 验收状态边界

本项为离线仿真验证。无开发板时板级 DMA/系统性能、100 MHz 实测系统时钟与端到端 CPU 净加速均为 NOT_RUN/DEFERRED；仿真通过不代表 deployable 或正式 release 验收。K=1/63/64/65/4096 全矩阵、随机背压/取消/末组故障、旧 generation/乱序事件与全组合仍按计划登记 backlog，除非本次快照已有实际证据。
