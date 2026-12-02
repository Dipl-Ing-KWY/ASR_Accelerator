# 00 — 公共接口契约

> 本文是跨模块字段、时序、ownership 和错误语义的唯一权威。当前为 **Proposed Contract**；采用同一版本/profile 的原型必须遵守本文，生产二进制 ABI 尚未冻结。配置状态与物理实测状态分别记录，不能由文档版本推断板级验证完成。

> 版本：v0.4 · 日期：2026-11-15 · 阶段：整体设计 Specification  
> 状态：架构边界已定义；本轮细化的接口为设计约定，二进制 ABI / RTL 参数尚未冻结。未运行模型分析、构建或板级测试。

导航：[总体设计](../OVERALL_DESIGN.md) · [测试计划](../verification/TEST_PLAN.md) · [性能基准](../verification/PERFORMANCE_BENCHMARK.md) · [决策与 TBD](../decisions/ARCHITECTURE_DECISIONS.md)

## 1. 使用规则与责任

“必须”是待实现、待验收的要求，不表示已有实现；“候选”不得进入已冻结配置；TBD 必须由指定证据关闭。本文负责跨模块语义，模块文档负责内部行为。冲突必须修改本文和 ADR，不允许软件、RTL 各自解释。冻结前不得将示意字段直接作为 ioctl 内存布局。

| 模块 | 唯一职责边界 | 规格 |
|---|---|---|
| M1 | Codec 配置、I²S 接收、PCM 成帧、音频 CDC/溢出检测 | [音频采集](01_AUDIO_CAPTURE.md) |
| M2 | PCM 规范化、连续重采样、特征配置与音频队列语义 | [音频前处理](02_AUDIO_PREPROCESSING.md) |
| M3 | 固定模型分析、离线分区、权重打包、参考结果和部署清单 | [模型准备](03_MODEL_PREPARATION.md) |
| M4 | sherpa/ORT 会话、Streaming State、CTC、Custom Op 调用 | [运行时](04_ASR_RUNTIME.md) |
| M5 | DMA 内存、驱动/HAL、DMA 提交、联合完成、恢复 | [共享内存与 DMA](05_SHARED_MEMORY_DMA.md) |
| M6 | GP 控制寄存器、本地工作流、PL 状态/中断 | [加速控制](06_ACCELERATOR_CONTROL.md) |
| M7 | AXIS 包、BRAM、固定 Tile 调度、数据重组 | [数据流与缓冲](07_DATAFLOW_BUFFER.md) |
| M8 | 数学运算、累加、已确认的量化语义 | [计算引擎](08_COMPUTE_ENGINE.md) |
| M9 扩展 | 有限 ASR/TTS 模式、请求、执行许可和上位机交互 | [模式切换](09B_SPEECH_MODE_CONTROL.md) |
| M10 | 固定中文 TTS 前端、会话、短句合成与源 PCM 所有权 | [TTS Runtime](10_TTS_RUNTIME.md) |
| M11 | 播放格式/重采样、TX FIFO/I²S 与输出收尾；DMA 仍归 M5 | [音频播放](11_AUDIO_PLAYBACK.md) |

<a id="m00-fr-001"></a>
**M00-FR-001**（兼容别名 `IF-001`）：目标为领航者 XC7Z020CLG400-2、1 GB DDR3、ES8388 I²S、ARM32 Linux SMP、双核 Cortex-A9。当前候选为 Zipformer Small CTC INT8，具体产物及 revision 尚未冻结。1 GB 是板级容量，不是应用可用内存。

<a id="m00-if-001"></a>
**M00-IF-001**（兼容别名 `IF-002`）：控制路径为 PS `M_AXI_GP` → PL AXI4-Lite；数据路径为 AXI DMA MM master → PS `S_AXI_HP` → DDR；DMA 与 M1/M7 使用 AXI4-Stream。GP/HP 具体端口、地址窗、时钟、IRQ 编号为 TBD-04。

<a id="m00-fr-002"></a>
**M00-FR-002**（兼容别名 `IF-003`）：V1 DMA 仅由 M5 的 Linux 驱动控制。M6 不发起 DDR 事务、不写 DMA 寄存器、不接收用户指针。音频和加速器使用独立 DMA 通道/实例；HP 带宽仍然共享。V1 一个加速设备仅一个在途逻辑任务。

## 2. 音频接口

<a id="m00-if-002"></a>
**M00-IF-002**（兼容别名 `IF-A01`）：M1→M5 的默认传输容器定义为单声道、32-bit 小端有符号 PCM，每个 AXIS beat 一个采样；有效 ADC 位数 `W` 为 TBD-03，容器位 `[31:W]` 必须符号扩展，数值在低 W 位，不做隐式幅度提升。I²S slot 宽度、I²S 有效位宽与此内存容器宽度是三个不同概念。

| 项目 | 设计约定 |
|---|---|
| 采集采样率 | 初始沿用厂家 48 kHz 配置；实际时钟/误差须实测，TBD-03 |
| ASR 输入采样率 | 16 kHz 目标，必须与固定模型元数据核对，TBD-01 |
| 通道选择 | 使用实际连接 MIC 的 ADC 通道；左右映射/增益 TBD-03；V1 不默认混合双声道 |
| AXIS | `TDATA[31:0]`、`TKEEP=4'b1111`、`TVALID/TREADY`；每 P 个成功握手的样本置一次 TLAST |
| Period | P 为非零配置值，字节数 `4*P`；P 和 ring period 数量 TBD-05 |
| 时间 | `capture_epoch`、单调递增 `sample_index`（采集端计数）、主机 monotonic 时间及来源说明 |
| 中断/停机 | 中途停止的未满 period 不当作完整 DMA period；丢弃并上报有效样本数/不连续事件 |

<a id="m00-if-003"></a>
**M00-IF-003**（兼容别名 `IF-A02`）：M5 向 M2 交付 `PcmPeriod{epoch, sequence, first_sample_index, sample_count, sample_rate, valid_bits, flags, buffer_handle, offset, bytes}`。这是一组语义字段，不是已冻结 C struct。`flags` 至少区分 discontinuity、overflow、stop。DMA 内存只在回调确认完成且未被重新交给设备期间可读。

