# M1 — Audio Capture Specification

> v0.4 · 2026-11-15 · ES8388 / PL 音频采集 · 板卡原理图、例程、XDC 与实测尚待核对

导航：[总体设计](../OVERALL_DESIGN.md) · [接口契约](00_INTERFACE_CONTRACT.md) · [M2](02_AUDIO_PREPROCESSING.md) · [M5](05_SHARED_MEMORY_DMA.md) · [测试计划](../verification/TEST_PLAN.md)

## 工程阅读入口（统一质量结构）

| 质量项 | 本模块的明确答案 / 权威位置 |
|---|---|
| Overview & Scope | M1输出PCM；不分配DMA、不做ASR；原第1节保留 |
| Dependencies & Architecture | ES8388/板级配置→M1→M5→M2；公共AudioControl；内部 6项：profile、I²S、CDC、packet、lifecycle、snapshot |
| Interface Specification | [公共类型/端口/API](00_INTERFACE_CONTRACT.md)是权威，本文既有接口/格式章节细化本模块 |
| Functional Requirements | 正文M01-FR/IF/TM/NUM/ERR编号；旧编号只作兼容别名 |
| Timing & Concurrency | 正文v0.2行为章节的FSM/事件；本次补充关闭边界分歧 |
| Memory & Dataflow | 正文布局/生命周期及[子模块实现](implementation/01_AUDIO_CAPTURE_IMPL.md)的角色/容量表 |
| Configuration & Parameters | 本文末配置状态表；状态与运行时可变性分开 |
| Performance & Resource | 原预算章节及实现指标；F为期望、D为公式、M为待测，不填假结果 |
| Verification & Acceptance | [逐项追踪](../verification/REQUIREMENTS_TRACEABILITY.md)与[测试执行合同](../verification/TEST_PLAN.md)；NOT_RUN |
| Open Issues & Risks | P2-001/002/004；资料/XDC、时钟测量、MIC WAV、CDC/溢出；影响M2/M5；[TBD登记](../decisions/ARCHITECTURE_DECISIONS.md)不因本次修订关闭 |

## 1. 目标与职责

M1 提供带有连续性信息的单声道 PCM，覆盖 Codec 配置、I²S 接收、声道选择、异步 FIFO、AXIS period 成帧、溢出检测。复用正点原子音频例程时必须核对 MIC 路由，不能将 Line-in 环回成功等同于 MIC 采集成功。

M1 不分配 Linux DMA 内存，不进行重采样/Fbank，不处理 ASR 状态。M5 负责 Audio DMA 和 DDR ring；M2 负责将采样转为模型所需输入。

## 2. 结构与依赖

```text
控制：板级启动/驱动 → ES8388 I²C 配置（控制器位置待核对）
数据：MIC → ES8388 ADC → I²S RX → 单声道选择/符号扩展
     → Async FIFO → Period packetizer → Audio AXI DMA S2MM → DDR
状态：采样计数/overflow/epoch → 状态快照 → M5/M2
```

<a id="m01-if-001"></a>
**M01-IF-001**（兼容别名 `M1-001`）：启动前必须提交板级核对表：板卡 revision、MIC 接线、ADC 通道、I²C 地址及地址格式、I²C 控制器归属、MCLK/BCLK/LRCK 方向、I²S 采样边沿和 XDC pin/IOSTANDARD。原文中的 7-bit `0x10` 是继承资料，尚未由本次原理图/设备响应验证，不直接生成寄存器脚本。

## 3. 接口与格式

对外严格遵循 [M00-IF-002、M00-IF-003、M00-IF-004](00_INTERFACE_CONTRACT.md)：32-bit 单声道 PCM 容器、小端、有效位右对齐并符号扩展、每 P 个成功传输采样一个 TLAST。W/P 为 TBD-03/05，不能使用任意默认值代替冻结参数。

<a id="m01-if-002"></a>
**M01-IF-002**（兼容别名 `M1-002`）：必须区分 I²S 的 slot、有效数据位和 PCM 容器。若采用标准 I²S，相对 LRCK 翻转的数据延迟与接收边沿需依据 Codec 配置和仿真确认；不能将 left-justified 流当 I²S。左右声道选择固定为经板级验证的 MIC 通道，未启用混音时不将双声道交错数据声明为 mono。

<a id="m01-tm-001"></a>
**M01-TM-001**（兼容别名 `M1-003`）：样本计数在采集时钟域按实际采样事件递增，包括因 FIFO 满而未保存的样本。使用握手快照/可靠 CDC 传出多位计数；禁止独立同步每一位后直接拼数。第一版可通过发生 discontinuity 后重新建 epoch 避免伪造缺失样本位置；不能把 DMA IRQ 时间声称为精确 ADC 时间。

