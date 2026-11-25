# M1 子模块实现设计

> v0.2 · 6 个子模块 · [合成配置本机验收与独立综合](../../../reports/P2-002/20261118-capture-xpm/summary.md)

导航：[实现入口](00_IMPLEMENTATION_INDEX.md) · [M1 行为规格](../01_AUDIO_CAPTURE.md) · [M5 实现](05_SHARED_MEMORY_DMA_IMPL.md) · [测试计划](../../verification/TEST_PLAN.md)

本轮源码级接口、XPM/reset 边界和顶层连接采用[音频实施合同](AUDIO_IMPLEMENTATION_HANDOFF.md)。

> **适用状态：Proposed 实现参考。** 公共合同/父规格定义可观察行为；本文的内部结构和空载周期只约束选择该 reference profile 的实现，不是已测性能或生产冻结。不同内部代码须通过相同接口、数值、ownership 和异常测试。参数证据及状态以父规格配置表和公共合同为准。

## 1. 层次与所有者

```text
PS audio_profile_manager ── configuration/start/stop ── capture_lifecycle
ES8388 SD/LRCK/BCLK → i2s_rx → audio_cdc_fifo → pcm_packetizer → Audio DMA
                       └── source counter/fault → capture_status_snapshot → PS
```

`pl/rtl/audio/audio_capture_top.sv` 仅接线。`clk_i2s` 是按 profile 选择采样沿的串行时钟域；`clk_audio` 是 Audio DMA AXIS 域；控制域若不同需边界跨域适配。ES8388、PS、PL 的主从/时钟来源由板级资料确定，不能另造自由运行采样时钟异步采 I²S。

## 2. 子模块交接表

| ID | 源码目标 / 单一职责 | 入口与输出 | 所属任务 / 验收 |
|---|---|---|---|
| M1.S01 | `ps/app/audio/audio_profile_manager.cc`：配置 Codec/板级音频 profile | `configure(profile)`、`start()`、`stop(mode)`；状态/错误 | P2-001；T-AUDIO-01/03 |
| M1.S02 | `pl/rtl/audio/i2s_rx.sv`：串行 slot 到完整单声道样本 | SD/LRCK；sample pulse + signed32 + source_index；framing fault | P2-002；T-AUDIO-01/04 |
| M1.S03 | `pl/rtl/audio/audio_cdc_fifo.sv`：双时钟样本传递 | sample write/full；read valid/ready；reset readiness | P2-002；T-AUDIO-02/04 |
| M1.S04 | `pl/rtl/audio/pcm_packetizer.sv`：P 样本一个 packet | FIFO read；AXIS32/TKEEP/TLAST；fire count | P2-002；T-AUDIO-02/04 |
| M1.S05 | `pl/rtl/audio/capture_lifecycle.sv`：采集启动/停止/故障协调 | cfg/start/stop、DMA armed、domain ready、fault；enable/cancel/status | P2-002/004；T-AUDIO-03/04 |
| M1.S06 | `pl/rtl/audio/capture_status_snapshot.sv`：跨域一致诊断 | snapshot req/ack；source_count、drop_count、first_gap、epoch | P2-002/004；T-AUDIO-04 |

## 3. 具体实现

<a id="m1-s01"></a>
### M1.S01 — 配置管理

固定一个 board profile，包含板 revision、I²C 控制主体、Codec 寄存器操作序列及可读回项、MIC 通道、增益、时钟、slot/W、pin/约束身份。寄存器地址和值须来自匹配的原厂资料，当前 TBD-03。优先复用并固定 BSP 的 Codec 配置路径；不得让用户程序和已有音频驱动同时控制 Codec。

操作串行：停止采集并取得停止证据 → 配置 Codec/时钟 → 读回可验证项 → 配置 PL → M5 预挂音频 periods → 启动。失败反向撤销并保持 STOPPED/FAULT。重复 start/运行中改 profile 拒绝；只返回“配置请求已发出”不能认为 RUNNING。API 调用在线程上下文，不阻塞 Inference Worker。