<a id="m00-if-004"></a>
**M00-IF-004**（兼容别名 `IF-A03`）：M2→M4 使用带 kind 的 AudioEvent；DATA payload 为拥有独立存储的 `WaveBlock{epoch, first_model_sample_index, sample_count, sample_rate_hz, float32_samples}`；EOF/RESET/ACK 字段见本文统一类型表，不再使用可矛盾的 end_of_input/discontinuity 布尔组合。值域按源格式归一化，常规有符号 W 位 PCM 使用 `sample / 2^(W-1)`。块长度不等于模型 Chunk 长度。软件队列满后执行显式 discontinuity/新 epoch，不允许静默删样后继续沿用旧模型状态。

<a id="m00-fr-003"></a>
**M00-FR-003**（兼容别名 `IF-A04`）：V1 由 Inference Worker 调用 sherpa 的 waveform 输入及在线特征提取；M2 负责其配置和参考验证，M4 负责执行和对象生命周期。Audio Worker 不并发调用同一个 sherpa stream，也不在外部再算一次 Fbank。后续外置 Fbank 必须先定义已验证的特征输入接口。

## 3. Tensor 与部署元数据

<a id="m00-if-005"></a>
**M00-IF-005**（兼容别名 `IF-T01`）：每个 Tensor 的逻辑描述包含 `name/role`、`dtype`、`rank/dims`、以字节为单位的 `strides`、`logical_bytes`、`layout_id`、`quantization_id`。真实 shape、动态维度、输入输出数量、signedness 和量化格式全部来自 M3，当前 TBD-01。不得从“INT8 模型”推断所有边界都是 int8。

<a id="m00-if-006"></a>
**M00-IF-006**（兼容别名 `IF-T02`）：CPU Tensor、DMA packet 和 M8 operand 使用不同布局标识。M3 提供可逆 pack/unpack 规则；M4 验证模型边界；M5 按固定表拼装传输；M7 按同一表消费。多字节内存字段按小端编码。传输 padding 不是逻辑 Tensor 元素；计算 padding 必须为对应量化零点，或以 mask 保证不参加乘加。

<a id="m00-num-001"></a>
**M00-NUM-001**（兼容别名 `IF-T03`）：量化描述至少包含 scale/zero-point 的值或来源、数据类型、per-tensor/per-channel 轴、广播规则、动态量化计算位置、bias 的尺度、舍入、饱和、溢出和输出转换。无法满足的量化路径留 CPU，不允许以重解释符号位或省略 zero-point 来近似替换。

<a id="m00-if-007"></a>
**M00-IF-007**（兼容别名 `IF-T04`）：部署包以原模型 hash、改图模型 hash、tokens hash、manifest schema version、Custom Op domain/version、量化与布局 hash、静态 schedule hash、硬件 build/config ID、ORT/sherpa/编译器版本共同标识。运行前全量匹配；不匹配在任何 DMA 启动前失败。

## 4. 逻辑任务与固定硬件工作单元

<a id="m00-if-008"></a>
**M00-IF-008**（兼容别名 `IF-J01`）：逻辑 `PlJob` 是一次被替换子图的完整执行，包含 `block_id`、`shape_id`、有序输入/输出 BufferSlice 列表和部署配置身份；它不是通用指令序列。量化参数若随输入变化，必须作为 manifest 明确声明的动态输入；否则必须为已固定常量。

<a id="m00-fr-004"></a>
**M00-FR-004**（兼容别名 `IF-J02`）：M3 离线生成有序 work 表。V1 的一个硬件 work 产生一个输出 Tile，并完成该 Tile 的全部 K 维归约；M5 顺序执行所有 work，再组装完整输出。`work_id` 选择固定表项，不能传任意运算尺寸或任意 DMA 描述符给 M6。硬件中不跨 work 保留未完成的累加状态。

<a id="m00-if-009"></a>
**M00-IF-009**（兼容别名 `IF-J03`）：一个 work 对应一次 MM2S 输入 packet 和一次 S2MM 输出 packet。输入按表定义为 `已声明参数段（可为零长）→ 各 K 分片的 A_tile → B_tile`；输出按表定义为输出 Tile。每个 packet 仅末 beat 置 TLAST。段长度、各段 padding、K 分片数、打包次序由 M3 的表显式给出，值为 TBD-01/06，不能靠 TLAST 猜各段边界。量化参数的编码必须在首次 RTL 前冻结。

<a id="m00-fr-005"></a>
**M00-FR-005**（兼容别名 `IF-J04`）：输入 packet 必须能放入已分配 staging buffer，且长度在 DMA 能力内；M7 通过背压在当前片加载与计算之间交替，只保存片内工作集；当前 V1 不重叠两片 LOAD/COMPUTE。若一个 work 无法满足这些约束，M3 必须修改静态分块并重新验证，不能由运行时临时拆包。V1 不依赖跨 work 常驻权重。

## 5. Buffer 与 HAL 契约

<a id="m00-if-010"></a>
**M00-IF-010**（兼容别名 `IF-M01`）：用户态只使用不透明 handle 和经校验的 offset/length，DMA 地址由 M5 获得并写给 DMA 控制器。`BufferSlice{handle, allocation_generation, offset_bytes, length_bytes}` 不包含用户虚拟地址或物理地址。

<a id="m00-if-011"></a>
**M00-IF-011**（兼容别名 `IF-M02`）：HAL 语义操作为 `open/query_caps`、`allocate/map`、`submit`、`wait`、`cancel_and_drain`、`release/close`。`submit` 返回包含 device epoch 的唯一 job token；V1 设备忙返回 BUSY，调用者可以阻塞等待后重试，不建立隐藏无界队列。`wait` 成功意味着输出可消费；等待期限到达本身不授予 Buffer 复用权。

<a id="m00-tm-001"></a>
**M00-TM-001**（兼容别名 `IF-M03`）：DMA staging 的角色相关所有权状态为 `FREE → CPU_PREPARING → READY_FOR_DEVICE → DMA_IN_FLIGHT → DEVICE_COMPLETE → CPU_CONSUMING → FREE`。任何异常转入 `RECOVERING`；确认 DMA 停止、本地计算停止、旧回调清理后才可转 FREE。取消中的输出无效。用户态和设备不能同时写同一区间；V1 输入、RX Tile、CPU aggregate 三类可写区互不重叠。CPU aggregate 由驱动组装，不能套用“所有目标只能设备写”；角色迁移见 M5 的 ownership 表。