## 4. 时钟与复位

| 时钟/复位 | 要求 |
|---|---|
| Codec MCLK、BCLK、LRCK | 主从关系、频率、相位和分频 TBD-03；不得让 PS/PL 与 Codec 同时驱动同一时钟 |
| I²S RX domain | 依照实际输入采样边沿；输入约束/生成时钟随 XDC 交付 |
| AXIS domain | 来自已定义系统时钟，频率 TBD-04；与采样域通过 Async FIFO 连接 |
| reset | 各域同步释放；Codec 时钟稳定/配置完成前不产生有效 PCM；清除残留半样本和半 period |

<a id="m01-tm-002"></a>
**M01-TM-002**（兼容别名 `M1-004`）：启动顺序为时钟稳定 → Codec 配置与可读寄存器核对 → FIFO/packetizer 复位 → M5 准备接收 ring → 允许采集。停止后隔离 AXIS、停止 DMA 并排空/丢弃部分 period，只有完整 period 才进入正常消费队列。

## 5. 数据流与背压

<a id="m01-tm-003"></a>
**M01-TM-003**（兼容别名 `M1-005`）：AXIS stall 期间保持当前样本和 TLAST 不变；packetizer 按握手计数。I²S 不可暂停，FIFO 满时必须锁存 overflow 并统计丢失事件；计数是否能精确量化丢样由实现报告，不确定时明确标为 unknown。

V1 溢出策略：停止向软件发布正常 period，通知 M5 停止/清理受影响 capture epoch，M2/M4 清队列与流状态后再启动新 epoch。已由消费者确认处理的旧数据保留为旧段；尚未消费的旧 epoch 数据全部丢弃，不再由实现自行选择保留边界。不得在完整 WAV 中悄悄拼接有缺口的数据。

FIFO 最小容量依据 `采样率 × 最长可容忍下游停顿 + CDC/调度余量` 估算；停顿上界和余量 TBD-05/09。该估算不能证明 Linux 任意调度延迟下不丢样，必须通过压力测试确认可支持的工作条件。

## 6. 配置和错误行为

静态参数：W、slot 宽度、通道映射、时钟关系、FIFO 深度、AXIS 宽度。运行参数：启动/停止、经过验证的增益配置、P（只允许停机修改）。采样率/位宽变化必须结束旧 epoch，重新通知 M2。

<a id="m01-err-001"></a>
**M01-ERR-001**（兼容别名 `M1-006`）：I²C NACK、时钟缺失、FIFO overflow、帧同步异常分别可诊断；严重错误禁止继续输出伪正常音频。增益默认值 TBD-03；禁止用数字放大掩盖位对齐错误。状态读取需保持首错信息，清错行为必须明确。

## 7. 性能、资源与交付

有效音频流量为 `sample_rate × 4 bytes/s`；实际 HP 总线流量还包含 DMA/仲裁开销。FIFO/BRAM/LUT、采样误差、采集延迟、最大稳定录音时长全部 TBD。音频质量不以“能够识别文字”代替格式与丢样检查。

未来交付：Codec 配置表、复用例程与修改清单、时钟/引脚表、RTL 与约束、可导出 WAV 的采集程序、连续性/错误计数日志、ADC 输入选择验证记录。

## 8. 验证与验收

- **T-AUDIO-01**：已知 I²S 正负极值、符号翻转、左右不同信号、不同 stall；逐样本核对符号/声道/字节与 TLAST。
- **T-AUDIO-02**：板上 MIC 录音与已知测试信号，检查时钟、幅度、削顶、声道、WAV 时长和采样数；规定稳定负载内 overflow/discontinuity 为零。
- **T-AUDIO-03**：故意阻塞 DMA、FIFO 满、停止于半 period、反复重启；错误必须可观测，旧 epoch 不污染新流。

时长、削顶比例、采样率容差及负载条件在 [TBD-03/08/09](../decisions/ARCHITECTURE_DECISIONS.md) 预先冻结；未冻结时测试只能称探索性测试。方法和证据路径见 [TEST_PLAN](../verification/TEST_PLAN.md)。

## 9. v0.2 采样、成帧与启停时序

### 9.1 I²S 串并转换的边沿定义