<a id="m1-s02"></a>
### M1.S02 — I²S 接收器

寄存器为 `last_lrck, slot_edge, bit_count, shift[W-1:0], slot_valid, sample_index`。LRCK 变化边沿记为 e0；profile 的 `msb_delay` 决定第一个数据沿。只在 `[msb_delay, msb_delay+W)` 收集位，末沿用 `{old_shift, new_SD}` 的完整结果符号扩展，不读取尚未更新的移位寄存器。

上电/启动落在半 slot 时等待完整边界；不完整 slot 不发样本。只选择已验证 MIC 通道；padding 不计入有效位。LRCK 提前/延迟与预期 slot 不符时置 framing fault。完整所选采样产生一个 source-domain pulse，即使 FIFO 满也推进 source_index；full 时 drop-new 并记录首缺口，绝不修改历史 FIFO 内容。停止域事件到达后不开始新的完整样本提交；已经锁存的 fault 保持至协调 reset。

FIFO 满事件发生后，在同步采集允许撤销前，S02 继续对完整的选中通道样本计数，并在 FIFO 有空间时保留其真实索引。溢出粘滞标志供 S05/M5 停止并清理受影响 epoch，后续写入仍属于受影响 epoch。源端与软件发布的裁定见[首轮验收](../../../reports/P2-002/20261117-referee-audio/summary.md)。

<a id="m1-s03"></a>
### M1.S03 — CDC FIFO

采用目标 Vivado 支持的双时钟 FIFO primitive/IP 的薄封装，固定版本与 read mode；仿真模型必须与其 read latency 一致。payload 为 `{sample_index, pcm32}`，epoch 由本次捕获上下文管理。选用标准读模式时用 read-request/return-valid 适配为本地 valid/ready；不假设 empty 拉低即有组合读数据。

深度 `D_FIFO` 及指针宽度 TBD-05/06。两个时钟域均 reset ready 后才放行。wr full 只影响接纳，不能背压 ADC；rd stall 必须保持 pending 样本。一次读申请必须预留返回存储，pending+未返回读数不能超过适配器容量。FIFO reset 由 S05 协调，禁止运行中只清一侧指针。

<a id="m1-s04"></a>
### M1.S04 — period packetizer

保存一个 pending 样本及 `p_count`；空槽才取下一 FIFO 数据，数据有效才置 TVALID。`TKEEP=4'b1111`，`TLAST=(p_count==P-1)`；p_count 仅在 AXIS fire 后加一或清零，初版不要求同拍弹出再装入。P=1 与普通情况使用同一逻辑。

输出 fire 后该样本才算交给 DMA。soft stop/fault 不撤销 stalled 外部 beat；不得临时将 TLAST 改为 1 来凑短 period。停止由 M5 终止/隔离通道后协调 reset 清除残留；未满 period 不发布成有效 PcmPeriod。

<a id="m1-s05"></a>
### M1.S05 — 生命周期控制

使用 M01-TM-007 的 FSM，启动许可为 `profile_valid && dma_armed && fifo_domains_ready`；ARMED 等完整所选 slot 才进入 RUNNING。软件 `start()` 的完成点是看到 RUNNING+匹配 epoch，不是写寄存器时。

STOPPING 停新样本，保持外部 pending 协议，等待 M5 stopped/reset 协调；FAULT 立即停止健康 period 发布，先传 discontinuity，再清硬件。overflow 使所有未消费旧 epoch 失效。恢复必须等待 M4 销毁旧流 ACK 和 M5 新 capture_epoch；M1 不自行生成与软件不同的 epoch。

<a id="m1-s06"></a>
### M1.S06 — 一致状态快照

控制域发带序号请求，源域一次锁存整个诊断对象并保持到 ACK；控制域只在同步确认后读取稳定对象。多位 counter 不逐位同步。计数饱和并另置 saturated 标志；first_gap 只首次写入。BCLK 停止时快照可能永远不 ACK，软件按已登记期限报 unavailable，不返回缓存旧值冒充当前结果。