<a id="m00-if-012"></a>
**M00-IF-012**（兼容别名 `IF-M04`）：V1 coherent pool 的分配/映射遵循 Linux DMA API；对 DMA controller 的实际 DMA device 建立地址域，不能假设两个 device 的 DMA 地址相同。内存映射不赋予线程同步或 MMIO 排序；发布任务、消费结果仍需内核适当内存屏障和锁。池大小、对齐、DMA mask、最长传输均由 M5 能力查询返回，当前 TBD-04/05。

<a id="m00-if-013"></a>
**M00-IF-013**（兼容别名 `IF-M05`）：长度计算、维度乘积及 `offset + length` 必须用溢出检查；32-bit 用户空间采用定宽 UAPI 字段和明确布局，不能使用裸指针、`long` 或隐式 `size_t`。ioctl 编号/结构偏移 TBD-07；冻结时增加 ABI size/version 和保留字段清零规则。

## 6. 提交、联合完成与恢复

### V05-02 BTT19 固定组开发候选 v1.0

本节限定于 M6 ABI `0x80000004`、BUILD `0xf6060002`、CONFIG `0xf6060401`、USERID `0xf6060400`。`deployable=false`。候选基于冻结的 r3 四组表。外部 `WORK_ID` 解释为固定 group selector，每组一对 DMA packet、一次 START、一次三方完成和一次 ACK。M6/M7 按固定表自主退休组内 12 个 work，每个 work 保留单 tile 完整 K 归约。外部仅组尾发送 TLAST/DONE。M00-IF-009、M00-FR-004、M00-TM-002/003 对该 ABI 按此粒度解释。T5 等旧 profile 继续使用每 work 的包与完成语义。[r3 规格](../../reports/P7-002/20261201-u3-int8/btt19-contract-draft.md) · [接口审查](../../reports/P7-002/20261202-v05-02-contract/summary.md)

- BTT19 HAL 按 M00-IF-011/013 使用 M5 专用 `_IOWR('P', 0x22, struct asr_projection_exec_u3_request)`。固定 40 B 原 request，偏移 40 加 `__u64 cancel_ptr`，总长 48 B。三个地址字段是定宽用户拷贝地址，由 M5 验证且始终与 DMA 地址分离。取消字段指向 1 B 原子 0/1，引用保留到 ioctl 同步返回。错 profile、旧 ioctl、错误尺寸和非法地址在 DMA 前拒绝。
- OUT、FFN3 各有两组。组级三方汇合绑定 epoch、64 位 generation、group tag、方向及适用的 cookie。完全相同的重复事件幂等，旧代身份仅退休旧引用，本组矛盾或硬件错误锁存首错，随后补到的成功不能恢复发布。实收由重编程前的 S2MM LENGTH 与 M6 握手字节共同证明。
- 同一投影的两组均成功并 ACK 后，M5 才可向 HAL 私有 scratch 返回完整 24,576 B 与 24 个已完成 work。HAL 重排及 RunContext 最终仲裁后才发布 ORT 输出。任何失败或取消的有效输出及成功计数均为零。取消发生在最后一次核验之后时，由 RunContext 的最终发布仲裁决定。
- M5 独占 DMA 编程。按 M00-TM-001/004 和 M00-ERR-001，停止新组，证明双通道停写、真实两路 provider IRQ 及回调、M6 IRQ 和本地域静止后才回收。缺证据由监督路径在恢复限时内转 OFFLINE 并保留引用，迟到的完整证明只授权清理。实测用户取消响应和恢复期限保留 TBD。

<a id="m00-tm-002"></a>
**M00-TM-002**（兼容别名 `IF-C01`）：M5 在提交串行化保护下执行以下顺序：验证部署/任务/Buffer → 等待空闲并清旧完成状态 → 固定配置 M6 → 预先 arm S2MM → START M6 → 提交/启动 MM2S → 释放短临界区后中断驱动等待。不得持有回调需要的锁睡眠。接收通路必须先于可能产生输出的计算准备好。具体 DMAEngine 调用与 IP 模式兼容性由 TBD-04 PoC 关闭。

<a id="m00-tm-003"></a>
**M00-TM-003**（兼容别名 `IF-C02`）：一个 work 成功须同时满足：MM2S 完成且无错、S2MM 完成且无错、M6 DONE 且无 ERROR、接收有效字节数和期望相等、token/epoch 匹配。M6 DONE 仅代表最后输出 beat 已被接收端握手，不代表 DDR 写回已完成。逻辑任务只有所有 work 成功、输出组装完成后才能完成。

<a id="m00-err-001"></a>
**M00-ERR-001**（兼容别名 `IF-C03`）：错误/超时后 M5 停止新提交，终止受影响 DMA、同步等待回调退出、隔离流并复位 M6/M7/M8；确认旧事务不可能再写内存后递增 epoch、清状态、释放 Buffer。若 DMA reset 会同时影响 MM2S/S2MM，必须一起恢复。无法证明停机时置设备 OFFLINE 并保留 Buffer，禁止直接 free。

<a id="m00-err-002"></a>
**M00-ERR-002**（兼容别名 `IF-C04`）：共享错误分类至少为 `INVALID_ARGUMENT`、`UNSUPPORTED_SHAPE`、`ABI_MISMATCH`、`NO_MEMORY`、`BUSY`、`DMA_ERROR`、`STREAM_LENGTH_ERROR`、`COMPUTE_ERROR`、`TIMEOUT`、`CANCELLED`、`DEVICE_OFFLINE`，另有非任务终态的等待返回 `WAIT_EXPIRED`。数值编码 TBD-07；日志必须保留 job/work/epoch、原始硬件状态和最先出错位置。

## 7. 时钟、复位与协议

<a id="m00-tm-004"></a>
**M00-TM-004**（兼容别名 `IF-P01`）：AXIS 只在 `TVALID && TREADY` 时消费 beat；stall 时保持 payload、TKEEP、TLAST 稳定。输入输出字节计数仅统计握手的有效字节。Tensor 流宽度 TBD-04；除最后 beat 外 TKEEP 全有效，最后 beat 低位连续有效，空 packet 不支持。