<a id="m01-tm-004"></a>
**M01-TM-004**（兼容别名 `M1-101`）：板级 profile 明确 `sample_edge`、`channel_level`、`slot_edges`、`msb_delay`、有效位数 W；它们是 TBD-03 的待核对值。以下以所选择 BCLK 采样边沿编号，不擅自固定上升/下降沿、LRCK 极性或主从。

检测到 LRCK 与上一采样值不同的边沿记为 slot 的 e0。MSB 在 e[msb_delay] 采入，其后 W-1 个连续边沿依次采至 LSB；标准 I²S 配置的 msb_delay=1，其他格式只有明确在 profile 支持时才可用。W 位收齐的同一边沿以包含新 LSB 的组合结果形成完整样本，不能输出旧 shift register 少一位的值。

| 事件 | 动作 |
|---|---|
| 启动时位于 slot 中途 | 丢弃不完整 slot，等待下一 LRCK 边界；不能把中间一位当 MSB |
| e0 到 MSB 前 | 只计位，不采为有效数据 |
| e[msb_delay..msb_delay+W-1] | MSB-first 移入 W 位，最后一位完成样本 |
| slot 剩余边沿 | 忽略 padding；不再输出第二个样本 |
| 下一 LRCK 边界早到/晚到且不符冻结 slot 长度 | 锁 FRAME_ERROR；不输出半样本或误认下一通道 |

只有被选 MIC 通道产生 mono 样本。符号扩展为 W 位有符号数右对齐到 32-bit；W=32 时无扩展位。slot 长度必须容纳 delay+W，边界同拍按 profile 的新 slot 定义处理，前一个完整样本只能提交一次。

### 9.2 采样计数与 FIFO

<a id="m01-tm-005"></a>
**M01-TM-005**（兼容别名 `M1-102`）：本 capture_epoch 首个完整被选通道样本的 source_index=0。每次该样本事件索引加 1，无论 FIFO 是否写入成功；sample_index 表示采集位置，不是 AXIS 发送序号。FIFO 满时不覆盖旧样本，丢弃新样本并锁 overflow/首次丢失 index；事件计数饱和而不回绕，精确丢样总数若无法保证则标 unknown。

FIFO 只接受完整样本，不能将多位 PCM 逐位同步。多位计数/错误记录用请求-快照-应答传回 AXI 域：源域锁定一个一致快照，应答经过同步后目标域读取稳定数据，再确认释放；没有 ack 前不得解释变化中的总线。BCLK 停止时快照可能无法应答，主机超时并报时钟故障，不能把旧快照当最新。

### 9.3 Period packetizer

<a id="m01-tm-006"></a>
**M01-TM-006**（兼容别名 `M1-103`）：AXIS 域维护 `p=0..P-1` 表示本 period 已发送样本数。持有寄存器 pending_sample，只有取到 FIFO 的完整样本才置 valid；`TLAST=(p==P-1)`、TKEEP 全 1。p 仅在 AXIS fire 后更新：末样本归零，否则加 1。FIFO 出队与 pending slot 占用必须绑定，不能因 ready=0 连续 pop。

| 边沿 | p(pre) | valid/ready | TLAST | 结果 |
|---|---:|---|---:|---|
| e0 | P-1 | 1/0 | 1 | 保持最后样本、p 不变 |
| e1 | P-1 | 1/1 | 1 | 只发送一次最后样本；post p=0 |
| e2 | 0 | 1/1（有下一样本时） | P=1 时为 1，否则 0 | 开始下一 period |

P=1 合法，每个样本都是完整 packet。W/P/采样率/通道配置只有 STOPPED 且旧 DMA 已终止时可修改；运行期写请求拒绝，不允许半个 period 使用新配置。

### 9.4 采集 FSM 与恢复

<a id="m01-tm-007"></a>
**M01-TM-007**（兼容别名 `M1-104`）：

| 状态 | 接收/输出行为 | 进入下一状态的条件 |
|---|---|---|
| STOPPED | 不产生样本；AXIS valid=0 | 已验证配置与时钟 → CONFIGURING |
| CONFIGURING | 配置 Codec；保持采集禁用 | 配置成功、FIFO 两域 reset 完成、M5 已挂足接收 period → ARMED；失败保持故障 |
| ARMED | 等完整被选通道 slot 边界 | 开始首个完整样本 → RUNNING |
| RUNNING | 收样/成帧，序号连续 | stop 请求 → STOPPING；overflow/时钟/帧错误 → FAULT |
| STOPPING | 停止接收新 slot；pending AXIS 按协议保持/握手；不伪造短包 TLAST | M5 终止/确认接收不再写、完成域清理 → STOPPED |
| FAULT | 锁首错，通知 M5；不再发布正常 period | M5 完成终止和协调 reset，M2/M4 重置确认 → 新 capture_epoch 的 CONFIGURING |