## 4. 指标与验收

| 子模块 | F：明确判据 | D / M：容量、时延与测量 |
|---|---|---|
| M1.S01 | profile 不匹配/读回失败不启动；控制主体唯一 | 配置/启动/停机时间实测 TBD-03/09 |
| M1.S02 | 每完整所选 slot 恰一项；位序/符号完全一致；full 后不覆盖 | 样本率 Fs；FIFO 写数据宽度 `32+index_bits`；framing/drop 计数可追踪 |
| M1.S03 | 无丢重/乱序/非法跨域；复位后旧数据不可见 | 储存位数 `D_FIFO*(32+index_bits)`；空 FIFO 的理想存储时长 `D_FIFO/Fs`，不能当作保证停顿预算 |
| M1.S04 | 每正常 packet 恰 P 次 fire、4P bytes、一次 TLAST | 音频有效带宽 `4*Fs` bytes/s；period 时长 `P/Fs`；CDC/排队延迟另计 |
| M1.S05 | reset/stop/overflow 竞争只有一个 epoch 解释；无伪完整 period | 启动/恢复上界依赖时钟与 provider，TBD-04/09 |
| M1.S06 | 快照字段同一时刻、同一 epoch；首错不覆盖 | 快照 handshake 周期按实际同步器/时钟推导；BCLK 停止无正常上界 |

FIFO 选型用联合压力轨迹：在已声明最坏服务停顿区间，新增样本数不得超过起始 free slots，另留 CDC/在途样本余量。ring 和 FIFO 不能简单相加冒充可用空间，因为部分 period 正由 CPU 持有。正常负载验收要求未报告丢样=0；故障注入允许丢弃但必须可计数、使 epoch 失效。

## 5. 实施顺序

S01 资料/profile 草案 → S02 位序 BFM → S03 CDC/复位 → S04 背压 packet → S05/S06 控制/快照 → 接 M5 SG → MIC WAV 与完整性测试。没有板级 profile 时可用明确标注的合成 slot/W 仿真，不能交付真实引脚或 Codec 配置为已验证。

## 规范需求与验收入口

本模块实现受以下父规格规范性需求约束；内部参考结构不能替代它们：

[M01-ERR-001](../01_AUDIO_CAPTURE.md#m01-err-001)、[M01-ERR-002](../01_AUDIO_CAPTURE.md#m01-err-002)、[M01-ERR-201](../01_AUDIO_CAPTURE.md#m01-err-201)、[M01-IF-001](../01_AUDIO_CAPTURE.md#m01-if-001)、[M01-IF-002](../01_AUDIO_CAPTURE.md#m01-if-002)、[M01-IF-201](../01_AUDIO_CAPTURE.md#m01-if-201)、[M01-TM-001](../01_AUDIO_CAPTURE.md#m01-tm-001)、[M01-TM-002](../01_AUDIO_CAPTURE.md#m01-tm-002)、[M01-TM-003](../01_AUDIO_CAPTURE.md#m01-tm-003)、[M01-TM-004](../01_AUDIO_CAPTURE.md#m01-tm-004)、[M01-TM-005](../01_AUDIO_CAPTURE.md#m01-tm-005)、[M01-TM-006](../01_AUDIO_CAPTURE.md#m01-tm-006)、[M01-TM-007](../01_AUDIO_CAPTURE.md#m01-tm-007)。

每个 S ID 到 Requirement/Test 的逐项关系见[需求追踪](../../verification/REQUIREMENTS_TRACEABILITY.md)；上下游类型和所有权以[公共合同](../00_INTERFACE_CONTRACT.md)为准。主机子项结果按验收记录登记，整链与板级结果待验收。

### 控制身份补充

S05/S06与M5适配公共AudioControl及独立audio_cancel_req，不复用M6命令地址。旧流退出/停写后先预留epoch并等待新stream READY，再启动采集；无时钟snapshot由M5期限监督，不假定BCLK域能检测自身停钟。