<a id="m00-tm-005"></a>
**M00-TM-005**（兼容别名 `IF-P02`）：I²S 时钟域与 AXI 时钟域使用异步 FIFO；复位需各域同步释放。V1 自研 AXI-Lite slave adapter、M6/M7/M8 必须同一计算时钟域，频率 TBD-06；PS/GP 侧若异域，由边界时钟转换处理。后续拆分内部时钟域须新增 CDC 和命令生效点合同，不能直接跨域传 valid/done。复位清 valid、busy、未完成计数和旧 IRQ，复位期间不接受 START。

<a id="m00-err-003"></a>
**M00-ERR-003**（兼容别名 `IF-P03`）：设备不承诺无限背压。I²S 源不能因 TREADY 暂停；超出 FIFO/ring 容量必须报告丢样和新 epoch。计算通路可以阻塞传播，但不得形成等待未提交 DMA 或未分配输出 Buffer 的环路。

## 8. 冻结与验证入口

接口冻结需要 M3 真实图/量化分析、ARM32 Custom Op PoC、DMA Loopback、时钟/约束核对及打包参考实现。性能目标尚为 TBD，不能以本文宣告架构签核。要求与测试映射见 [TEST_PLAN](../verification/TEST_PLAN.md)，开放项唯一登记在 [ADR / TBD](../decisions/ARCHITECTURE_DECISIONS.md)。