Stop 不是复位：已呈现但 stalled 的 AXIS beat 不能直接撤销。无法排空时由 M5 停 DMA并协调 reset。末个未满 period 作废，报告已收样本数但不作为正常 PcmPeriod；不为“凑齐”补零。正常用户 stop 后 M2 对此前完整 period 做 EOF；故障 stop 则发 discontinuity，不 flush 为正常结尾。

### 9.5 事件竞态与验收

<a id="m01-err-002"></a>
**M01-ERR-002**（兼容别名 `M1-105`）：错误与同拍完整样本/period 完成重叠，错误优先；该 epoch 尚未消费的数据不再发布。跨域故障到达可能滞后，所以消费者必须使用 epoch invalidation 栏栅，不能靠“这个 IRQ 在 overflow IRQ 前到”证明音频无缺口。已经发布的旧 partial 文本只能标为旧段并显式中断，不能撤回为未发生。

T-AUDIO-04 覆盖启动半 slot、LRCK 早晚边界、W 的正负极值、P=1、最后样本 stall、FIFO 满与样本同拍、BCLK 停止快照不应答、stop/overflow 与 period 完成竞争及新 epoch 首样本 index=0。

## 10. v0.3 子模块实现与指标

[M1 子模块实现设计](implementation/01_AUDIO_CAPTURE_IMPL.md) 将本模块拆为 6 个可交接单元（M1.S01～M1.S06），给出源码目标、API/端口、状态与存储所有者、具体算法、实施顺序和逐项验收指标。它收敛首版内部实现选择，不改变本文已定义的边沿、数值和异常合同。

实现时同时读取[联合参数与指标入口](implementation/00_IMPLEMENTATION_INDEX.md)，按同一 profile 生成常量、接口和测试配置。功能硬约束、参数推导值与待实测门槛分别记录。当前合成配置下，音频采集顶层已通过本机仿真和独立综合。板级时钟、Codec 设置和真实录音待验收。[采集验收记录](../../reports/P2-002/20261118-capture-xpm/summary.md)

## 11. 审查补充与配置状态

| 分类 | 状态 / 可变性 | 依据、前置与影响 |
|---|---|---|
| 用户架构与职责 | Fixed；不允许内部实现改变边界 | 公共合同第12节；M1输出PCM；不分配DMA、不做ASR |
| 逻辑API/协议、本文行为 | Proposed Contract；同版本profile内必须兼容 | 先生成共同header/package与负例，TBD-07冻结；不等同于实测通过 |
| 本模块参数 | W/slot/MIC/采样率/P/FIFO/增益：TBD-03/05；48k为Proposed；启动/停止与32bit PCM为本合同约束 | P2-001/002/004；资料/XDC、时钟测量、MIC WAV、CDC/溢出；影响M2/M5 |
| 内部结构/周期 | Proposed参考；选择后绑定profile；不得随运行任意改 | 53个S ID保留；替代代码必须通过同一接口/数值/异常测试 |

### 配置与控制闭合

<a id="m01-if-201"></a>
**M01-IF-201**：采集控制、快照、故障和请求身份采用公共合同 AudioControl，Audio AXIS 不承载隐藏 sample_index/tag。M5 在健康 epoch 依据描述符顺序推导 period index，任何 M1 fault 都使未消费旧 epoch 失效。M1 不提供 DMA 停写证明，也不自行分配 epoch。实际 CSR 地址/Codec 写序列未冻结前，控制适配只可标 Proposed。

<a id="m01-err-201"></a>
**M01-ERR-201**：采样计数/丢失计数不得自然回绕；饱和时置饱和标志、锁首错并使 epoch 无效。BCLK 停止时不能期待 BCLK 域自报超时，M5 在控制/period 等待域独立监测缺失进展；期限来自 TBD-09。SNAPSHOT 超期后取消，迟到响应因 request_id 失效，不阻塞 STOP/reset。fault 清除仅在源停止、DMA隔离、两域FIFO协调reset后，之后新epoch首完整样本从0开始。

验证：T-AUDIO-03/04 注入 BCLK 停止、计数临界值、旧 snapshot 响应与 stop；Golden 为源事件计数和 epoch 状态机。通过条件是无撕裂快照、无未解释回绕、无旧数据发布；真实时钟/音频质量仍需 T-AUDIO-02。
