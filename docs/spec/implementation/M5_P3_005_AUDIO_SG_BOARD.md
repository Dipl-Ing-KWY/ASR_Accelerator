# P3-005 独立 Audio SG 合成 PCM 板级探针

> 2026-11-24 · `m5-audio-sg-board-synthetic-v1` · test-only · `deployable=false`
>
> 首轮使用独立 HP1 / S2MM SG DMA 和有限合成 AXIS32 源，执行两个串接的描述符批次，保留一个 CPU lease，再停止并进入新 capture epoch。Linux adapter 复用已验证的 `asr_audio_period` 核心；实际 provider、IRQ、DMA 写入及停止仍须由本板测取证。

导航：[M00](../00_INTERFACE_CONTRACT.md) · [M05](../05_SHARED_MEMORY_DMA.md) · [M5.S08](05_SHARED_MEMORY_DMA_IMPL.md#m5-s08) · [period 核心](M5_P3_005_AUDIO_SG_PERIOD.md) · [M1](../01_AUDIO_CAPTURE.md) · [M2](../02_AUDIO_PREPROCESSING.md) · [provider 审计](../../../reports/P3-005/20261124-audio-sg-provider-audit/summary.md) · [HP1 拓扑](../../../reports/P3-005/20261124-audio-sg-hp1-topology/summary.md) · [P2 ADC 证据](../../../reports/P2-001/20261121-es8388-adc-diagnostics/summary.md)

## 1. 范围与证据边界

本合同细化 M5.S01/S03/S08、M00-IF-002/003/015、M00-ERR-003、M05-TM-004/009、M05-ERR-001/201，以及 T-DMA-03/04 的有限板测子项。首轮必须证明真实 SG 描述符与 payload 均到 HP1、按 expected sequence 授予 lease、CPU_OWNED 不覆写、批间显式重挂、旧 lease 在新 epoch 中继续占有原 slot，以及实际停止和引用释放。

本轮不接 ES8388/I²S，不测连续 MIC、过量/溢出、音频与推理并发、正常 EOF、生产 file/mmap/close、长时间环形复用或人为 provider 挂死。短 TLAST、错误长度及真实 residue 的故障分支留待独立扩展；不能从正常 residue=0 推定短包已验。P2 的 ADC→PL 短样本证据、宿主 period 核心通过和本拓扑 BD 校验均为前置证据，不能替代本轮 DMA→DDR 验收。实际 M1 AudioControl 与 M2/M4 discontinuity/reset 握手仍按父合同实施，本测试 GPIO 不能成为未经评审的生产 CSR。

新建测试 fixture 与 adapter，不改已发布的 `navigator_m6_joint_*` 构建路径、旧 M6 探针或正式 staging UAPI。板级集成负责人独占板操作，只临时加载匹配的 bitstream/overlay，保留可恢复的旧固件和原始失败记录。

## 2. 单一合成 profile 与固定板级拓扑

唯一 fixture 数据源为 `configs/verification/audio_sg_board_synthetic.json`。功能方维护 schema、生成入口与 `audio_sg_board_params_pkg`；RTL、wrapper、BD/DT 参数和 C 测试常量由该 profile 派生并记录 SHA-256。验证方按本文公式独立推导 payload 与状态预期；不能把 RTL 导出的实际数据当 Golden。profile 标明 `deployable=false`、版本和所有派生产物的来源 hash。测试包 `BUILD_ID=0xF5000501`，FPGA Manager 文件名为 `navigator_audio_sg_probe.bin`，对应 `navigator_audio_sg_probe.bit` 的受控转换产物。

| 项目 | 本轮固定值 / 判据 |
|---|---|
| 器件 | 领航者 XC7Z020CLG400-2，已有 PS / 1 GiB DDR 配置 |
| period / pool | P=64 样本，256 B/period；N=4；min_ready=2 |
| PCM | 24-bit signed，符号扩展至 32-bit little-endian 容器；metadata `sample_rate_hz=48000` |
| 采样时间含义 | 源是 AXIS burst，48000 仅为合成 metadata 标签；没有 48 kHz 物理节拍或实测音频速率声明 |
| 时钟 | 既有 FCLK0=100 MHz 选择；GP0、HP1、音频 DMA 的 AXI-Lite/SG/S2MM 时钟、音频互连、GPIO、source 同域 |
| 音频 DMA | AXI DMA 7.1，SG=1、MM2S=0、S2MM=1、Micro=0、DRE=0、`c_sg_include_stscntrl_strm=0`；AXIS=32、S2MM memory=64、address=32、BTT=16 |
| DMA control | GP0 `0x40410000`，64 KiB；仅 DMAEngine provider 写 |
| 描述符/PCM DDR 路径 | `M_AXI_SG` 和 `M_AXI_S2MM` 各接音频 data interconnect，再共同到 `PS S_AXI_HP1`；两地址空间均为 `[0, 0x40000000)` |
| 音频 IRQ | `IRQ_F2P[3]`，GIC interrupt 64，DT SPI 32，即 `<0 32 4>`；Linux IRQ 动态解析 |
| fixture GPIO | GP0 `0x43C20000`，64 KiB，双 32-bit channel、无 IRQ |
| 既有加速器 | 继续 HP0；DMA `0x40400000`、M6 `0x43C00000`、M6 fixture `0x43C10000` 及其 IRQ 不改 |

100 MHz、P、N、Fs 和容量均是本测试选择，不冻结生产值。HP1 地址映射已通过离线检查；新 wrapper 的综合、实现时序、实际 overlay、provider 绑定与板测状态分别记录。

```text
PS GP0 ── control interconnect ── Audio AXI DMA AXI-Lite
                             └─ Audio fixture AXI GPIO
Audio synthetic AXIS32 ────────> Audio DMA S_AXIS_S2MM
Audio DMA M_AXI_SG ────┐
Audio DMA M_AXI_S2MM ──┴─ audio data interconnect ──> PS HP1 ──> DDR
Audio DMA s2mm_introut ─────────────────────────────> IRQ_F2P[3]
```

音频 DMA / data interconnect 使用独立 `audio_reset` 的 reset 输出，FCLK/global reset 来源与已有 PS 配置一致。GPIO bit0 **只复位 synthetic source**，不能连到 `audio_dma/axi_resetn`、HP1 interconnect、M6、HP0 或 PS global reset。音频 DMA 的运行期停止/内部 reset 由其 provider 独占执行。局部恢复不得写 M6 COMMAND、M6 GPIO 或复位加速 DMA；前后读回的 M6 fixture/身份可作为静态隔离见证，不冒称并发加速作业已验。

## 3. GPIO 与源的精确接口

模块名为 `audio_sg_synthetic_source`，无可变生产参数：

```systemverilog
module audio_sg_synthetic_source (
    input  wire        clk_audio,
    input  wire        rst_audio,
    input  wire [31:0] probe_control,
    output wire [31:0] probe_status,
    output reg  [31:0] m_axis_tdata,
    output wire [3:0]  m_axis_tkeep,
    output reg         m_axis_tlast,
    output reg         m_axis_tvalid,
    input  wire        m_axis_tready
);
```

全部状态在 `clk_audio` 上升沿更新。`effective_reset = rst_audio | probe_control[0]`，同步高有效，最高优先。`rst_audio` 接独立 `audio_reset/peripheral_reset`。GPIO 及其 GP0 控制口不受 bit0 局部 reset，避免无法解除复位。TKEEP 恒为 `4'hF`；TDATA/TLAST 只在 TVALID 时有传输含义。

AXI GPIO 配置：`C_IS_DUAL=1`、`C_GPIO_WIDTH=32`、`C_ALL_OUTPUTS=1`、channel1 默认输出 0；`C_GPIO2_WIDTH=32`、`C_ALL_INPUTS_2=1`，无 GPIO interrupt。软件只用完整 32-bit `writel` 写 `GPIO_DATA +0x00`，读 `GPIO2_DATA +0x08`。控制字以软件 shadow 构造，不读 GPIO_DATA 做 RMW。PG144 规定输出位读回零，故真实 reset/状态反馈来自 channel2 输入。[PG144 GPIO_DATA](https://docs.amd.com/r/en-US/pg144-axi-gpio/AXI-GPIO-Data-Register-GPIOx_DATA)

| CTRL 位 | mask | 语义 |
|---|---|---|
| 0 | `0x00000001` | SOURCE_RESET，高有效，仅源 |
| 1 | `0x00000002` | STOP，高有效电平；本次 reset 周期内 sticky 停发 |
| 2 | `0x00000004` | GO toggle；与 accepted_GO 不同才构成新请求 |
| 5:3 | `0x00000038` | packet_count，合法 1..4 |
| 13:6 | `0x00003FC0` | first_sequence，0..255 |
| 21:14 | `0x003FC000` | epoch_seed，1..255 |
| 31:22 | `0xFFC00000` | 保留，合法 GO 时必须为零 |

| STATUS 位 | mask | 语义 |
|---|---|---|
| 31:20 | `0xFFF00000` | 固定 `0xF5500000`，独立 fixture 类型身份 |
| 19:17 | `0x000E0000` | completed_packets，已 fire 的 TLAST 数，0..4 |
| 16:8 | `0x0001FF00` | accepted_beats，实际 TVALID&&TREADY 数，0..256 |
| 7 | `0x00000080` | accepted_GO，仅合法接受命令时更新 |
| 6 | `0x00000040` | 当前输入 TREADY，组合观察 |
| 5 | `0x00000020` | 当前输出 TVALID |
| 4 | `0x00000010` | QUIESCENT：不会提供新 beat，可能仍有此前 held VALID |
| 3 | `0x00000008` | FAULT，sticky，只有 reset 清除 |
| 2 | `0x00000004` | DONE，仅全部指定 packet 正常 fire 后置 1 |
| 1 | `0x00000002` | BUSY，正常命令尚未完成 |
| 0 | `0x00000001` | effective_reset 实际反馈 |

STATUS bit6 是 live input，因此 reset/idle/DONE 的比较均 mask 掉该位；不能对整个状态字生硬要求常数。GPIO readback同时用于控制写入的 MMIO ordering；CPU 继续轮询到预期已寄存状态，不把刚写后的单次采样当已跨越一个 source clock 的证明。

## 4. 波形、命令边沿与独立 oracle

合法 GO 同时满足：当前正常 idle（无 BUSY、FAULT、sticky STOP），STOP=0，packet_count=1..4，epoch_seed 非零，保留位为零，且宽算术 `first_sequence + packet_count - 1 <= 255`。等价检查为 `first_sequence + packet_count <= 256`；255+1 合法，255+2 非法。接受时锁存 count/first/seed，accepted_GO 更新，两个计数清零，BUSY=1、DONE=0、QUIESCENT=0，并在该边沿后立即提供首 beat。首个 fire 最早发生在随后一个上升沿，不能把 GO 接受与首次 fire 记成同一边沿。

GO 位不变时改 count/first/seed 只是修改 GPIO shadow，不生成请求、不改已锁存 batch，也不置 FAULT。busy 时新的 GO 或任意非法 GO 置 sticky FAULT，accepted_GO 保持旧值，BUSY=0、DONE=0、QUIESCENT=1，禁止生成下一 beat。已呈现的 VALID/TDATA/TLAST 继续保持至 fire 或协调 reset；若错误边沿恰有 fire，该 beat 仍计入两个实际计数，然后清 VALID。改回合法 CTRL 不清 FAULT，必须 reset。

每拍优先顺序为 reset、STOP/已 sticky STOP、已 FAULT、新请求校验、正常运行。STOP 与新坏 GO 同拍时 STOP 优先，不因该 GO 新置 FAULT；原有 FAULT 保留。STOP 置 sticky STOP，BUSY=0、DONE=0、QUIESCENT=1，不再生成新 beat；已呈现的 stalled beat 不得撤回。该 beat 后来 fire 仍计 accepted_beats，若其 TLAST=1 也计 completed_packets，但 DONE 保持 0。STOP 解除不能恢复或接受 GO。FAULT/STOP 下已经没有 VALID 时，后续不再提供数据。

除 reset 外，任何边沿若此前 TVALID&&TREADY，均按真实 fire 计数；STOP/FAULT 不得把已经发生的传输从诊断中抹掉。reset 是协调硬复位边界：一拍后 VALID/BUSY/DONE/FAULT/accepted_GO/两计数为 0，QUIESCENT=1，停发 latch 清零；TDATA/TLAST 置 0。reset 期间不接受 GO、不统计跨 reset 的残留拍。软件解除局部 reset 时使用 CTRL=0，避免 GO=1 在释放后隐式发起新命令。

正常运行只在 fire 后推进 sample index；i=63 的 beat 携带 TLAST=1。非末 packet 的 TLAST fire 后，下一周期无 bubble 地提供下一 sequence 的 i=0；全部 packet 的最终 TLAST fire 后 VALID/BUSY=0、DONE/QUIESCENT=1，计数保持到 reset 或下一合法 GO。只需保持一个输出 beat，持续背压不丢样、不改变索引、不触发 overflow。此有限合成源不是自由运行 ADC 或生产 FIFO。

每 packet 64 个样本。令 `e=epoch_seed`，`s=first_sequence+packet_index`，`i=0..63`：

```text
raw24 = ((e << 16) | (s << 8) | i) XOR ((i & 1) ? 0x800000 : 0)
word32 = raw24 | ((raw24 & 0x800000) ? 0xFF000000 : 0)
DDR byte[4*i+k] = (word32 >> (8*k)) & 0xFF, k=0..3
```

所有中间计算先用无符号至少 32-bit，e/s 在上述范围内。该公式交替覆盖正负符号扩展，并将 seed、sequence、sample index 编入数据。例如 e=1/s=0 的 i=0/1 为 `0x00010000` / `0xFF810001`；e=2/s=0 为 `0x00020000` / `0xFF820001`。epoch_seed 是本小型 fixture 的数据标签，不替代 core 的 u64 capture_epoch；两者由测试 manifest 明确映射 1→1、2→2。

派生检查向量：第一轮命令 `GO=1,count=4,first=0,seed=1` 为 `0x00004024`；局部 reset 写 1 再写 0；第二 epoch 的 `GO=1,count=2,first=0,seed=2` 为 `0x00008014`。正常四包最终 STATUS 除 bit6 为 `0xF5590094`，正常两包为 `0xF5548094`。这些值用于发现 profile/生成错误，独立验证仍按位定义计算。

## 5. 固定 provider、设备树与对象身份

固定运行目标为 Linux `6.12.40-xilinx-g31626ef92ff1`、ARM32，kernel commit `31626ef92ff11f9d3dee01926720572666fcc65a`；provider `xilinx-vdma`，compatible `xlnx,axi-dma-1.00.a`。本地审查源码 `build/board/p3_001_boot_image_audit/xilinx_dma.c` SHA-256 为 `62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b`。变更 provider 后重新审查，不能只保留模块名就继承此结论。

独立 consumer compatible 使用 `asr,navigator-audio-sg-test-v1`；唯一 reg 为 GPIO `0x43C20000/0x10000`，`reg-names="fixture"`；`dma-names="s2mm"`，`dmas=<&audio_sg_dma 1>`。仅有 S2MM 仍使用 specifier 1：固定 provider 从 `max_channels/2` 分配 S2MM id，不把单向候选误写为 0。consumer 同源 metadata 为 `firmware-name="navigator_audio_sg_probe.bin"`、`asr,build-id=<0xF5000501>`、`asr,profile-id="m5-audio-sg-board-synthetic-v1"` 和 `asr,profile-sha256` 字符串；模块核对这些声明与生成头。此处 firmware-name 是本 consumer 的预期包声明，不授权驱动自动重编程 FPGA。硬件 STATUS 只证明 F55 fixture 类型，不能从 DT 的 BUILD_ID 宣称硬件读回了完整 build 版本；还必须保留实际加载链与 bit/bin/hash。

audio_sg_dma 节点为 `0x40410000/0x10000`、`#dma-cells=<1>`、addrwidth=32、sg-length-width=16、include-sg；子节点 compatible `xlnx,axi-dma-s2mm-channel`、interrupt `<0 32 4>`、dma-channels=1，stream datawidth=32。三路 clock 名为 `m_axi_sg_aclk`、`m_axi_s2mm_aclk`、`s_axi_lite_aclk`，均引用运行 PS 的同一 FCLK0；不要求不存在的 MM2S clock。不配置 DRE、Micro、cyclic 或 AXIS control/status stream。BD必须显式写 `CONFIG.c_sg_include_stscntrl_strm=0`，并检查生成HDL的 `C_SG_INCLUDE_STSCNTRL_STRM=0`；不能只把S_AXIS_STS.TVALID接0，否则硬件可能已写payload却仍等待status而不完成BD。DT 中 SG 标记只是配置来源，运行 `S2MM_DMASR.SGIncld=1` 才是必须读回的硬件模式见证。

测试模块名 `asr_audio_sg_probe.ko`，以 platform_driver 独占 consumer；不能由通用 GPIO 驱动同时绑定其 MMIO，也不能抢占已被其它客户端申请的 DMA channel。通过 `dma_request_chan(dev,"s2mm")` 申请唯一 channel，核对解析出的 provider OF node、compatible、driver、resource base/size、specifier 和方向；不能只核对通道字符串或找到任意 `DMA_SLAVE` 就运行。Linux IRQ 通过同一 provider S2MM child 的 OF interrupt 解析，不用 DT SPI32 充当 Linux IRQ32。provider 自己拥有 DMA IRQ handler，consumer 不清 DMA IRQ、不替换 handler。

payload 使用 `dmaengine_get_dma_device(chan)` 对应的同一 DMA device 分配 coherent 内存并保留 device 引用，free 使用相同 device；不把消费 platform device 的地址域偶然相同当通用保证。每 slot 320 B：前 32 B guard、payload 256 B、后 32 B guard。所有实际 DMA payload 地址为 allocation DMA+32，检查 8-byte 对齐、长度 256、32-bit 可表示且整个 allocation 位于已映射 1 GiB DDR 窗口；不把 32-bit stream 的 4-byte 对齐误当 memory64/DRE0 的充分条件。四 slot 合计 coherent allocation 1280 B，另列 provider 描述符池、contexts、工作对象，不把这 1280 B 当全部 DMA 内存。

初始化每 slot 两端 guard 为单字节 `0xA0+slot`，未使用的 slot3 整个 320 B 均填 `0xA3`；其它 payload 初始化为 `0xC0+slot`。每次合法重新 queue 前才允许更新 AVAILABLE 且 descriptor_ref=0 的 payload 初值。绝不填充或修改 QUEUED/DEVICE/COMPLETE/CPU_OWNED 内容。slot handle/generation 在 allocation 生命周期内不变，core 的 payload offset=0 映射到 allocation+32，旧 lease 持原 handle/generation/serial。

每 period 一个 `dmaengine_prep_slave_sg` transaction、一个 DMA segment、长度 256；不把两个 period 合成一个只有末尾 callback 的 transaction。coherent payload 已有 DMA handle，不对该 handle 再做 streaming map；此固定 adapter 可以用初始化的单项 scatterlist 登记 `sg_dma_address/len`，其合法性依据固定 provider 只读取已映射地址与长度的实现。若改为 streaming allocation，必须改用同一 DMA device 的 mapping/sync/unmapping 生命周期并另行验证，不能混用两套所有权操作。

## 6. 批间静止、提交和完成事实

固定 provider 在 start_transfer 中一次取全部 pending descriptors，将 coalesce 设为 pending 数，并把末 segment 写 TAILDESC。完成 IRQ 又会在安排 callback tasklet 前启动新的 pending batch。因此在当前批尚有执行、IRQ 或 callback 时调用 submit，可能在调用方尚未写完 cookie/DEVICE 前被旧 IRQ 启动。本轮禁止 live append，不能依赖“调用方还没 issue”推导安全。

每批严格两条 descriptor。仅在初始完全停止状态或下述批间屏障后创建下一批。依次 core.queue→建立不可变 callback context→prep/安装 callback_result→submit→校验 cookie→core.bind_cookie；全部两条均绑定后，逐条 core.device 取得许可，再调用一次 issue_pending。任何一步失败都进入恢复，不只释放尚未 issue 的逻辑 slot。context 固定持 pool 引用、完整 period id 和 cookie；不在 callback 查“当前 slot 的最新 epoch”来补身份。provider 可能在 issue 返回前回调，所以 DEVICE 和 context 必须预先可见。

prep 返回后、submit 前可复制此固定 provider 的 `desc->phys` 供诊断；一 period 一 segment 时它就是该 BD 地址。submit 后 descriptor 所有权归 provider，不再解引用该指针。每批记录两份 BD DMA 地址和 S2MM CURDESC/TAILDESC；检查地址非零、64-byte 对齐、32-bit 可表示及 TAILDESC 等于本批第二 BD。允许 provider 在退役后复用 BD 存储地址；不同 batch 的身份依靠新 cookie/id，不能要求 BD 地址必定不同。CURDESC 为瞬时诊断，不强求读取时仍等于首 BD。通用提交所有权说明见 [Linux DMAEngine API](https://docs.kernel.org/driver-api/dmaengine/client.html)，硬件 tail pause 语义见 [PG021 Descriptor Management](https://docs.amd.com/r/en-US/pg021_axi_dma/Descriptor-Management)。

可读的 S2MM 寄存器为 CR=`+0x30`、SR=`+0x34`、CURDESC=`+0x38`、TAILDESC=`+0x40`。CR RUN=`0x1`、RESET=`0x4`、coalesce=`0x00FF0000`；SR HALTED=`0x1`、IDLE=`0x2`、SGIncld=`0x8`、AXI DMA error bits=`0x00000770`、IRQ pending=`0x00007000`。consumer 只读这些 MMIO，不写 CR/SR/TAILDESC/BTT，也不读 Simple LENGTH 当 SG 实际字节数。

首次 GO 之前两条 descriptor 已 issue，读回 CR RUN=1/RESET=0、coalesce=2，SR SGIncld=1/HALTED=0/IDLE=0/无错误，TAIL 正确。source 此时仍没有 VALID/fire；core.run 的 DMA_ARMED、SOURCE_CONFIGURED、CONSUMER_READY 三项只由对应真实准备事实授予，然后才写 GO。可先写 GO=accepted_GO 的配置 shadow，但不能提前改变 GO。GO 写后见证 accepted_GO 已匹配且无 FAULT；输出可能已完成，不要求软件一定捕获 BUSY=1 瞬间。第二批接续已经受背压的同一次源命令，不再调用 GO；其 issue 后可以立刻完成，因此不强求软件抓到 IDLE=0 瞬间，依靠预先 cookie/DEVICE、一次 issue、tail/coalesce 和完整完成事实验收。

callback 只登记不可变事实并唤醒，不阻塞等待、不重挂、不释放其它 context。每个真实 callback_result 必须存在，记录 result/residue、cookie tx_status 和 CR/SR。健康值是 `DMA_TRANS_NOERROR`、0<=residue<=256、actual=256-residue=256、cookie `DMA_COMPLETE`；error/短包立即作废当前 epoch。完成时观察到 IDLE=1 是正常，不能把它判为 armed 丢失；完成登记使用 `asr_audio_period_complete`，随后 acquire 只按 expected sequence。DMA coherent 不代表不需要发布顺序：真实完成后用适当 DMA/CPU ordering，再读 payload；锁/唤醒采用 release/acquire 等价同步。

批间屏障必须同时满足：

1. 本批两条 callback 均记录健康完整事实，全部 cookie COMPLETE，source 处于规定的有限背压或命令 DONE；没有本批外的 QUEUED/DEVICE/pending transaction。
2. SR SGIncld=1、IDLE=1、无 error；CR RESET=0，读取并保存 CURDESC/TAILDESC/coalesce。此处允许 RUN=1，IDLE **不是**全局停止/释放证明。
3. `synchronize_irq` 同一 S2MM Linux IRQ，再 `dmaengine_synchronize`，等待本批 client callback/context 执行引用退出；复读 SR 无 pending IRQ/error、仍 IDLE。若出现新事实，重新核对，不能边同步边创建下批。
4. 退役本批 descriptor obligation/context，逐 slot 验证无 descriptor_ref。CPU lease 独立保留，不能因 callback 已同步而释放它。

固定 provider 的 synchronize 只有 tasklet_kill；本处是已证明该批完成、无新描述符及未决 IRQ后的 provider-specific drain。该 API本身不停止硬件，也不是在任意 provider 上都可直接套用的批间屏障。屏障不成立时停止/报告失败，不退回在途 append 来“让测试继续”。

## 7. 最小板测阶段与 lease 证据

本测试的 core 配置为 N=4/P=64/Fs=48000/W=24/min_ready=2、recovery_budget_ns=1000000000。每个等待阶段有 2 s 单调时钟预算；超过则测试失败并进入停止恢复。计时不是产能/实时 deadline 验收。测试 executor 与 10 ms 监督 tick 分离，监督不得排在可能阻塞的同一工作队列或持有其长锁。

| 阶段 | 真实动作与必须观察的结果 |
|---|---|
| PRECHECK | 核对运行身份、provider、HP1 配置来源、GPIO ID；无在途时 source reset 写1/读反馈/写0/读状态，确认 VALID/BUSY/DONE/FAULT/ack/counts=0、QUIESCENT=1；IRQ资源和空账本已建立 |
| E1_ARM | begin_epoch(1)，slots0/1 分配 seq0/1，两条256 B descriptors，bind/device/issue；记录 ARM和尚无source数据，再 core.run 和 `CTRL=0x4024` |
| E1_A | 只处理首批两条，acquire 顺序0/1，逐字节核对。保留 slot0/seq0 的真实 CPU lease 和256 B私有快照；归还 slot1。无其它pending描述符 |
| BACKPRESSURE | 同一次四包命令仍 BUSY=1/DONE=0/FAULT=0；实际看到 VALID=1/READY=0。accepted_beats 在128..255，completed_packets 至少2且小于4；允许DMA在无新BD时预吃若干beat，不要求恰停128。取得两次间隔至少1 ms的稳定受阻快照，beat/packet计数不变且无新callback；核对held slot0与slot3仍不变 |
| E1_BARRIER | 执行第6节屏障和旧context退役；此时只剩slot0的CPU lease。对slot0调用一次core.queue必须BUSY且不产生真实descriptor，记录受保护的拒绝 |
| E1_REQUEUE | 仅slots1/2以新seq2/3、新cookie挂第二批；全部bind/device后issue，接续已有held beat，不写CTRL/不再GO。两条健康callback、ordered acquire/release后，source正常DONE，计数256/4。slot0与slot3保持；第二批也执行屏障 |
| E1_STOP | 使epoch1失效、源STOP、真实DMA terminate/drain/stop读回，随后source局部reset，提交全部stop proofs。core进入STOPPED，旧slot0仍CPU_OWNED/lease_refs=1，release_allowed=0，其它三个slot可供下个epoch |
| E2_ARM | 保留同一slot0 allocation/lease，begin_epoch(2)；slots1/2的seq重新为0/1，ARM之后GO2 seed2，即CTRL=0x8014。旧slot0不能入新批 |
| E2_DATA | 两条健康callback，ordered metadata epoch2/seq0,1/first_sample_index0,64；逐字节oracle seed2。source计数128/2并DONE。核对旧slot0仍与epoch1快照相同，slot3未变。此后才归还旧完整lease key，要求OK且lease_refs归零 |
| CLEANUP | 全部当前lease归还，close/停止/同步/证明、core CLOSED且release_allowed=1；释放真实contexts、channel、四allocations及工作引用，确认账本归零，再发布PASS；正常可卸载 |

第一、二批之间刻意不停止或 reset DMA/source，以保留 source 正在等待的同一 sequence。第一 epoch 的停止/新 epoch 恢复才运行完整 stop sequence。四包输出不足以填满无新 BD 的 DMA 内部空间时可能观测不到所需背压；这种实测结果必须保留并报告该背压子项未通过，不能只凭“没挂更多desc”标记背压PASS。不得通过增加无限数据或改为live append掩盖候选不符。

CPU lease 内容比较只能在该 slot 的 CPU_OWNED 期间执行。顺序为 acquire→复制对照→保留/归还；不能在 DEVICE 状态偷读 payload 作为进度。整个测试共实际提交6条 period descriptor、接收6个完整period，共1536 B健康payload；epoch1发256 beats，epoch2发128 beats。slot0保留贯穿第二批、停止、source reset和新epoch DMA；slot3永不提交。旧lease归还验证原完整identity，不将其epoch改写为2。真实回调乱序是否出现以日志记录；按序发布能力已有宿主证据，不伪造板上乱序。

## 8. 停止证明、局部恢复与引用保留

停止先在短 pool guard 内封闭新 queue/device/GO/issue 许可，调用 core.invalidate/close 并锁定一位停止负责人。已授予的副作用许可由同一 executor 退出；guard 不跨 provider 操作或同步等待。监督继续独立 tick。软件 STOP shadow 置bit1后读回 source QUIESCENT；held VALID 允许仍为1，此时不能先reset源来假装stream已清。

随后由停止 executor 调用 audio channel 的 terminate（可 terminate_async 后 synchronize，或 terminate_sync），只涉及该独立 S2MM provider；禁止直接写DMA寄存器。此固定 terminate 会执行provider内部DMA reset且可能始终返回0，返回码不等于停止证据。必须实际读回 CR RUN=0/RESET=0、SR HALTED=1、SGIncld=1、无错误，并同步实际S2MM IRQ及provider tasklet、确认所有client callback执行引用退出；记录读回时间和值。HALTED证明与健康批间IDLE不同。

在确认DMA不再写、旧执行者不再issue后，GPIO写1仅reset源；读STATUS确认bit0=1及一拍后VALID/BUSY/DONE/FAULT/ack/counts=0，再写0并确认bit0=0/QUIESCENT=1和相同零状态。本测试无外部音频FIFO；provider内部reset清其DMA缓冲，source reset清唯一heldbeat/半packet。只有两者均有事实才给STREAM_CLEAR；仅QUIESCENT或VALID=0不等于DDR安全。

core stop proof映射：DMA_QUIET=实际DMA停止读回；SOURCE_QUIET=已接受sticky STOP/无新beat；STREAM_CLEAR=provider内部reset完成且source复位后无残留；CALLBACKS_DRAINED=IRQ/tasklet和client上下文都退出；EXECUTOR_QUIET=无已许可动作、复制者或停止前副作用未退出。全部proof可累计，必须在与监督共用的pool锁内提交即时单调时间，不能用旧时间规避恢复期限。已经到OFFLINE时迟proof只提供资源清理依据，不自动恢复健康或启动新epoch。

provider reset后若释放并重新申请channel以恢复配置/IRQ使能，顺序为：旧DMA已证明停止→全部callback/context已同步→记录provider和device引用→release channel→按相同OF身份重新request/configure→核对SG模式/IRQ enable及source仍无数据→新epoch准备。保持旧CPU lease时不得因此free其coherent allocation或丢失原DMA device引用。也可在固定provider确认重新配置足够时保留channel；具体实现须记录采用分支和实际ARM成功，不能凭terminate返回0臆测下次IRQ已可用。

`release_allowed` 只是core全局证明，真实allocator还须确认lease/descriptor/context/executor/observer引用均已退出。旧CPU lease不因reset失效其归还权；没有lease的slot可在STOPPED且min_ready满足时进入新epoch，旧slot本身继续不可复用。

首次可能提交DMA前取得模块/pool的生存引用。任何停止或reset证明失败、provider调用未返回、引用未退出时，记录FAIL并进入隔离，保留channel、MMIO/device引用、buffers、contexts和module self-pin；达到恢复预算由独立监督记录OFFLINE。禁止返回probe失败触发devm自动释放仍被DMA引用的内存，禁止runner强制rmmod/unbind/移除overlay。正常路径只在最终全部安全清理后释放self-pin。本轮不注入这种挂死，健壮性实现与真实故障验收须分别表述。

## 9. 测试执行面与原始记录

独立platform测试驱动载入后后台执行一次固定阶段，无生产ioctl或char设备。只在模块参数 `allow_synthetic=1` 时执行，默认0拒绝；`run_id`为只读模块参数，长度8..32且仅 `[A-Za-z0-9_]+`，内核每条记录带同一run_id。probe/insmod成功仅表示已绑定和调度，不能视为测试PASS。每阶段时限、独立监督与安全清理适用于正常和失败退出。runner只在收到本run安全终结/账本归零后正常卸载；OFFLINE或无清理证明时保留现场并返回失败。

只读模块观察参数固定为 `result`（int，初始 `-EINPROGRESS=-115`，安全PASS为0，失败为负errno）、`completed`（bool，唯一测试终结决定后为1）、`safe`（bool，仅实际cleanup/所有账本归零后为1）、`quarantine`（bool，无法证明安全/OFFLINE时sticky为1）。正常卸载要求本run RESULT/CLEANUP证据齐全且 `result=0,completed=1,safe=1,quarantine=0`。失败但确已安全清理可报告 `completed=1,safe=1,result<0` 并正常卸载；quarantine=1时runner不自动卸载，不能以迟到的safe变化把原OFFLINE改为成功。监督可在执行worker未返回时发布OFFLINE，模块pin与资源继续保留。

原始内核行前缀统一为 `ASR_P3005_SG <run_id> <event> key=value ...`。每行含单调 `t_ns`；CALLBACK另保存真实callback上下文事实的 `capture_ns`，不能用稍后打印时间替代它。身份字段用十进制u64，寄存器/地址/控制/状态用`0x`十六进制。batch固定为十进制1=E1_A、2=E1_B、3=E2_A，point使用表内小写名称。字段不可缺失后按0默认通过。可增加字段，但以下事件/内容是板级检查器的最低输入：

| event | 最少字段与数量 |
|---|---|
| CONFIG | 1行：profile_sha256、provider_sha256、build_id、firmware_name、kernel、provider、provider_of、dma_base、gpio_base、linux_irq、dt_spi=32、p=64、n=4、valid_bits=24、metadata_hz=48000、allocation_bytes=1280 |
| RESET | 初始、epoch切换、最终各记录：epoch、before、asserted、released、dma_stopped（首次无DMA提交可记initial=1）；必须按GPIO状态位核验，不以输出DATA读值代替 |
| QUEUE | 6行：epoch、batch、slot、sequence、allocation_generation、cookie、bd_dma、payload_dma、bytes=256；callback上下文固定同一identity |
| ARM | 每批1行：epoch、batch、count=2、cr、sr、curdesc、taildesc、head_bd、tail_bd、source_status、initial_source（E1_A/E2_A为1，E1_B为0）；E1_B不要求捕获忙瞬态 |
| GO_ISSUE | 仅2行：epoch、control、t_ns；在ARM及即时健康/期限检查之后、实际GPIO写之前记录该次短副作用许可 |
| GO | 仅2行：epoch、control、before、accepted；before/accepted均为完整原始STATUS，后者显示accepted_GO匹配。E1_B不得出现额外GO |
| CALLBACK | 6条健康原始事实：epoch、batch、slot、sequence、cookie、valid、result、residue、actual、tx_status、cr、sr、core_rc、capture_ns；valid=1证明实际保存了该context的callback_result事实，不能把未触发的零初始化对象打印成成功；若意外重复/旧/冲突，另外保留原始行与归类 |
| ACQUIRE | 6行：epoch、slot、sequence、lease_serial、first_sample_index、sample_count、bytes、valid_bits、metadata_hz、payload_match、guard_match |
| BACKPRESSURE | 至少2行：epoch=1、status、beats、packets、callbacks=2、held_slot=0、held_match、unused_slot=3、unused_match；两次t_ns差>=1000000且计数相同 |
| BARRIER | 每批1行：epoch、batch、callbacks=2、cr、sr、curdesc、taildesc、irq_synced=1、callbacks_synced=1、context_active=0、descriptor_refs=0；保留lease_refs |
| HOLD | 至少after_e1_b、after_e1_reset、after_e2_data三点：point、held_epoch=1、held_sequence=0、slot=0、lease_serial、held_match=1、guard_match=1、unused_match=1；slot0试queue另记QUEUE_REJECT rc=BUSY |
| DONE | 两轮各1行：epoch、status、t_ns；必须是STOP/RESET前实际SOURCE状态，mask掉TREADY后分别为F5590094和F5548094 |
| RELEASE | 6个唯一lease最终归还：epoch、slot、sequence、lease_serial、core_rc；旧epoch1/slot0必须在E2_DATA/HOLD之后归还 |
| SOURCE_STOP | 两epoch各1行：epoch、status、t_ns；写STOP后的真实SOURCE状态，QUIESCENT=1/BUSY=0/DONE=0，held VALID允许存在；必须先于STOP_RAW |
| STOP_RAW | 两epoch各1行：epoch、terminate_rc、cr、sr、t_ns；provider停止返回后的真实DMA寄存器，必须先于source RESET；RUN/RESET=0、HALTED/SGIncld=1、无错误 |
| STOP | 两epoch完整停止结果：epoch、terminate_rc、cr、sr、irq_synced、callbacks_synced、context_active、source_status、proofs、core_phase、lease_refs、release_allowed；只在RESET及全部真实证明后写proofs=31，不能预填 |
| CLEANUP | 1行：safe=1、core_closed=1、release_allowed=1、buffers=0、coherent_bytes=0、descriptor_refs=0、lease_refs=0、context_refs=0、executor_refs=0、channel_refs=0；在实际free/release之后记录 |
| RESULT | 唯一终结：result=PASS/FAIL/OFFLINE、stage、error、safe、periods=6（PASS）、bytes=1536（PASS）、deployable=0；PASS必须在CLEANUP之后 |

时序检查使用实际许可与事实时间：初始批要求 `ARM.t_ns <= GO_ISSUE.t_ns <= CALLBACK.capture_ns`。GO行是写后readback；合法硬件可能在它返回前完成，不能要求callback时间晚于GO行。已许可的GPIO写即使遇随后取消也归同一executor停机边界，不允许停止方与它并发复位。第二批没有新GO，其提交/issue与上批BARRIER的顺序独立核对。after_e1_b、after_e2_data的HOLD必须在相应BARRIER之后，after_e1_reset的HOLD在实际RESET和STOP全证明之后。停止链固定为SOURCE_STOP→STOP_RAW→RESET→STOP，不以复位后的静止状态倒推复位前已安全。

runner另存首次issue前和最终IRQ/callback同步后的 `/proc/interrupts` 原始快照；按CONFIG中的真实Linux IRQ汇总各CPU计数。三批各2、coalesce=2、irq-delay=0的成功路径要求delta>=3，不只大于0，也不强求恰3。若provider IRQ绑定/计数对象在期间重建，前后统计不可直接相减，此证据不能默认通过。每批真实callback与MMIO仍是独立必要条件。

数据原始证据不能只有 `payload_match=1`。trace v1 不分chunk，每块固定一行连续小写hex、无空格或`0x`前缀，按DDR地址递增字节顺序编码：

| event | 固定数据字段 |
|---|---|
| DATA | 每次ACQUIRE一行，共6行：epoch、batch、slot、sequence、lease_serial、offset=0（payload相对）、bytes=256、hex=512字符 |
| GUARD | 每次ACQUIRE两行，共12行：epoch、batch、slot、sequence、side=pre/offset=0或side=post/offset=288（allocation相对）、bytes=32、hex=64字符 |
| HELD_DATA | 3行：point=after_e1_b/after_e1_reset/after_e2_data、epoch=1、slot=0、sequence=0、lease_serial、offset=0、bytes=256、hex=512字符 |
| UNUSED | 2行：point=initial/final、slot=3、offset=0、bytes=320、hex=640字符 |

上述行同样具有前缀/run_id/t_ns。验证脚本独立按第4节核对全部6个period，检查每个guard字节、未用slot3的初末完整内容和3次held数据。仅CPU自己算的CRC不能替代这些实际导出。检查器拒绝缺字节、重复block/额外范围、非hex、错误大小或缺失所需阶段数据。

fixture源码仿真与板记录分别使用独立run目录，汇总marker为 `PASS: AUDIO_SG_SOURCE_CONTRACT`（RTL仿真）和 `PASS: AUDIO_SG_BOARD_OWNERSHIP`（完整本轮板合同）。board marker须由解析器核对原始数据、顺序、真实MMIO与资源账本后输出，不能仅搜索内核PASS字符串。未上板/缺残余证明/短包未测明确记录NOT_RUN，不生成board marker。

## 10. 验证分工与验收边界

RTL独立TB至少覆盖：reset/早启无数据、每个合法packet_count、seq=255/count1边界、无背压完整oracle、每拍/跨TLAST长stall稳定、正常连续多个packet、结束后合法反向GO、busy时改变shadow无影响、busy新GO、非法count/seed/reserved/序列溢出、STOP与fire同拍、STOP保留stalled末拍、STOP解除不恢复、FAULT保留held拍、STOP与坏GO优先、reset清除部分packet。检查真实fire计数和accepted_GO，不以内部FSM编码作为oracle。

Linux adapter与独立检查器按同版profile/core合同开发。宿主验证保持核心边界测试，不能用host事件替代实际SG callback。板前静态审查重点是同一provider身份、6份immutablecontext、批间无pending提交、所有副作用许可与停止排他、SG callback_result真实长度、held lease内容保护、停止寄存器及引用保留。实际实现通过时序/驱动编译后才进入板测；综合成功本身不是本合同PASS。

证据包保存需求/S/test ID、profile与生成物hash、RTL/TB/wrapper/BD/DT/bitstream/module/source hash、工具版本、vermagic、运行kernel/provider身份、加载命令与退出码、完整串口/dmesg、原始payload和解析结果；不覆盖旧run。HP1双地址空间和F2P3的来源使用已归档Tcl/raw，并核对新构建没有回退到旧HP0或错误DMA节点。

本轮通过只收敛独立合成SG所有权适配：两个批次有限背压、explicit requeue、旧lease不覆盖及新epoch首包。生产P/N/时钟/容量、持续period供给、真实MIC→DDR→WAV、音频/加速并发、溢出/discontinuity与短包故障仍为后续验收项，P3-005和T-DMA-03整体不会因本fixture完成而自动关闭。