参考依据（2026-11-15 查阅；具体实现须固定版本）：[Linux DMA API](https://docs.kernel.org/core-api/dma-api-howto.html)、[DMAEngine client](https://docs.kernel.org/driver-api/dmaengine/client.html)、[AMD AXI DMA PG021](https://docs.amd.com/r/en-US/pg021_axi_dma)。这些资料解释底层机制，不代表上述项目协议已通过实测。

## 9. v0.2 可执行行为规则

本节及各模块 v0.2 行为章节将草案备选收敛为 V1 唯一默认行为。周期规则和逻辑次序是**设计决定，不是性能实测值**。参数、真实数学模式和容量仍需证据；禁止以“实现自定”替代已定义行为。

### 9.1 边沿、握手与延迟

<a id="m00-tm-006"></a>
**M00-TM-006**（兼容别名 `IF-X01`）：同步接口以各自时钟的有效采样边沿 `E[n]` 描述。`pre[n]` 是边沿前稳定输入/状态，`post[n]` 是更新后寄存器值；`fire[n] = valid_pre[n] && ready_pre[n]`。同一边沿依据 pre 状态作决策，不能使用其他寄存器的 post 值制造同拍第二次操作。不同域的 n 不可直接比较。

生产者有数据时主动拉高 valid，不等待 ready 才产生 valid。除明确同步取消的内部通道或域复位外，`valid && !ready` 必须保持 valid/payload。请求在 E[n] 接受后，响应 valid 可在 post[n] 呈现，但最早 E[n+1] 才可握手；内部算术或 BRAM 延迟可以更长，必须由握手表达。

| 边沿 | pre valid | pre ready | pre payload | 本边沿效果 |
|---|---:|---:|---|---|
| e0 | 1 | 0 | A | 不消费；计数/读指针不变 |
| e1 | 1 | 0 | A | 不消费；A/TLAST/TKEEP 稳定 |
| e2 | 1 | 1 | A | 恰消费一次，post 计数增加 |
| e3 | 1 | 1 | B | 可消费下一 beat，不能重复 A |

“先于/至少下一拍”是协议要求；`L_compute/L_bram/B_work_cycles` 等具体界限由 profile 提供，当前 TBD-06/09。无下游服务假设时不声明完成上界；超过驱动期限执行恢复，不伪造 DONE。

### 9.2 V1 内部逻辑接口

<a id="m00-if-014"></a>
**M00-IF-014**（兼容别名 `IF-X02`）：M6/M7/M8 使用同一计算时钟和同域 reset 的 V1 合同。下表是唯一逻辑字段定义，数值位宽/端口打包由版本化 profile 生成，TBD-06/07。逻辑向量宽度不等于物理 PE 数量。

| 通道 | 方向 | valid/ready 稳定 payload | 容量 / 完成语义 |
|---|---|---|---|
| work_req | M6→M7 | tag、block/shape/work、期望字节数 | 单 work；M7 空闲且无 pending response 才接收 |
| work_rsp | M7→M6 | tag、实际输入/输出计数 | 仅正常成功响应，保持到握手；错误/取消由 fault/quiescent 交代 |
| tile_req | M7→M8 | tag、slice_id、m_valid/n_valid/k_valid、first_k/last_k、arith_cfg_id、param_snapshot、work_origin | 每请求一个 K 分片，前片 response 未消费不能接下一片 |
| mac | M7→M8 | tag、slice_id、q、A[Mt]、B[Nt] | 配对向量一次握手，每片恰 k_valid 次；A/B 不分别前进 |
| result | M8→M7 | tag、row、col、value、last | 仅最后 K 分片输出，有效 m_valid×n_valid 元素，row-major |
| slice_rsp | M8→M7 | tag、slice_id | 仅正常成功响应；非末片全部 MAC 提交后，末片最后 result 握手后 |
| fault | M8→M7→M6 | valid、tag、slice_id（适用时）、first_error | 出错立即锁存并传播，保持至域复位；不等待 AXIS 排空才报告 |
| cancel_req / quiescent | M6→M7→M8 / 反向 | 持续请求电平 / 持续停机状态 | 遵循 M00-TM-007，不是可漏采的单拍脉冲 |

MAC 是一个逻辑外积输入，可由 M8 内部折叠多个周期，以 mac_ready 控制接收；M7 不能猜 MAC 延迟。M7 等待末片 slice_rsp 时必须继续接收 result，避免环路等待。

### 9.3 事件优先级与取消边界

<a id="m00-tm-007"></a>
**M00-TM-007**（兼容别名 `IF-X03`）：同一硬件有效边沿的优先级为 `reset > 已观测协议/计算错误 > cancel_req > 正常完成 > 正常推进`。已进入故障/取消流程，不因随后正常 done 改为 SUCCESS。终态发布前须本地 quiescent；首错不被后续错误覆盖。同拍多源首错优先控制/配置、输入包、计算、输出计数；其余可留辅助位图。

外部 AXI/AXIS **没有**软件 ABORT 撤回握手的特权。ABORT 边沿已呈现 beat 若 fire 必须计数；若未 fire 必须保持。取消后不创建新输出 beat，M7 进入 FAULT/CANCEL 后将输入 ready 置 1 接收并丢弃数据直到 DMA 停机，但不能写入成功 Tensor。内部 work/tile/mac/result/slice 通道定义同步 cancel：双方见 cancel 的边沿不产生逻辑 fire，可撤销 pending valid。父层刚接到 ABORT、cancel 尚未传播到子层时，已发生的内部 response 握手按“已消费但作废”处理，不能反悔要求子层重送。此例外不适用于 DMA AXIS。

quiescent 表示无未完成内部运算、无 pending 外部输出 valid、无会重新出现的旧 response。若外部输出持续不 ready，ABORT 可以等待；M5 必须终止 DMA并协调域复位，不能强行丢弃 stalled beat。硬复位可清 valid，但由 M5 保证外部旧事务隔离；reset 不证明 DDR 可安全回收。

### 9.4 软件事件与身份

<a id="m00-if-015"></a>
**M00-IF-015**（兼容别名 `IF-X04`）：M5 维护 `(device_epoch, job_sequence, work_sequence)`；32-bit HOST_TAG 在当前 device_epoch 内不复用，即将回绕时先 quiesce 再换 epoch。回调绑定提交时的完整身份/对象引用，不使用“当前最新 job 指针”。`PcmPeriod.epoch` 和 `WaveBlock.epoch` 均为 M5 管理的 capture_epoch，与加速器 device_epoch 不同；M4 的 stream_generation 用于拒绝已废弃流结果。

软件队列发布采用 release/acquire 等价同步。设备/会话锁不跨阻塞等待；回调只更新状态和唤醒，睡眠式停机放在恢复上下文。具体锁与线性化规则见 M5 第 9 节。

<a id="m00-tm-008"></a>
**M00-TM-008**（兼容别名 `IF-X05`）：`wait_deadline` 只限制本次等待，到期返回 WAIT_EXPIRED，不取消 job、不释放引用。`job_deadline` 是执行期限，到期进入 RECOVERING，安全停机后才发布 TIMEOUT。取消/完成通过每 job 状态锁串行化：终态不可变；同次判定内顺序为 `错误 > 显式取消 > job_deadline到达 > 三方成功`。单调时间 `now >= deadline` 即到期，不凭回调先后改变规则。

### 9.5 参数与实现门槛

<a id="m00-if-016"></a>
**M00-IF-016**（兼容别名 `IF-X06`）：可部署 profile 必须列出非零 Mt/Nt/Kt、支持 M/N/K/dtype、每 stream beat 字节数 B、BRAM 读延迟、pack 表、算术模式、有界操作期限的来源和 clock/reset 域。值未确定时只能产出明确标识的参数化原型，不得猜 Fbank 维数、Chunk、INT32 安全范围或 MHz。

各域 reset 的有效/释放极性由集成端适配为统一逻辑。域 reset 有效时 valid/ready、pending response、busy 和计数回初值；释放必须同步。V1 自研接口用 reset_done 门控：首个 reset 已无效的有效边沿仅建立 reset_done，不接受请求；从其后的边沿才允许 fire。FIFO 两域初始化未确认、配置未就绪时仍不得开放采集。复位中与复位后的首个请求分别验证，不依赖固定 MHz 或固定“睡几毫秒”。

<a id="m00-fr-006"></a>
**M00-FR-006**（兼容别名 `IF-X07`）：输入消费次数、输出数量/顺序、同拍冲突、错误后资源归属、新任务首拍必须能从规格唯一推得。新增 M01-TM-004 等行为编号对应测试；例子不替代任意合法参数下的公式。收敛记录见 [SPEC_REVIEW](../verification/SPEC_REVIEW.md)。

## 10. v0.3 实现合同的使用

[子模块实现入口](implementation/00_IMPLEMENTATION_INDEX.md) 统一 53 个子模块的边界、profile 生成、clock/reset、逻辑 channel 和指标分级；每个 M1～M8 文档链接对应实现分解。M00-TM-006、M00-IF-014、M00-TM-007、M00-IF-015、M00-TM-008、M00-IF-016、M00-FR-006 的可观察行为保持不变。

本轮进一步选择 M5 内核单 executor/完整 job 输入 staging 与输出组装、M7 单缓冲串行 RAM 访问、M8 输出折叠计算，依据见 ADR-020～022。提交前需验证完整 job 内存容量；数据通路性能必须包含串行供数/解析、折叠周期和复制成本。任何不满足容量或目标的配置应被拒绝或按变更流程优化，不能修改已固定的完成/回收语义。

## 11. 统一类型、端口与 API（Proposed Contract）

<a id="m00-if-201"></a>
**M00-IF-201**：以下是语义类型和范围，不是可直接 memcpy 的 ABI。schema、C/C++ 头、SV package、UAPI 编码必须同源生成并绑定 contract/profile hash；两个模块不得各自补默认字段。`uN/iN` 表示 N 位无符号/有符号整数，f32 表示 IEEE binary32 位型；未知枚举、非零 reserved、溢出或范围不符均在副作用前拒绝。真实 UAPI offset/ioctl/domain 编码为 TBD-07。

| 记录 | 完整逻辑字段 / 有效条件 | 生命周期与用途 |
|---|---|---|
| BufferSlice | handle:u64、allocation_generation:u64、offset_bytes:u64、length_bytes:u64；非空参与 DMA 的 slice 长度>0且在 allocation 内 | 归属 file context；地址只在内核解析；slice 不隐含 lease |
| JobToken | device_epoch:u64、job_sequence:u64 | 接受 job 时分配；不能用 HOST_TAG 代替；旧 token 查询不得指向新对象 |
| WorkIdentity | JobToken、work_sequence:u32、host_tag:u32 | work_sequence 对应表序；host_tag 当 epoch 不复用；回调另绑定 cookie/对象引用 |
| Completion | token、state 枚举、reason、raw_status、output_ready:bool、buffers_reusable:bool | SUCCESS 才 output_ready；OFFLINE 可终态但 buffers_reusable=false；状态与回收权分开 |
| PcmPeriod | epoch:u64、sequence:u64、first_sample_index:u64、sample_count:u32、sample_rate_hz:u32、valid_bits:u8、flags:u32、BufferSlice | 健康 period sample_count=P、bytes=4P；另有唯一 PeriodLease；flags 非健康不得当 DATA 继续 |
| WaveBlock / DATA | epoch:u64、first_model_sample_index:u64、sample_count:u32>0、sample_rate_hz:u32、owned f32[sample_count] | 模型采样率下连续索引；发布后不可改，消费后释放；旧 `_16k` 字段名废止 |
| EOF | kind=EOF、epoch、total_source_samples:u64、total_output_samples:u64 | 有序位于最后 DATA 后；总数必须等于该 epoch 实际计数；不占有 DMA lease |
| RESET / ABORT | kind、old_epoch:u64、request_id:u64、reason、辅助原因集合 | 独立有界控制槽；同 old_epoch 的重复请求合并，保留首次 request_id/原因 |
| RESET_ACK | old_epoch、request_id、stream_generation:u64、status | 匹配活动恢复请求才有效；仅证明 M4 旧流退出，M5 采集停写证据仍须独立满足 |
| TensorDesc | ordered name/role、dtype、rank:u32、dims:u64[rank]、byte_strides:u64[rank]、logical_bytes:u64、layout_id、quantization_id | rank0 标量有1元素；所选硬件 Tensor 不接受0维长度；负 stride 不在 V1 合同 |
| RunContext | capture_epoch、stream_generation、chunk_sequence、cancel 状态、mode、profile identity | 一次被串行化的 stream run 所有；可供 ORT worker 安全借用，不含可由该 worker操作的 sherpa 对象 |

DATA/EOF 走有序数据队列；RESET/ABORT/ACK 走独立控制路径。u64 序号/epoch 不自然回绕：接近耗尽必须停止分配、等所有旧对象退出并建立新的受识别设备/进程实例；不能把0当成仍有旧引用时的新 generation。硬件采样计数饱和时使 epoch 失效。

<a id="m00-if-202"></a>
**M00-IF-202**：V1 ORT 边界接受 dense row-major Tensor；byte_strides 从 dims/dtype 重算校验。非连续/负 stride/广播视图必须先由已验证 CPU 适配 materialize 成上述布局，或 UNSUPPORTED；不能把任意 view 指针当连续 DMA packet。batch/transpose/broadcast 只由 M3 显式索引映射处理。logical_bytes 与 packet storage_bytes 分开，任何 padding 均不改变原 Tensor shape。

### 11.1 软件接口的调用/返回规则

| 操作 | 输入与前置 | 返回与副作用 / 并发 |
|---|---|---|
| query_caps | 有效 device fd | ABI/profile/build/config、max_work_count、各 DMA 长度/对齐/mask、池上限、健康状态；不启动设备 |
| allocate / map | size、role、期望 alignment / handle+generation | handle 与受控 mmap offset；失败无可用 lease；不返回 DMA address |
| submit | immutable PreparedJob：身份、按表有序 TX slices、RX workspace、aggregate slice、受验证 copy plan | 线性化点预留单 job 并 pin；忙立即 BUSY；接受后所有错误由 token 路径回收；用户返回拷贝失败也由内核保留对象并取消 |
| wait | token、absolute monotonic wait_deadline | terminal Completion 或 WAIT_EXPIRED；可重复/多观察者；不改变 job deadline，不释放引用 |
| cancel_and_drain | token、观察等待期限 | 请求取消并观察；到期可 WAIT_EXPIRED 且仍 pin；只有 Completion 明确可复用才能回收，不能因为函数名 drain 假定已停 |
| release / close | 本 owner handle/lease | 显式release在mmap/job/callback引用未清时返回BUSY且不撤销handle；无引用时销毁并成功。fd close不可再调用，标closing并触发恢复，映射/回调对象延迟销毁 |
| acquire_period / release_period | capture handle / PeriodLease | acquire 按序授予唯一 CPU 读 lease；release 一次；无可用 period 可取消阻塞，绝不覆盖 CPU_OWNED |

具体 errno/枚举映射 TBD-07；先固定上表结果分类再编码，不让软件直接把所有负值映射成 TIMEOUT。调用者不得持有回调/恢复需要的锁进入任何等待。

### 11.2 音频控制与快照

<a id="m00-if-203"></a>
**M00-IF-203**：M1 控制使用独立 AudioControl profile，M5 的音频服务负责与其握手，不能复用 M6 加速器 COMMAND 地址。公共逻辑控制记录如下；物理 CSR/UAPI 地址/偏移是 TBD-04/07 的冻结产物，当前不能声称两个独立手写寄存器实现能直接连接。

| 端口 / 记录 | 方向与宽度 | 接受/响应语义 |
|---|---|---|
| audio_ctl_req.valid/ready + payload | M5控制适配→M1；cmd={CONFIG,START,STOP,SNAPSHOT}、request_id:u64、profile_id:u32、capture_epoch:u64、period_samples:u32 | 一次在途；payload 保持至 fire；CONFIG 只在停止且 DMA 已隔离时接受并验证 profile；不能只改半个 epoch |
| audio_ctl_rsp.valid/ready + payload | M1→控制适配；request_id、state、reason、active_profile/epoch | START 成功响应表示已到完整采样边界进入 RUNNING；STOP 表示源不再产生新样本，不等于 DMA 停写；重复 STOP 幂等 |
| snapshot | 响应附 source_count/drop_count/first_gap:u64、saturated/valid 标志、capture_epoch、snapshot_sequence | BCLK 域完整锁存后保持到 ACK；无时钟时请求可不完成，host 等待到期报不可用，不能读撕裂值 |
| audio_cancel_req / audio_source_quiescent | M5→M1 / M1→M5，持续1bit电平，audio控制域同步 | cancel可中断等待边界/快照的控制事务；quiescent只证明采集源无新样本，不证明DDR停写；域复位与FIFO复位由M5协调 |
| audio_fault.valid + payload | M1→M5；sticky reason、epoch、计数有效性 | 立即可观测；清错仅在旧 DMA 停止且两侧 FIFO 协调 reset 后；M1 禁止自行启动新 epoch |

START 等待完整边界、SNAPSHOT 等待 BCLK 的超期由 M5 控制期限管理；超期封闭该请求，STOP/域 reset 由独立取消电平执行，不能让一个永不返回的 SNAPSHOT 阻止停机。取消后迟到 rsp 依据 request_id 丢弃。Codec 的实际 I²C 地址/寄存器/位配置须由 M1 板级核对表取得，不在本文猜定。

### 11.3 RTL 信号与算术参数快照

<a id="m00-if-204"></a>
**M00-IF-204**：所有模块端口均显式 input/output/logic，以下方向相对相应接收模块；名称和打包顺序从同一 package 生成。无使用需求的 AXIS TID/TDEST/TUSER 不实例化或在边界固定0，不把身份藏入未定义 sideband。

| 端口组 | 定义 | 有效/复位条件 |
|---|---|---|
| M1 I²S | BCLK/LRCK/SD 为按板级主从确定方向的单 bit；接收器消费 SD/LRCK，sample_edge 固定于 profile | 时钟未就绪不产生 sample；不能让两端同时驱动 BCLK/LRCK |
| M1 AXIS master | out TDATA[31:0], TKEEP[3:0], TVALID,TLAST；in TREADY | 每 beat一个PCM，复位 valid=0；sample_index不在 AXIS 中，M5仅在健康 epoch 推导序号 |
| M7 AXIS slave/master | in/out TDATA[8B-1:0], TKEEP[B-1:0], TVALID,TLAST；反向 TREADY | B由传输 profile 冻结；little-endian lane、低连续末 keep、只有 packet末 TLAST |
| M6 AXI-Lite slave | in AWADDR[31:0],AWPROT[2:0],AWVALID,WDATA[31:0],WSTRB[3:0],WVALID,BREADY,ARADDR[31:0],ARPROT[2:0],ARVALID,RREADY；out AWREADY,WREADY,BRESP[1:0],BVALID,ARREADY,RDATA[31:0],RRESP[1:0],RVALID | 地址为本地相对 byte offset；不忽略高位导致 alias；PROT 不改变本版寄存器权限；合法返回OKAY，非法SLVERR；复位BVALID/RVALID=0 |
| M6 irq | out 1 bit level | 与 IRQ_STATUS/ENABLE 同域；跨 PS 中断路径由 BD 固定同步/极性，复位0 |
| clk_compute/rst_compute | M6/M7/M8 同域；reset 异步断言、同步释放方式由集成profile匹配IP | reset期间及首个建立reset_done边沿不接请求；外部DMA隔离由M5负责 |
| work/tile/mac/result/slice通道 | 本文第9节方向；valid/ready 1bit；tag32；extent/count宽度能表示配置上界；row/col/q至少1bit | fault/cancel 独立；正常rsp没有error字段；稳定性、计数与reset按第9节 |

`tile_req.param_snapshot` 是该 work 全部动态参数的固定布局位串，宽度 `max(1,PARAM_BITS)`；无动态字段时全0。常量由 arith_cfg_id 选择同 hash ROM，动态字段在 PARAM 完整装载/校验后形成。M7 在整个 work 保持快照不可变，M8 first_k fire 时完整锁存，后片检查一致；禁止通过一个 ID 暗中读取未连接的 M7 RAM。`work_origin` 给 batch/m0/n0/k0 的生成型无符号字段，支持范围与位宽来自静态表；不允许运行时任意配置全局矩阵尺寸。PARAM_BITS 太大或所需模式未实现时 profile 拒绝，不假定无限宽端口。

## 12. 配置状态、冻结与可兼容实现

<a id="m00-if-205"></a>
**M00-IF-205**：每个关键配置同时记录 `status,value/unit,scope,owner,source,prerequisite,affected_modules,evidence`；status 与 scope 不可混用。Fixed 只说明已确认设计要求，不等于实现已通过；Proposed 只能在显式选择并绑定版本的原型中使用；TBD 没有默认生产值。

| 项目 | 状态 | 可变范围 / 依据与门槛 |
|---|---|---|
| XC7Z020CLG400-2、1GB DDR3、ES8388、ARM32双A9 | Fixed | 用户确认架构；实际板 revision/可用RAM/引脚仍TBD-03/05 |
| sherpa/ORT、离线固定子图/Custom Op、GP/HP/AXI DMA、V1允许copy | Fixed | 用户约束；不演变成通用EP/指令集；实际版本/BSP为TBD-02/04 |
| 候选Zipformer文件/revision、真实shape/state/arith | Proposed 候选 + TBD 参数 | P1-001/002/005取真实文件、trace、数值证据；影响M2～M8 |
| 本文逻辑类型、寄存器布局、单job/完成/恢复合同 | Proposed Contract | P1/P3生成一致头/package/负例并冻结TBD-07；行为原型须明确采用本版本 |
| 48k→16k、MIC/W/slot、增益、period与队列深度 | Proposed 速率方向 + TBD 参数 | P2-001核资料，P1-002核模型，P2/P3压力；只停机换profile并新epoch |
| 完整job packets、单缓冲串行供数、输出折叠 | Proposed 参考微架构 | P1-006/P3-002容量、P4-001/005资源与时序；替代实现须保持可观察合同 |
| Tile/P_LANES/位宽/时钟/RAM延迟/资源/超时阈值 | TBD | 编译/部署profile固定，运行期不能任意写；TBD-05/06/09按真实测量关闭 |
| runtime选择 | Proposed 有限白名单 | 只选已冻结block/shape/work、允许模式、host tag、IRQ mask；身份外未知值拒绝 |

<a id="m00-tm-201"></a>
**M00-TM-201**：启动/恢复顺序以三个不同证据结束：本地 quiescent、DMA 不再访问旧内存、软件消费者/回调引用已安全退出。任一缺失不得把内存标可复用。M4 RESET_ACK 只证明流所有者退出；M5 仍须确认采集停止，并保证新 stream READY 后才放行新 capture epoch。实际库/板级门槛没关闭时，只能签核逻辑原型，不能给生产可部署结论。

完整 requirement、兼容别名、实现单元和测试的唯一追踪表见[REQUIREMENTS_TRACEABILITY](../verification/REQUIREMENTS_TRACEABILITY.md)。规范模板见[SPEC_TEMPLATE](SPEC_TEMPLATE.md)，本次冲突修订与剩余阻塞见[审查报告](../verification/SPEC_REVIEW_REPORT.md)。

## 13. M9 上层应用接口扩展（2026-11-26）

当前应用原型采用 [M9 串口规格](09A_PS_SERIAL_PROTOTYPE.md)：单板/单 PC、有限会话、JSONL、简单控制与外部总结；需求 M09S、测试 T-SER、任务 P8-S01～S04。[M9 网口规格](09_PS_APPLICATION_SERVICE.md)作为后续网络 profile，包含版本化网络事件、命令幂等、设备级 journal 和 ACK/补传，沿用 M09 / T-APP / P8-001～008。两种 profile 分别绑定规格，不能把网络可靠性要求隐式施加到串口原型，也不能将串口通过当作网口验收。M00～M08 原定义保持有效。

M9消费M4.S06的不可变结果，控制经M4.S07/音频owner转交；InferenceWorker仍是唯一stream owner，M5仍拥有ASR AXI DMA与资源恢复。普通PS GEM网络DMA由Linux网卡驱动管理。M9的session/journal/command标识不替代capture_epoch、stream_generation或M5 job身份。首版采用EOF-only final和显式有限窗口能力，不隐式启用endpoint或即时硬件停采；相关已知问题见M9 §15。

## 14. TTS、播放与模式切换增量（2026-11-27）

适用新增 [M9 模式控制](09B_SPEECH_MODE_CONTROL.md)、[M10](10_TTS_RUNTIME.md)、[M11](11_AUDIO_PLAYBACK.md)。当前为 Proposed Contract，既有 M00～M08、M09/M09S 编号保持原义。本文将源波形类型的字段权威委托给 M10、播放证据的细节委托给 M11，不重复定义不同结构。

<a id="m00-if-301"></a>
**M00-IF-301 — TTS 身份与拥有音频。** M9 分配 request_id/generation 并与 ASR session/epoch 分别关联；M10 按 [OwnedAudioBlock](10_TTS_RUNTIME.md) 交付有独立寿命的 native mono f32 波形。M11 在容量与身份验证通过的接受点获取移动或显式复制后的所有权，拒绝不夺权。旧代回调不发布到新请求，借用的 sherpa callback 指针不得跨回调排队；精确字段、限值及语义由 M10/M9B 单一维护。

<a id="m00-tm-301"></a>
**M00-TM-301 — 计算互斥与模式。** M9 唯一仲裁 ASR/TTS 的模型初始化、预热与 Run。M4 仍是 ASR stream 唯一 owner，M10 是 TTS session 唯一 owner。归还单次 Run 借用不解除 TTS 播放阶段对新 ASR 的封闭；BOOT 生命周期许可与未启动资源证明按 M9B 定义。两会话驻留须有内存证据，不等于允许同时推理；单驻留必须记录销毁/加载时延。

<a id="m00-tm-302"></a>
**M00-TM-302 — 切换安全门。** ASR 切出保留真实有限窗口自然 EOF、M4 尾处理及 M5 停止/引用证明；播放切出分别核对 MODEL_QUIESCENT 与 OUTPUT_QUIESCENT（或 M9B 明确允许、与当前身份绑定的未启动证明）。模型返回、DMA callback、FIFO empty、mute、软件等待、进程退出分别只证明其有限事实。缺任一切换所需证明则不开放新采集，并保留仍可能被对应 owner 访问的资源；已有独立停读/无引用证据的单个 TX period 或已消费源 PCM 可及时退役，不必等全请求结束。独立监督可以报告 FAULT/OFFLINE，并保留未安全对象的所有权。单驻留还须由各模型 owner 按 M9B 完成卸载、回收验证和 ASR 重载后才公布 READY。

<a id="m00-if-302"></a>
**M00-IF-302 — TX 数据与共享配置。** 模型/ORT 中间张量留普通内存；共享 TX pool、DMA channel/地址/descriptor/cache/屏障/停止归 M5。Audio RX/TX 与加速器按用途分区并分别持 lease，不覆盖在途数据；M11 管播放数据面和 FIFO/I²S TX，M1 既有 audio profile owner 唯一协调共享 Codec/时钟。新 TX profile/UAPI/BD/DT 必须同源冻结，未知物理字段不能用 ADC 或加速器默认值替代。

上述四条对应 T-TTS、T-PLAY、T-SWITCH，逐项映射见[追踪表](../verification/REQUIREMENTS_TRACEABILITY.md)。TTS 输出设备不是自动存在的 ALSA 声卡；首版使用已经验证或按 P9-T03/04 明确建立的输出通路，运行时不通过反复重配 FPGA 实现切换。

## v0.6 Matrix Job 独立开发 profile（Proposed，未冻结 ABI）

用户要求 PL 自主访存、矩阵布局转换和宽数据通路。[v0.6 §3、V06-01](../DEVELOPMENT_PLAN_V0.6.md) 与 [ADR-043](../decisions/ARCHITECTURE_DECISIONS.md) 定义新 profile 的设计方向，不修改旧 M00/旧 ABI 的行为。M5 仍独占内存注册/授权、job 接纳与回收；在冻结新合同后 M6 才能作为专属 DataMover 的唯一 CMD/STS owner，M7 完成矩阵布局及输出写回，M8 保持原 INT8 语义。禁止旧 DMAEngine 与 PL 控制同一实例。新 descriptor/寄存器/ABI、真实停写与 completion、cache mapping、合法地址范围、原子发布、错误/取消等在 V06-01 联合冻结，同步 M5/M6/M7 规格与追踪；冻结前不能启用新路径。旧 Simple/BTT19 与 audio profile 保留原所有权和门槛，新增候选 deployable=false，全部新增验收 NOT_RUN。

### V06-01 独立 matrix profile（v1 开发接口冻结）

仅经独立 profile 提交固定 projection job；提交 ABI、寄存器与 BD 身份见 v1 合同。[合同与开放项](implementation/M5_M6_M7_MATRIX_JOB_V1.md)
