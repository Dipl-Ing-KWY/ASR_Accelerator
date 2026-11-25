# P2-004 M1 / M5 有限 MIC 录音与 ARM 前处理板测

> 2026-11-25 · `m1-m5-mic-finite-test-v1` · Proposed test-only 合同 · `deployable=false`
>
> 在已验证 ES8388 ADC 接收与独立 HP1 SG 路径上，先完成有限 MIC→SG→DDR→PCM/WAV→ARM32 前处理。整段录音的描述符在开始前一次预挂，BCLK 域在精确样本边界关闭接纳，已接纳样本继续排空。该实验不把真实 ADC 当作可由 AXIS TREADY 节流的合成源，也不声称连续 ring 或整个 P2-004 已验收。

导航：[M00](../00_INTERFACE_CONTRACT.md) · [M1](../01_AUDIO_CAPTURE.md) · [M2](../02_AUDIO_PREPROCESSING.md) · [M5](../05_SHARED_MEMORY_DMA.md) · [音频实施合同](AUDIO_IMPLEMENTATION_HANDOFF.md) · [period 核心](M5_P3_005_AUDIO_SG_PERIOD.md) · [合成 SG 板合同](M5_P3_005_AUDIO_SG_BOARD.md) · [ADC 实板证据](../../../reports/P2-001/20261121-es8388-adc-diagnostics/summary.md) · [ARM32 前处理](../../../reports/P2-004/20261124-arm32-preprocessing/summary.md)

## 1. 交付范围与已有事实

本片覆盖 M1.S01～S06 与 M5.S01/S03/S08 的有限接线及 M2.S01～S05 的实测输入重放，关联 T-AUDIO-02/03/04、T-DMA-03、T-PRE-01/02/03。新增测试固件、私有诊断 adapter 和读取/转换/重放程序，不修改固定模型、生产 staging UAPI 或既有 P3 合成 fixture。

P2-001 的三轮板测已经证明 18 次 Codec I²C 写有 ACK、选定 I²S 格式可得到 256 个符号扩展样本、P=64 的 TLAST 与零掉样快照；未证明已知声源响应或实际采样率。当前 `es8388_board_smoke.sv`、其 top/XDC、`audio_capture_top.sv` 的 hash 与 20261121 证据 manifest 一致。可复用配置、引脚、M1 leaf 和域复位方案，但旧 smoke 中 `dma_armed=1`、`dma_stopped=1`、`tready=1` 等测试常量必须替换为真实 adapter 事实。

P3-005 的 SG 核心和 provider 审查是前置；修正状态流配置后的C2及干净启动FINAL两轮[合成SG板测](../../../reports/P3-005/20261124-navigator-audio-sg/summary.md)已通过各三批/六period/三IRQ，其证据仍属于可背压合成源，不能代替MIC验收。P2-004 的 ARM32 前处理库已经重放合成输入，不代表旧可执行文件可直接处理 MIC：`test_capture_frontend_bridge.cpp` 固定80样本/W=8；`m2_sherpa_waveform.cpp` 固定2倍重采样/W=16。新增小型实测输入 runner 复用同一 M2 库，不能绕过其身份、长度和位宽检查，不能为了套用旧 runner 把24位数据谎报16位。

本次 PASS 分层记录：有限数字接收/所有权、相对时钟计量、已知声源响应、WAV导出、ARM前处理分别有证据。实验 profile 的有限录音通过不会自动完成正式 P2-004；持续录音、稳定吞吐、音频/推理并发、生产 P/N/FIFO/时钟、长期漂移和真实环境音质仍待验。短模式用于接线与停止自测，不以170 ms录音声称长时质量。

## 2. 两个有限模式与容量选择

同一个测试 bitstream 固定 P=4096，仅选择录音 period 数：

| 项目 | short 自测 | long 有限录音 |
|---|---:|---:|
| 每period样本 / bytes | 4096 / 16384 | 4096 / 16384 |
| period / slot 数 N | 2 | 64 |
| 总样本 L=N×P | 8192 | 262144 |
| PCM32LE payload | 32768 B | 1048576 B |
| 名义48000 Hz时长 | 0.170667 s | 5.461333 s |
| 正常DMA callback数 | 2 | 64 |
| 固定provider coalesce | 2 | 64 |

这些是 test-only 选择。16 KiB period 小于16-bit BTT上限65535，64个单segment描述符低于固定provider的512段池与255合并计数上限。`asr_audio_period_cfg.min_ready=N`，全部录音槽必须完成 prep/submit/bind/device 后才可 issue/START。首片录音期间不归还重挂、不开第二批、不改TAIL、不使用cyclic。DDR的整段容量消除了因用户消费、callback合并或Linux批间屏障而出现的描述符空窗；每个slot最多被设备写一次。

片上 CDC FIFO 初选512个 `{source_index:u64, pcm32}` 项，约6 KiB逻辑payload，另有读适配/packetizer的有限pending。该容量只吸收DDR/互连短暂背压，不保证任意OS停顿或HP拥塞。名义48 kHz下512样本约10.7 ms；必须测高水位、背压时间、drop_count和first_gap，不能把该估算写成已证明的最坏延迟。ADC继续运行时FIFO满只能drop-new并作废epoch，绝不覆盖历史数据或静默继续。若资源/时序或测得高水位不合格，保留失败证据后改变test profile重新构建，不将容量写为生产已冻结。

同源配置拟放 `configs/verification/mic_finite_board_test.json`，生成 `mic_finite_board_params_pkg`、`asr_mic_finite_board_generated.h`、BD/DT常量与测试参数，所有产物带profile hash。profile字符串为 `m1-m5-mic-finite-test-v1`；测试 IP_ID=`0x4D494346`（MICF）、ABI=`0x80000001`、BUILD_ID=`0xF2000401`、CONFIG_ID=`0xF2040001`。新固件文件名 `navigator_mic_finite_probe.bin`；不能借用 P3 合成 source 的 F55 身份。

## 3. 已验证 Codec、引脚与时钟边界

使用领航者V3.9板载MIC的已审查LIN1/RIN1差分配置；采左声道、LRCK=0、24有效位、每slot32个BCLK边沿、MSB delay=1、BCLK上升沿采样。板载MIC与Line-in是不同输入；本合同不切换输入路由、不声称Line-in通过，不用电气回环或随机ADC噪声替代实际MIC已知声源。

| 信号 | 引脚 / 方向 |
|---|---|
| sys_clk | U18，板载50 MHz输入 |
| aud_mclk | E19，PL输出 |
| aud_bclk | M18，Codec输出到PL；IBUF→BUFG |
| aud_lrc / aud_adcdat | L20 / M17，Codec输出到PL |
| aud_scl / aud_sda | E18 / F17，开漏I²C；只驱0或高阻 |

沿用已验证18次寄存器写，顺序不可随意重排：

```text
02:F3 04:C0 19:36 08:84 2B:C0 00:05 01:40 03:00 09:44
0A:F0 0B:02 0C:00 0D:02 18:02 10:00 11:00 0F:30 02:55
```

Codec 7-bit I²C地址为0x10；R08=84选择MCLK/4的BCLK，R2B=C0选择ADC作为共享LRCK源，R0C=00保留LADC/RADC路由。此前R2B=80收到零样本的失败记录保留。DAC模拟输出保持原验证配置的断电/静音，不新增播放侧Codec配置。

首片复用50 MHz域的I²C时序：250 cycles四分之一周期，即50 kHz SCL，结束后等待5,000,000 cycles（100 ms）再放行采集域reset。每笔ACK及最后完成位置可观察；NACK、总线忙不退或超期使CONFIG失败且不允许DMA START。控制事实经请求/应答CDC传给100 MHz域；若实现改用FCLK执行I²C，必须同步将divider/settle计数按100 MHz生成并重新验证，不把旧计数直接迁入。

MCLK保留50 MHz输入的Clocking Wizard/MMCM候选：M=61、D=3、输出除数82.75，配置推导为约12.28600 MHz，Fs推导约47992.2 Hz。请求值12.288 MHz不是实际实现值；20261121的XCI和route时钟报告已经显示这一差异。MMCM lock只证明锁定，不能证明绝对音频频率。

音频DMA/控制/AXIS仍用PS FCLK0，名义100 MHz。它与产生MCLK的板载50 MHz/MMCM域分开，作为平均采样率的独立参考；运行记录 `clk_get_rate` 和PS时钟配置。其标称频率也有参考振荡器误差，所得结果称“相对FCLK的实测”，不声称校准仪器级绝对精度。

M18是普通I/O，保留仅该IBUF→BUFG网的 `CLOCK_DEDICATED_ROUTE FALSE` 例外和来源，不广泛豁免DRC。沿用并重新评估原BCLK 300 ns约束、相对下降沿输入delay max40 ns/min−2 ns；新设计必须分别约束50 MHz、MMCM输出、外部ADC BCLK、FCLK0及CDC边界，报告setup/hold、CDC和DRC。旧smoke的时序通过不覆盖新PS/HP1集成。

Codec I²C由该测试fixture唯一控制。载入前核对Linux/其它PL驱动没有同时拥有同一Codec或I²C引脚；不得与现有ASoC控制器并写。未授权更换输入、焊接、跳线或外接信号发生器不属于首片进入条件。

### 3.1 独立 `es8388_capture_init` 小片

本小片仅抽取50 MHz域的固定Codec初始化，不含MCLK发生器、I²S、DMA、AXI-Lite或Linux。保持旧 `pl/tb/audio/es8388_board_smoke.sv` 和旧构建入口不变；来源SHA-256为 `119344307a17b139cfa1c6b2d8d5c6247765a43fbed96318b63c3f03d22f5ef9`。18写序列、0x20地址byte及100 ms稳定等待来自旧实板路径；新增明确start握手、有界等待和独立诊断，不把抽取后的模块自动算作新板测通过。

模块名 `es8388_capture_init`，全部逻辑和输出属于输入 `clk` 的50 MHz域：

| 参数 | 板级默认cycles / 含义 |
|---|---|
| QUARTER_CYCLES | 250；标称每bit四个quarter，即50 kHz SCL |
| SETTLE_CYCLES | 5000000；最后成功寄存器STOP后100 ms |
| BUS_FREE_TIMEOUT_CYCLES | 5000000；每次交易开始前等总线空闲，100 ms |
| SCL_HIGH_TIMEOUT_CYCLES | 50000；TRANSFER内释放SCL后等同步高，1 ms |
| STOP_TIMEOUT_CYCLES | 50000；从进入STOP起的完整清理预算，1 ms |
| TOTAL_TIMEOUT_CYCLES | 50000000；从start握手起、尚未发生首错的整个正常初始化预算，1 s |

各参数为可表示的正整数，QUARTER_CYCLES>=2，计数比较/加法不得因位宽截断回绕；可故意配置不够完成初始化的较短预算用于失败验证。缩时快仿推荐Q=4、SETTLE=16、BUS=128、SCL=64、STOP=128、TOTAL=100000；其PASS不替代板级divider/100 ms时序证据。

```systemverilog
module es8388_capture_init #(
    parameter integer QUARTER_CYCLES = 250,
    parameter integer SETTLE_CYCLES = 5000000,
    parameter integer BUS_FREE_TIMEOUT_CYCLES = 5000000,
    parameter integer SCL_HIGH_TIMEOUT_CYCLES = 50000,
    parameter integer STOP_TIMEOUT_CYCLES = 50000,
    parameter integer TOTAL_TIMEOUT_CYCLES = 50000000
) (
    input  wire        clk, rst_n, start_valid,
    input  wire        scl_in, sda_in,
    output wire        start_ready,
    output wire        scl_drive_low, sda_drive_low,
    output wire        busy, done, ready, fault, stop_completed,
    output wire [3:0]  fault_code,
    output wire [5:0]  ack_count,
    output wire [4:0]  write_count, write_index,
    output wire [1:0]  byte_index,
    output wire [31:0] last_write,
    output wire [2:0]  phase
);
```

表中wire只表达端口，不限制内部或输出采用logic/reg。pad由外层连接 `assign aud_scl = scl_drive_low ? 1'b0 : 1'bz`，SDA同理；scl_in/sda_in读取实际pad，不能把自己的drive请求回接成输入。两路输入各经过两级同步，ACK必须观测slave实际拉低。不存在主动驱1的模式；外部上拉由板卡/BFM提供。本小片为独占单master，不增加多master仲裁、9脉冲bus recovery、Codec读回、运行时改表或自动重试功能。

rst_n低异步清状态/计数，并释放两条开漏输出；内部同步释放，至少两个完整clk边沿后才可start_ready=1。start_valid&&start_ready接受一次初始化，start_consumed锁存，本次reset周期内不再接受第二次；busy或终态持续start_valid不能重新写表。成功/失败均须新的reset及实际bus-free后重试。硬reset中途释放输出不保证形成满足I²C时序的STOP，不能计为stop_completed，也不能因此声称外部slave已复位；外部仍占线时重试应有界失败。

phase编码固定：IDLE=0、WAIT_BUS=1、TRANSFER=2、STOP=3、SETTLE=4、DONE=5、FAILED=6，7保留。它是粗粒度可观察阶段，不公开内部bit状态机。busy从接受start至终态为1，首错后有界STOP期间仍可为1。done只在DONE/FAILED为1；ready只在18项写入及SETTLE完整成功后为1，sticky至reset。ready不是ADC已RUNNING、MCLK频率正确或寄存器已读回的证明。

fault在检测到首错时即置1，fault_code在同一边沿锁定：NONE=0、NACK=1、BUS_BUSY=2、SCL_TIMEOUT=3、STOP_TIMEOUT=4、TOTAL_TIMEOUT=5。首因之后不被STOP失败或另一期限覆盖。done可以晚于fault；失败终态为done=1/ready=0/fault=1、两drive_low=0。所有终态计数、位置和last_write保持至reset。

每个寄存器独立执行START→0x20→register→value→STOP，不采用repeated START或合并自增写。write_index为0..17，byte_index为0地址、1寄存器、2值。三byte各一次ACK；只在已释放SDA、SCL高且等待未过期的合法采样点读取，0计ACK，非0（仿真含X/Z）视NACK，不能把未知输入当成功。

`ack_count`是逐byte成功ACK数0..54；`write_count`是三ACK齐全且正常STOP完成的寄存器数0..18，两者不能混同。每个健康STOP使write_count加1，同时更新 `last_write=(write_index<<16)|(register<<8)|value`；最后为 `0x00110255`。在位置(k,j)遇NACK时，ack_count应为3k+j、write_count为k，last_write仍为前一条成功项（k=0时0）；即使随后错误清理STOP成功，也不把该失败写计入write_count。故障时位置保留出错k/j；成功最终位置为17/2。

### 3.2 总线、STOP与期限的精确边沿

每次交易前进入WAIT_BUS并释放两线，连续 `2*QUARTER_CYCLES` 个clk观测到同步SCL/SDA均高才发START；任一低/未知打断该连续计数。BUS_FREE_TIMEOUT从进入本次WAIT_BUS的边沿起算。未取得总线而超时，只释放并锁BUS_BUSY，不向可能被其它设备占有的总线伪造STOP。每项独立WAIT_BUS，TOTAL预算不随下一项重置。

正常数据MSB先发。除START/STOP外，SDA只在SCL低阶段改变；slave ACK时master必须释放SDA。沿用四quarter的正常bit节拍。TRANSFER内每次释放SCL后，以实际同步高作为继续条件，允许有限clock stretch；首次确认高后至少保持一个quarter才拉低。SCL_HIGH_TIMEOUT仅用于TRANSFER等高，不对STOP重复启动另一套竞争期限；STOP有自己的完整预算。

STOP必须先将SCL拉低，再在已低期间将SDA拉低；随后释放SCL并等待实际高，至少一quarter后释放SDA。实际两线高连续一quarter后才stop_completed=1，不能仅以“已请求释放SDA”视为完成。进入下一项WAIT_BUS时stop_completed清0，表示当前/下次交易尚未完成STOP；最终正常或失败STOP结果保持。SCL/SDA永久占线使STOP超期时，驱动均释放、stop_completed=0、进入FAILED；如已有NACK/SCL/TOTAL首因则保留它，只有此前无错时才锁STOP_TIMEOUT。

设第18项健康STOP完成、write_count首次变18的边沿为E0；SETTLE从E0起算，E0+SETTLE_CYCLES才可ready=1/done=1，之前busy=1/ready=0。整个等待期间两线释放、不新增I²C交易。模拟稳定等待不会因bus已高或样本时钟出现而提前结束。

所有预算的起点边沿年龄为0，经过B个clk后的边沿年龄=B即超期，`elapsed>=budget`，不是再多等一拍。TOTAL从start握手起算，覆盖WAIT_BUS/TRANSFER/正常STOP/SETTLE；在交易中超期先锁TOTAL并进入或继续有界STOP，WAIT_BUS或SETTLE则可直接失败。首错后的STOP清理由独立STOP预算约束，TOTAL不再覆盖首因或反复重启STOP；最迟退出上界因此允许正常预算加一次STOP清理预算。

同拍优先固定为：reset；已有首错保持；新合法ACK采样点NACK；当前phase局部期限；TOTAL期限；正常ACK/STOP/SETTLE推进。ACK采样点的SCL等待必须尚未超期，所以“恰在SCL期限边沿才高”是SCL_TIMEOUT，不能绕过期限采NACK。对应边界为：

| 同拍情况 | 结果 |
|---|---|
| 合法NACK采样与TOTAL到期 | NACK，ACK数不增，进入有界STOP |
| SCL局部等待与TOTAL同时到期 | SCL_TIMEOUT，保留该首因 |
| BUS期限与刚满足free稳定条件 | BUS_BUSY，无新START/STOP |
| STOP期限与刚满足STOP完成条件 | STOP_TIMEOUT或已有首因，stop_completed=0 |
| 正常ACK=0与更高优先期限 | 不计该ACK，不推进写表 |
| 正常STOP完成与TOTAL到期 | 不计该寄存器成功；TOTAL首因并完成有界STOP清理 |
| SETTLE完成与TOTAL到期 | TOTAL_TIMEOUT，ready=0，不发布成功 |

父控制适配通过请求/应答CDC提交一次start并接收稳定结果bundle，不逐位同步write_index/计数拼成快照。CODEC_READY只由ready驱动；fault/done/位置/两种计数用于诊断。第5节CSR的18项事务计数映射write_count，逐byte ACK数另有只读字段；不能把54写成18或反向误判。

### 3.3 独立测试交付

功能与验证使用以上同一接口，验证slave按18项表和I²C实际引脚独立解码，不依赖DUT内部FSM。至少覆盖下列case，并保存命令/退出码、工具版本、源码/配置hash及原始波形或失败日志：

| case | 独立判据 |
|---|---|
| INIT-01 正常表 | 18个START/三byte/STOP交易逐bit一致，地址0x20，ACK=54、writes=18、last=00110255、无主动驱高/额外写 |
| INIT-02 SETTLE边界 | E0+S−1仍未ready，E0+S才成功；两线释放，无提前采集许可 |
| INIT-03 NACK矩阵 | 覆盖全部54个ACK位置，或逐位置参数化运行；ack=3k+j/write=k/last为前项，错误STOP不计成功写 |
| INIT-04 总线占用 | START前SCL低/SDA低，期限前释放可恢复；永久占用BUS_BUSY且无伪START/STOP；临界边沿遵守期限优先 |
| INIT-05 SCL stretch | 合法有限stretch保持DATA并恢复；永久hold锁SCL_TIMEOUT，不能一直busy |
| INIT-06 失败STOP | NACK后外部阻止STOP，首因仍NACK、stop_completed=0、两输出最终释放 |
| INIT-07 正常STOP失败 | 无旧错时STOP局部期限失败为STOP_TIMEOUT；缺SCL/SDA高证据不能假成功 |
| INIT-08 TOTAL/同拍 | WAIT/TRANSFER/SETTLE总预算与表中同拍优先；首错后的STOP预算不被反复重置 |
| INIT-09 reset | bit/ACK/STOP/SETTLE期间reset立即释放、清计数和状态；同步资格后仅在实际bus-free时重试，不能把硬reset释放当STOP |
| INIT-10 一次性start | 忙时保持valid、成功/失败后再拉valid均不重跑；reset后仅新的握手触发18项 |
| INIT-11 稳定终态 | done/ready/fault/计数/位置稳定，busy=0，两线释放；输入pad变化不自动重试 |

同拍难以定点时可用外部slave时序和参数扫描找到覆盖，不以内层状态编码替代协议期望。全模块功能仿真通过后仍需独立综合/时序与同真实Codec的板级集成；不修改旧探针来追平新测试期望。

## 4. 精确有限接纳与正常排空

新增test-only有限控制器复用 `i2s_rx`、`audio_cdc_fifo`、`pcm_packetizer` 和已验证域reset/快照思路；保持原M1生产模块行为不变。旧 `capture_lifecycle.STOP` 会立即停止packet_admit，适合中止，不能直接用作本有限录音的正常结束。

START之前，epoch、P、L、模式、计数零点和source gate在BCLK域通过稳定payload的请求/应答握手完整锁定；两个FIFO域reset readiness、Codec/时钟检查、完整DMA预挂和消费者存储均已准备。START落在半slot时等待下一个完整被选slot，不把残缺样本计为index0。RUNNING见证必须包含源域确已接受完整首样本，不能只返回软件命令已写。

源域接纳条件为 `start_accepted && !abort_seen && !fault && source_count < L`。接纳计数来自完整所选声道sample事件，不能来自AXIS fire或IRQ；ADC不接受TREADY反压。健康情况下每个事件恰写一次FIFO，并携带递增source_index。

### 4.1 首片独立datapath接口

首先实现/test `mic_finite_capture`，只包含双时钟有限接纳、CDC FIFO、packetizer、终态快照、索引/CRC和背压；不含Codec、AXI-Lite、时钟频率测量或Linux。保留现有M1 leaf接口，不通过窥视层级内部信号形成测试API。参数为 `SAMPLE_BITS=24, SLOT_EDGES=32, MSB_DELAY=1, CHANNEL_LEVEL=0, PERIOD_SAMPLES=4096, FIFO_DEPTH=512, MAX_PERIODS=64`，INDEX_BITS固定64。SAMPLE_BITS为1..32、MSB_DELAY非负、slot容纳delay+有效位；P为正且P×MAX_PERIODS在u64内，MAX_PERIODS为正u32。FIFO_DEPTH为不小于16的2次幂，满足现有XPM wrapper约束。

| 端口 | 方向 / 位宽 / 所属域 |
|---|---|
| clk_sample / clk_audio / rst_n | input，1；异步assert、各域同步release |
| lrck / sd | input，1；sample域 |
| start_valid / start_ready | input / output，1；audio域valid/ready |
| start_epoch / start_periods | input，64 / 32；audio域，valid等待时保持 |
| abort / clock_error | input，1；audio域持续电平；clock_error由后续独立时钟监督提供 |
| reset_ready / busy / source_closed / drained / aborted | output，1；audio域 |
| fault_valid / fault_code | output，1 / 8；audio域sticky bitmap |
| active_epoch / limit_samples | output，64；audio域，本次start锁存 |
| snapshot_valid | output，1；audio域最终源bundle有效 |
| source_count / fifo_push_count / drop_count / first_gap_index | output，64；audio域，仅snapshot_valid后有效并稳定至reset |
| source_crc32 / fifo_high_water | output，32；同一稳定源快照 |
| source_sample_toggle | output，1；**sample域raw toggle**，后续参考计数器须独立CDC，不得当audio同步信号 |
| m_axis_tvalid / m_axis_tready | output / input，1；audio域 |
| m_axis_tdata / m_axis_tkeep / m_axis_tlast | output，32 / 4 / 1；audio域 |
| axis_count / axis_packets / axis_crc32 | output，64 / 32 / 32；audio域真实fire前缀统计 |

`start_ready = reset_ready && !start_consumed && !abort && !aborted && !clock_error && !fault_valid`。合法start fire锁存非零epoch、1..MAX_PERIODS的periods，宽乘法L=P×periods；busy置1。非法payload在handshake消费后锁COMMAND错误，不产出数据；无论成功/故障/中止，一轮仅一次start，后续必须reset。start前abort也锁aborted直到reset，撤回abort电平不能重新放行。

故障bitmap：CLOCK=2、FRAME=4、OVERFLOW=8、INDEX=16、AXIS=32、COUNTER=64、COMMAND=128，bit0保留0；sticky OR，不覆盖已有原因。reset优先，其次abort/clock/source fault，最后正常drained。后来的abort/fault清drained。busy在drained或aborted/fault_valid时清零，但held VALID及等待源关闭/快照可能继续存在。

reset时source_closed/snapshot_valid为0，不伪称已取得一个epoch的源快照。start后source_closed只能由sample域实际停止接纳的ACK得到（有限limit、abort或fault）；audio发abort本身不够。源域先按内部receiver.source_count<L门控，最后push及其CRC/计数/fault稳定后封存bundle，再跨域置snapshot_valid。fault字段随同bundle纳入健康裁定，避免最后sample的overflow迟于单bit同步而被漏掉。BCLK不运行时reset_ready保持0；源停止/快照可能不应答，由外部clock_error/期限报告，不能假造ready或snapshot。

source_sample_toggle对应receiver.source_count每次增量，包含drop事件；允许在下一BCLK检测计数变化再翻转，健康时恰L次。source_crc32在snapshot_valid前为0、之后为完成final-xor的CRC；axis_crc32始终表示真实fire前缀的final-xor值，reset空CRC为0。drained至少晚于最终AXIS fire一拍，且只在source_closed、snapshot_valid、source/push/axis均为L、drop=0、packets=periods、CRC一致、全部索引连续、无pending输出与无fault/abort时置1。无需更改leaf增加empty端口：关闭源且L个push均已按序fire的守恒条件可证明排空。

FIFO high-water按source成功push总数减去Gray同步回source域的 `rd_valid&&rd_ready` 消费总数的最大值计算，含FIFO读适配器的pending/未返回项，不含packetizer pending。它是保守逻辑occupancy上界，不是XPM物理占用精确值；同步延迟可高估，不能仅因其大于DEPTH就报overflow。真实overflow仍以receiver fifo_full/drop为依据。Gray计数CDC需约束与验证，计数不得回绕或下溢后伪装为正常值。

独立快仿可取P=4、periods=2（L=8）、FIFO_DEPTH=16及合法较短I²S格式；板级P=4096不变。现有audio_cdc_fifo只支持XPM；验证方可提供私有行为模型用于wrapper边沿验证，但这种结果不替代真实XSim/XPM、CDC和上板验收，不能把模型通过称作厂商FIFO验证通过。

| 边沿 | 健康有限窗口行为 |
|---|---|
| 倒数第二个完整sample（index=L−2） | 写FIFO一次；source_count变L−1，仍允许最后完整sample |
| 最后完整sample（index=L−1） | 写FIFO一次；source_count/fifo_push_count变L；以包含本样本的next CRC锁存最终源快照；置source_closed |
| 紧接的下一BCLK边沿及以后 | 接纳关闭，不再发fifo_wr_en、不再增本窗口source_count；Codec物理时钟与后续音频继续，但不属于本窗口 |
| FIFO中的最后数据尚未送出 | packet_admit保持，继续跨域读出和AXIS发送；不因source_closed清FIFO或撤VALID |
| 最终AXIS beat stall | VALID/TDATA/TKEEP/TLAST保持，axis_sent不增；SOURCE_CLOSED可为1，但DRAINED必须为0 |
| 最终AXIS TLAST fire | axis_sent变L、axis_packets变N、包含末word的AXIS CRC锁存；FIFO/适配器/pending确空后才DRAINED |

有限边界的“后续未录音”是预先定义的窗口外数据，不是本epoch丢样。反之最后sample恰遇FIFO full、frame fault或计数故障时错误优先，即使source_count刚好等L，也不能发布健康完成；drop_count/fifo_push_count/CRC关系会明确显示不足。源快照包含epoch、source_count、fifo_push_count、drop_count、first_gap、sticky faults和source CRC；锁存后保持至ACK/协调reset，不逐位采样变化总线。BCLK停止或CDC应答未到不能解释旧快照为新记录。

在FIFO读端校验rd_index按0..L−1连续，packetizer每4096个真实fire发一次TLAST，TKEEP恒F。不能按“预定L”补齐样本、填零或伪造TLAST。source_closed、DRAINED、DMA完整完成是三个独立事实，缺一不成立。

ABORT是中止，不是正常有限截止。ABORT/FAULT与最后sample或最后AXIS fire并发时，已经发生的fire仍计诊断，但该捕获不能发布成功；已经呈现的stalled VALID保持至fire或DMA实际停止后的协调reset。abort关闭新接纳与新packet生成，恢复可丢弃未完成尾部并作废整段，不能生成“截短但成功”的WAV。

正常有限完成后先取得完整源/AXIS快照、DMA事实并消费所有健康period到独立CPU录音副本，封存有限记录，再执行停机清理。core的close仍是其既有失效/回收接口，不新增或冒称生产正常EOF；只有已验证完整窗口的录音副本可作为历史数据文件，不能把未消费的旧core period在close后继续发布。

## 5. 最小测试控制、快照与时钟证据

新image以小型test AXI-Lite32控制/快照块占用 `0x43C20000/0x10000`，替换**该image中**的合成source GPIO。新consumer compatible为 `asr,navigator-mic-finite-test-v1`，reg-name=`capture`；DMA仍 `0x40410000`、S2MM/HP1、DT `dmas=<&audio_sg_dma 1>`、IRQ_F2P3/DT SPI32。不复用M6 COMMAND语义，不改旧P3 bitstream/overlay。控制端口 `clk_audio/rst_control` 与32-bit local-address `s_axi_*` 使用标准AXI-Lite握手；capture局部reset不复位该控制口，因此reset进行时CSR仍响应。

下表为本test-only v1的本地offset；32-bit自然对齐、低/高字均完整读取，未知offset或写RO/保留位返回SLVERR，读返回0。RW只接受WSTRB=F；单次COMMAND只允许一个bit，禁止组合命令。影子配置仅CONFIG前可写；运行中改配置SLVERR且不改变active上下文。

| offset | 名称 / 访问 | 内容 |
|---|---|---|
| 00/04/08/0C | ID/ABI/BUILD/CONFIG_ID，RO | 4D494346/80000001/F2000401/F2040001 |
| 10 | COMMAND，WO | bit0 CONFIG、bit1 START、bit2 ABORT、bit3 CAPTURE_RESET；读0 |
| 14 | STATUS，RO | bit0 CODEC_READY、1 RESET_READY、2 CONFIGURED、3 RUNNING、4 SOURCE_CLOSED、5 DRAINED、6 FAULT、7 SOURCE_SNAPSHOT_VALID、8 CLOCK_SNAPSHOT_VALID；其它0 |
| 18 | ERROR，RO | sticky mask：I2C=1、CLOCK=2、FRAME=4、OVERFLOW=8、INDEX=16、AXIS=32、COUNTER=64、COMMAND=128；实际reset后清 |
| 1C | HOST_FLAGS，RW | bit0 DMA_ARMED、bit1 DMA_STOPPED、bit2 CONSUMER_READY；ARMED与STOPPED不得同时1 |
| 20 | MODE，RW | 0=short，1=long；其它拒绝 |
| 24/28 | EPOCH_LO/HI，RW | 非零u64 shadow；CONFIG接受时原子锁存 |
| 2C | PERIOD_SAMPLES，RO | 4096 |
| 30/34 | LIMIT_LO/HI，RO | active L（CONFIG后8192或262144） |
| 38/3C | I2C_ACK_COUNT / LAST_WRITE，RO | 前者保持18项成功寄存器事务计数，映射init.write_count；后者映射last_write，最终`0x00110255`。不是逐byte ACK数 |
| 40/44 | REF_HZ / REF_WINDOW_CYCLES，RO | 100000000 / 100000000（1秒名义参考窗） |
| 48/4C/50 | MCLK_EDGES/BCLK_EDGES/LRCK_EDGES，RO | 固定参考窗的完整上升沿数；LRCK计进入所选声道的边沿 |
| 54/58 | SOURCE_COUNT_LO/HI，RO | 最终源快照 |
| 5C/60 | FIFO_PUSH_COUNT_LO/HI，RO | 最终源快照 |
| 64/68 | DROP_COUNT_LO/HI，RO | 最终源快照 |
| 6C/70 | FIRST_GAP_LO/HI，RO | 最终源快照；drop=0时值0 |
| 74 | SOURCE_CRC32，RO | 最终源有效push数据CRC |
| 78/7C | AXIS_COUNT_LO/HI，RO | DRAINED后固定的真实fire样本总数 |
| 80/84 | AXIS_PACKETS / AXIS_CRC32，RO | 真实TLAST fire数 / 最终CRC |
| 88/8C | FIRST_SAMPLE_REF_LO/HI，RO | 首样本事件到达参考域时的FCLK计数 |
| 90/94 | LAST_SAMPLE_REF_LO/HI，RO | 末样本事件到达参考域时的FCLK计数 |
| 98/9C | REF_SAMPLE_COUNT_LO/HI，RO | 参考域确实观察到的样本事件数 |
| A0/A4 | FIRST_LRCK_COUNT_LO/HI，RO | 首sample事件时参考域所选LRCK累计计数 |
| A8/AC | LAST_LRCK_COUNT_LO/HI，RO | 末sample事件时对应LRCK累计计数 |
| B0 | FIFO_HIGH_WATER，RO | 第4.1节定义的保守逻辑occupancy上界；非精确XPM物理level |
| B4/B8 | ACTIVE_EPOCH_LO/HI，RO | 本次CONFIG锁定的epoch |
| BC | I2C_BYTE_ACK_COUNT，RO | 映射init.ack_count，成功为54 |

CSR中的u64结果只在对应VALID/DRAINED后读取，其后保持不变至CAPTURE_RESET/下一CONFIG。所有多字快照含同一个active_epoch，禁止软件边读变化值边拼接。实时phase/status/错误单独读；故障及ABORT时数据字段可供诊断，但无成功快照不能导出健康录音。

CONFIG仅在HOST_FLAGS.DMA_STOPPED=1且旧捕获已完成协调reset时接受：完成Codec配置、100 ms等待、两域reset readiness和一次1秒参考窗口。START只在CONFIGURED/CODEC_READY/RESET_READY/CLOCK_SNAPSHOT_VALID、无错、DMA_ARMED=1、DMA_STOPPED=0、CONSUMER_READY=1时接受；SOURCE_SNAPSHOT_VALID属于本次捕获的结果，不能作为START前置。锁存模式/epoch/limit，不能重新触发一次已执行的捕获。DMA_ARMED和DMA_STOPPED是M5提供的事实，不由控制块推测或替M5编程DMA。软件未取得对应实际证明不得写相应flag。CONSUMER_READY在本有限测试表示有界CPU归档存储已准备，不冒充生产M4 sherpa stream READY。

CAPTURE_RESET只在DMA_STOPPED=1、无已许可issue/START后允许，协调receiver/FIFO/packetizer域复位；清捕获状态、fault和已读快照，Codec/MCLK可保留已知配置。命令非法既返回SLVERR又锁COMMAND错误，中止当前录音（若有）；ABORT总可在活跃捕获中使用。控制全局reset仍来自音频独立PL reset，不得为本地恢复复位M6/HP0。

平均采样率使用两条独立证据：

1. Codec稳定后，在FCLK固定100000000 cycles窗口内，通过合格的单bit CDC/边沿监视统计MCLK、BCLK和selected-LRCK。记录三个整数原值；期望MCLK/BCLK约4、BCLK/LRCK约64，窗口边界量化分别允许`abs(MCLK−4*BCLK)<=5`、`abs(BCLK−64*LRCK)<=65`。计数不能来自软件预填divider。
2. 每个被接纳的source sample事件跨域toggle到参考域，间隔约20.8 μs，远长于同步延迟；接收器计满L个事件，记录首/末FCLK及LRCK累计计数。必须 `REF_SAMPLE_COUNT=L`、`LAST_LRCK−FIRST_LRCK=L−1`、`LAST_SAMPLE_REF>FIRST_SAMPLE_REF`；计算 `Fs_sample=(L−1)*Fref/(last_ref−first_ref)`。这里不能误用L作间隔数。记录CDC量化误差，验证首/末相位边界。

初次实验时钟筛选门槛为名义48000 Hz的±0.5%，并同时满足比值和数量关系；这是发现错分频/错声道/停钟的宽门槛，不是生产时钟精度。记录估计Fs及相对48000、配置推导47992.2的ppm差。采样窗口内若selected-LRCK间隙超过1 ms（100000 FCLK cycles）、lock丢失、事件数不一致，硬件锁CLOCK错误，独立软件监督停止录音；不能通过调WAV header掩盖时钟异常。

CRC采用CRC-32/ISO-HDLC：reflected poly `0xEDB88320`，init `0xFFFFFFFF`，最终xor `0xFFFFFFFF`，逐word的4个little-endian字节按低到高处理；包括符号扩展高byte。源端对健康FIFO push、AXIS端对真实fire计算，最终word必须纳入next值。源CRC=AXIS CRC=CPU对PCM32LE计算的CRC，另保存文件SHA-256。CRC是传输完整性见证，不是已知声源或模拟幅度的Golden。

## 6. Linux有限SG执行与停机

沿用已审查Linux `6.12.40-xilinx-g31626ef92ff1`、固定 `xilinx_dma.c` SHA `62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b`。provider识别、HP1双地址空间、仅S2MM specifier1、DMA device coherent分配、read-only CR/SR诊断、actual IRQ/tasklet同步及unsafe保留遵循P3合成合同，不由MIC适配另写DMA寄存器。

复用的是修正后的音频SG配置：必须显式 `CONFIG.c_sg_include_stscntrl_strm=0`，并检查生成HDL `C_SG_INCLUDE_STSCNTRL_STRM=0`；不得只把S_AXIS_STS.TVALID接0。启用status stream却无status输入时，payload可能已经进入DDR但BD不完成/无IRQ，不能将这种停顿归咎于MIC样本不足。修正配置已在独立合成SG板测通过；当前开发板断开，MIC阶段继续PS离线工作，真实MIC DMA仍为NOT_RUN。

每slot allocation为32 B前guard+16384 B payload+32 B后guard，payload地址至少8 B对齐，整个地址范围在HP1映射窗口内。所有N个callback context在issue前固定pool引用、完整epoch/sequence/slot/allocation_generation/cookie；sequence为0..N−1。每slot一个transaction、一个segment，callback_result返回实际residue；健康要求result=NOERROR、residue=0、actual=16384、cookie COMPLETE、无DMA error。期望TAILDESC为预先保存的末BD地址，coalesce=N。不能把回调或IRQ计数误当样本计数。

运行顺序：

1. 独占Codec和新consumer；核对bit/bin/DT/profile/IP身份、实际provider与DMA IRQ。分配全部slots、immutable录音副本空间和contexts；消费者存储未就绪不采集。
2. 证明初始DMA停止，CONFIG Codec/源，取得100 ms等待、两域reset和独立参考窗证据。短/长模式均如此，不跳过时钟准备。
3. core.init/begin_epoch属于CONFIG前已建立的纯软件身份（详见6.2）；CONFIG成功后全部N条queue/prep/submit/bind/device，只有所有都成功才issue一次。读回SGIncld=1、RUN=1、RESET=0、HALTED=0、IDLE=0、无错、coalesce=N、TAIL匹配，源仍无AXIS fire。
4. 写真实HOST_FLAGS并START，记录接受epoch和完整首sample/RUNNING见证。全部BD已经存在；从此不再提交描述符、不改MODE/P/L/epoch。
5. 独立监督采集phase/FAULT/时限，callback只登记完整身份与结果。等待SOURCE_CLOSED、DRAINED、最终源快照、N个健康callback，检查L个样本、N个TLAST、零drop、FIFO索引连续、两个CRC、时钟关联。任意一项失败整段作废。
6. callback/IRQ退出后按expected acquire全部period，逐个核对guard、PCM24符号扩展并复制到有界CPU录音副本，再release。录音副本完整通过CRC与数量校验后封存；不向用户暴露DMA地址或半段数据。
7. 封闭新许可，core.close，源ABORT/停发（已正常关闭时幂等），DMAEngine terminate/reset，同步实际IRQ/provider tasklet/client contexts；读回S2MM CR RUN=0/RESET=0、SR HALTED=1/SGIncld=1/无错。不能只根据terminate返回0声明停止。
8. 写真实DMA_STOPPED，协调CAPTURE_RESET，等待两个时钟域/FIFO/packetizer无残留；core.ALL proofs，释放descriptor/channel/coherent allocations。只有全部安全且无捕获失败才公布封存文件可读。独立CPU副本按读取/模块引用继续存活。

CONFIG预算3 s；ARM预算1 s；从START许可到全部健康完成的单一预算为 `ceil(L/47760*1e9)+2 s`，中间事件不延长期限。恢复预算1 s，独立10 ms supervisor不与provider worker共用可能阻塞的长锁/单线程队列。硬件1 ms停钟检测与软件执行/恢复期限各有用途。首次DMA义务前取得self-pin；无法证明停止、域复位或引用退出时OFFLINE并保留全部DMA可能访问的对象，不自动卸载/移除overlay。首轮不人为制造永久provider挂死。

核心close会作废尚未消费的period，所以必须在健康有限记录被完整消费封存之后进行正常清理；失败路径不封存成功记录。此方案是一次性有限录音，不能替代生产持续采集的EOF/drain协议。

### 6.1 PS离线小片、注册入口与执行所有权

板未连接期间先实现 `ps/driver/asr_mic_finite_session.c` 与相邻私有头，使用宿主mock执行器验收本节；随后才接独立 `asr_mic_sg_probe.ko` Linux adapter并做目标Kbuild。session为Linux与普通C11共用的纯C归约器，无动态分配、锁、线程、timer、文件、MMIO、DMAEngine调用或真实指针所有权。`__KERNEL__`使用u32/u64，host使用stdint，公开别名为 `asr_mic_finite_u32/u64`。它复用 `asr_audio_period_view` 作为事实输入，不维护第二个slot/descriptor/lease状态机，不改变生产staging UAPI。

最终Linux入口为专用platform_driver，唯一绑定 `asr,navigator-mic-finite-test-v1`，reg-name=capture；匹配检查和实际DMA provider/device/channel核验先于硬件命令。禁止复制旧同步探针中跨worker持有device_lock的做法，也不能与旧audio SG probe/其它consumer同时绑定。模块参数 `allow_mic_capture` 默认0，run_id和mode在开始前验证后只读；合法load只调度一次后台任务，module_init成功不是录音成功。平台remove/unload不绕过在途self-pin或已存在的reader引用；suppress_bind_attrs只关闭常规手工unbind入口，不是overlay强制移除的安全证明。

本片外部控制仅为显式opt-in的一次任务和只读状态；只读misc设备不接受START/ABORT ioctl，也不把read fd close当采集cancel。session的cancel首先供内部错误/受控关闭和独立mock使用，不能凭其host通过声称已覆盖Linux真实close。结果面至少区分result、completed、safe、quarantine及DMA对象与CPU archive账本。首次可能产生DMA义务前建立模块/设备/context引用，独立supervisor不与可能阻塞的provider executor共用唯一工作线程或长锁。

executor与supervisor在短状态锁内调用session及period核心；锁外执行许可的副作用。session的`claim`返回OK并给出不可变票据才授权一次对应动作，不能把complete返回OK当下一动作许可。许可时立即采单调now重裁决；cancel先取得锁则不发新许可，许可先取得锁则该动作及其引用归同一个停止边界，cancel不得等待provider而长期占锁。最多一个动作票据在途；copy、submit/issue、START和reset都受此规则。

### 6.2 `asr_mic_finite_session`精确内部API

以下u32/u64表示上述portable typedef，所有输入指针为const，state和输出指针除外；结构只按字段访问，不是磁盘/ioctl ABI。caller提供零初始化state并用同一锁串行化所有调用及observe。

```c
struct asr_mic_finite_id { u64 session_id, capture_epoch; };
struct asr_mic_finite_cfg {
    struct asr_mic_finite_id id;
    u32 period_samples, period_count;
    u64 config_budget_ns, arm_budget_ns, capture_budget_ns, cleanup_budget_ns;
};
struct asr_mic_finite_ticket {
    struct asr_mic_finite_id id;
    u64 serial;
    u32 action;
};
struct asr_mic_finite_facts {
    u32 flags, error_mask;
    struct asr_audio_period_view period;
    u64 source_count, push_count, drop_count, axis_count, ref_sample_count;
    u32 axis_packets, source_crc32, axis_crc32, cpu_crc32;
    u64 archive_bytes;
    u32 copied_periods, released_periods, invalid_words, guard_errors;
    u32 dma_buffers, callback_refs, executor_refs, channel_refs;
};
```

session_id和capture_epoch均非零；session_id由adapter的对象代际分配器保证不同对象不重用，不能仅把同一地址或module全局指针当身份。P/N为正u32，L=P×N须>=2，L和4L须在u64内；板adapter仍固定本profile的P=4096、N=2/64。budget为正u64。动作serial从1开始、checked递增，不能回绕。真正callback的slot/sequence/allocation_generation/cookie仍由period核心判别，再汇总给session；session票据不替代DMA callback身份。

枚举使用下表前缀和精确连续值：

| 前缀`ASR_MIC_FINITE_`后的组 | 名称=值 |
|---|---|
| RC_ | OK=0，INVALID=1，STALE=2，BUSY=3，DUPLICATE=4，CONFLICT=5，OFFLINE=6，TERMINAL=7 |
| PHASE_ | UNINITIALIZED=0，CONFIG=1，ARM=2，CAPTURE=3，COPY=4，CLEANUP=5，PUBLISH_READY=6，TERMINAL=7 |
| ACTION_ | NONE=0，CONFIG=1，PREPARE=2，ISSUE=3，START=4，COPY=5，STOP=6，RESET=7，RELEASE=8 |
| OUTCOME_ | OK=0，FAILED=1，SKIPPED=2 |
| RESULT_ | PENDING=0，SUCCESS=1，ERROR=2，CANCELLED=3，TIMEOUT=4，OFFLINE=5 |
| REASON_ | NONE=0，CONFIG=1，DMA=2，SOURCE=3，COUNTS=4，CRC=5，FORMAT=6，PROTOCOL=7，COPY=8，RESOURCE=9，COUNTER=10，STOP=11 |
| TRIGGER_ | NONE=0，NORMAL=1，ERROR=2，CANCEL=3，TIMEOUT=4 |
| CLEANUP_ | NEED_STOP=0，NEED_RESET=1，NEED_RELEASE=2，RELEASED=3 |

facts.flags用前缀 `ASR_MIC_FINITE_F_`，位值固定为：CODEC_READY=1、RESET_READY=2、WINDOW_VALID=4、DMA_ARMED=8、START_ACCEPTED=16、SOURCE_CLOSED=32、DRAINED=64、SOURCE_VALID=128、CLOCK_VALID=256、CALLBACKS_DRAINED=512、GUARDS_OK=1024、PCM_OK=2048、ARCHIVE_SEALED=4096、DMA_QUIET=8192、SOURCE_QUIET=16384、STREAM_CLEAR=32768、RESOURCES_RELEASED=65536。未知位INVALID；不存在“缺证据默认true”。WINDOW_VALID代表CONFIG前参考窗已按第5节验证；CLOCK_VALID代表本次有限sample关联/时钟已完整验证。核心不从flags制造这些实际事实，adapter必须保留原始计数及验证来源。

函数名前缀为 `asr_mic_finite_session_`，state名为 `struct asr_mic_finite_session`，返回类型为 `enum asr_mic_finite_rc`（observe为void）：

| 函数参数，按顺序 | 行为 |
|---|---|
| init(s,cfg,initial_period_view,now) | 验证并复制cfg，进入CONFIG；重复初始化已初始化对象BUSY，不覆盖旧对象 |
| claim(s,id,action,now,ticket_out) | 唯一副作用授权入口；OK时写新票据并保留一个inflight，其它返回不授予动作 |
| complete(s,ticket,outcome,reason,raw_status,facts,now) | 归还当前动作票据并登记结果；不直接执行下一动作 |
| capture(s,id,facts,now) | 登记可供COPY使用的稳定最终capture证据，不等于封存或发布 |
| fail(s,id,reason,raw_status,now) | 锁存首错，进入或维持清理；reason须非NONE |
| cancel(s,id,now) | 锁存取消、封闭新正常许可；在途动作及引用继续存在 |
| tick(s,now) | 独立监督期限；无callback也能进入清理/OFFLINE |
| publish(s,id,now) | 安全RELEASE后最终裁决；成功时才发布一次record |
| observe(s,view_out) | 同锁只读一致快照，不推进时间/期限 |

initial_period_view必须来自已经init并begin_epoch的同一个period核心：相同capture_epoch、slot_count=N、phase=PREPARING、epoch_valid=1、available_slots=N，next_sequence/expected_sequence和queued/device/complete/cpu_owned/descriptor_refs/lease_refs均0。published_periods和released_leases是pool累计值，初始两者须相等；session保存两项baseline并检查各自加N可表示，不能假设换epoch会清零它们。因此本PS小片把纯软件begin_epoch放在CONFIG之前；这不授权DMA或源START。若CONFIG失败，也仍有明确当前epoch可执行close/proof。session不调用period API；caller观察到首次进入CLEANUP时，在同一锁边沿立即对period执行close/必要invalidation，禁止新增发布。正常COPY已经消费并release全部period后才进入这个close边界。

view精确字段为：`id`；u32 `phase,result,first_error_reason,first_error_raw,first_trigger,cleanup_step,prepared,issued,start_accepted,capture_ready,record_sealed,record_published,cancel_requested,execution_expired,device_offline,release_allowed,resources_released,inflight_action`；u64 `inflight_serial,config_deadline_ns,arm_deadline_ns,capture_deadline_ns,cleanup_deadline_ns,next_deadline_ns,expected_samples,expected_bytes,publication_count,stale_events,duplicate_events`。布尔字段只能0/1。state布局由实现维护；不得要求独立测试依赖私有state以复现正常轨迹。

### 6.3 动作、事实与录音发布

无在途票据才可claim下一动作。通常顺序固定为下表，失败/取消可从任一正常阶段转CLEANUP；STOP、RESET、RELEASE为三个不同许可，不能用一次“清理成功”掩盖缺失步骤。

| 动作 / claim条件 | OUTCOME_OK的必要事实 / 下一步 |
|---|---|
| CONFIG：phase=CONFIG | CODEC_READY、RESET_READY、WINDOW_VALID齐；error_mask=0；period仍是本epoch PREPARING且全N槽AVAILABLE/无refs。进入ARM并启动ARM期限 |
| PREPARE：ARM且prepared=0 | 全N条真实queue/prep/submit/bind/device已完成；period PREPARING/epoch_valid=1、device_slots=descriptor_refs=N、available/queued/complete/cpu_owned/lease_refs=0。只置prepared=1；此动作不允许issue |
| ISSUE：ARM且prepared=1、issued=0 | DMA_ARMED及实际ARM读回已验证；period.run已受理READY_ALL，view为RUNNING/epoch_valid=1，仍device_slots=descriptor_refs=N且其余占用0。置issued=1；源仍未START |
| START：ARM且issued=1 | claim本身切到CAPTURE并固定capture期限；实际写START后complete须START_ACCEPTED、匹配epoch且无error。置start_accepted=1，不把它当完整数据 |
| COPY：CAPTURE且start_accepted=1、capture_ready=1 | claim进入COPY，capture期限继续。完成时必须有下述copy证据，才置record_sealed并以NORMAL触发CLEANUP |
| STOP：CLEANUP且NEED_STOP | DMA_QUIET、CALLBACKS_DRAINED；period为本epoch RECOVERING/CLOSED/OFFLINE，proof至少DMA_QUIET和CALLBACKS_DRAINED，callback_refs=executor_refs=0。置NEED_RESET；这时尚无release许可 |
| RESET：CLEANUP且NEED_RESET | SOURCE_QUIET、STREAM_CLEAR、RESET_READY；period已CLOSED，或仅在session已OFFLINE时为OFFLINE；period proof=ALL、release_allowed=1、descriptor_refs=lease_refs=0，callback_refs=executor_refs=0。置release_allowed=1、NEED_RELEASE |
| RELEASE：CLEANUP且NEED_RELEASE和release_allowed=1 | RESOURCES_RELEASED；period仍满足ALL及零refs，dma_buffers/callback_refs/executor_refs/channel_refs全0。置resources_released=1、RELEASED、PUBLISH_READY |

表中每个period view均须相同capture_epoch、slot_count=N；epoch_valid仅正常RUNNING/PREPARING要求1。callback_refs表示仍可进入本对象的真实callback/context引用，executor_refs表示仍有可能MMIO/submit/issue/copy的已许可动作guard，不包括仅做最终状态提交的worker栈/模块自身引用。动作complete可与最后guard退出在同一锁边沿归约；不能在实际副作用尚未结束时填写0。timer/worker/session/archive reader引用由外层registry单独记账并同步退出，不能因该表的DMA guard归零就释放整个session。

`capture()`只在CAPTURE/COPY正常阶段接受本epoch证据。缺少SOURCE_CLOSED、DRAINED、SOURCE_VALID、CLOCK_VALID、CALLBACKS_DRAINED任一flag时BUSY，尚未接受证据时capture_ready保持0；不是把早到的单个callback当整段完成。齐全时必须source_count=push_count=axis_count=ref_sample_count=L、drop_count=0、axis_packets=N、source_crc32=axis_crc32，error_mask=0；period RUNNING/epoch_valid=1、complete_slots=N、available/queued/device/cpu_owned/lease_refs=0且descriptor_refs为0或N，callback_refs=0。这里只接受全部descriptor仍保留或已统一barrier退役的两种明确边界，不把逐槽退休的中间view当全完成。有效首次证据置capture_ready；再次调用须先核验新真实错误、period当前身份/phase/账本，再做去重，不能因payload相同跳过错epoch/slot。完全相同的稳定计数/CRC/flags再来DUPLICATE，只增诊断。已接受最终bundle后新error_mask仍优先锁SOURCE；没有新错误而稳定计数/CRC变更为CONFLICT并锁PROTOCOL错误。period的纯诊断计数变化不算bundle冲突。

COPY必须按expected顺序调用既有period.acquire，核对每个guard与PCM符号扩展，复制到从未作为DMA目标的有界archive，再恰一次release，并在真实callback barrier后退役descriptor。完成facts须GUARDS_OK、PCM_OK、ARCHIVE_SEALED，invalid_words=guard_errors=0、archive_bytes=4L、copied_periods=released_periods=N、cpu_crc32等于已接受的source/axis CRC。period仍本epoch RUNNING/epoch_valid=1，published_periods和released_leases分别为其init baseline加N、available_slots=N、queued/device/complete/cpu_owned/descriptor_refs/lease_refs全0。core不看raw指针，adapter/独立mock必须用实际复制和独立CRC支撑这些数；不能直接注入一个“COPY成功”替代内容验证。

同一有效complete中的事实拒绝按顺序归因：非零error_mask为SOURCE；period身份/phase/账本或必要证据缺失为PROTOCOL（CONFIG就绪缺失为CONFIG）；长度/数量不等为COUNTS；CRC不符为CRC；PCM/guard校验失败为FORMAT。CRC数值0本身合法，必须靠valid flags区别未取得证据。结构合法但语义不成立时返回CONFLICT并锁首错，当前匹配票据仍归还，不能卡住停止等待；停止步骤只有其真实必要proof齐时才推进。

恢复动作STOP/RESET/RELEASE的error_mask表示该动作新观察到且未归入首错的错误，正常动作/最终capture则保留本次捕获错误判定。既有sticky源故障必须完整保留在原始CSR日志和首错中，不能抹去；也不能把同一个旧源ERROR再填入每个健康STOP的error_mask，导致已失败录音永远无法证明安全停写。新provider停止错误可用OUTCOME_FAILED/STOP或DMA明确登记，不能伪装为旧sticky噪声。

OUTCOME_FAILED要求非NONE reason、允许任意u32 raw_status，facts可NULL；它表示该动作已退出并报告真实错误，返回OK但进入清理。OUTCOME_OK正常路径要求reason=NONE、raw_status=0、非NULL facts。OUTCOME_SKIPPED仅允许已进入CLEANUP/OFFLINE的正常动作CONFIG/PREPARE/ISSUE/START/COPY，reason=NONE、raw_status=0、facts可NULL；含义为已许可动作退出且不再产生副作用，不凭此声明DMA停止。取消后正常动作迟到的OK只归还票据并丢弃其正向payload，不重新检查原正常阶段的phase计数而把取消误升级成错误；真实FAILED仍可在未终态时登记首错。

旧session/epoch或非当前serial的complete返回STALE，只增加饱和诊断，不推进当前时间、阶段或释放当前票据。当前serial却action不匹配是CONFLICT/PROTOCOL，**不**清除真正inflight，必须等其合法退出。相同票据已经归还后的再次complete也是STALE，不授权重做IO。实际DMA同/冲突回调先由period核心处理：相同完成不重复CPU消费，冲突作废epoch；session只接受归约后的事实或fail。

STOP执行器先封闭新许可并发源ABORT，再经固定provider terminate/synchronize和实际CR/SR/IRQ/context证明停止；RESET只在STOP证明成立后才能写CAPTURE_RESET并验证双域/FIFO/packetizer结果；RELEASE只能在ALL及所有相关guard/lease退出后释放coherent内存和channel。正常或失败路径均不直接写DMA寄存器，不复位M6/HP0。host可以模拟这些动作及其顺序，但必须把注入proof与真实provider证据分开。

PUBLISH_READY仍不可对用户读。`publish()`在最后锁边沿再次裁决错误/取消/期限及resources_released；仅record_sealed、无错误/取消/执行超时、cleanup未超期时结果SUCCESS，record_published=1、publication_count=1。其它安全已清理结果为ERROR/CANCELLED/TIMEOUT，record_published=0。重复publish返回TERMINAL，不重复发布。正常Linux adapter还须同步其supervisor/worker引用并在registry锁内安装immutable archive，才使misc open成功；CPU archive和reader引用与DMA零账本分别报告。

PUBLISH_READY收到fail/cancel时保持RELEASED/PUBLISH_READY和原cleanup期限，只改变最终成功资格，不重新进入NEED_STOP或重做已完成释放。record_sealed只记录曾完成私有copy的事实；它不等同于尚存可消费record，只有record_published才授予公开读取资格。

### 6.4 时间、失败优先与OFFLINE保留

所有mutator先检查NULL/枚举/flags/格式及 `now<last_now`，INVALID完全无变更；相同now合法。随后检查身份；合法STALE只记诊断，不更新last_now。当前合法调用包括BUSY等待会推进时间并裁决期限；observe无时间参数且不改变状态。core不读宿主时钟，不主动等待。诊断计数饱和，不因诊断耗尽制造新错误。

CONFIG deadline从init受理起；ARM deadline从CONFIG成功complete起，包含全部prep/submit/bind/device/issue/START前准备；CAPTURE deadline从START许可起直到COPY成功complete，包括源采集、DMA完成、barrier和复制。COPY成功后原capture期限停止；清理和最终publish受cleanup期限约束。每个阶段的budget都不可被事件、重试、BUSY或再次cancel延长。`now>=deadline`即到期，不能在到期同拍发布成功。

未终态的同一锁边沿先归入当前输入的真实错误/取消事实，然后 `首错 > cancel > 执行期限到达 > 正常推进`。例如COPY的坏CRC与capture期限同拍为ERROR/CRC；健康COPY恰好到期为TIMEOUT且不seal。先cancel后健康COPYcomplete不能seal；publish先取得锁并完成SUCCESS后，晚cancel/fail返回TERMINAL，不撤回已发布历史记录。首次进入CLEANUP固定first_trigger和cleanup_deadline，后来的错误/取消可改变最终优先reason但不覆盖首错或重启预算。NORMAL表示健康copy封存后进入必要清理，不等于已成功发布。

清理期限与proof同拍保守处理：只要 `now>=cleanup_deadline`，先锁RESULT_OFFLINE、phase=TERMINAL、device_offline=1、record_published=0，即使该complete正好补齐ALL。proof和资源退出事实仍可登记，但不改历史OFFLINE，不自动开始新epoch。独立tick即使provider executor永不返回也必须得到同一结果；此时inflight票据和所有可能被DMA/callback/executor访问的对象继续pin。

底层period已OFFLINE也是独立的离线事实。任一结构合法、匹配当前epoch/slotN的facts.period.phase=OFFLINE，在尚未发表终态时立即使session OFFLINE，优先于正常capture的phase/flags门控；supervisor可用capture(s,id,仅填当前完整period view的facts,now)传播它，含CONFIG/ARM/CLEANUP阶段。调用使用当前真实单调时间，不伪造未来now触发期限。若first_trigger尚NONE则置ERROR，已有触发保持；先锁本调用OUTCOME_FAILED或新error_mask的真实错误，仍无首错时才用STOP/raw=period.raw_status兜底。已有cleanup步骤/期限不重置，尚未开始则保留NEED_STOP供迟清理。已发表其它终态不能被这条晚事实改写。

OFFLINE后允许同一身份的旧inflight正常退出，以及依既有cleanup_step继续claim STOP/RESET/RELEASE来完成已有资源清理；其它正常claim返回OFFLINE，publish返回TERMINAL。迟来的ALL可使独立release_allowed=1，实际RELEASE可使resources_released=1，终态仍OFFLINE且record永不可发布。这是安全回收，不是设备重新上线。外层只有实际证明全部引用退出后才能释放其相应对象/self-pin；原型不能在刚看到OFFLINE时free，也不能把实际安全回收误报成录音PASS。

init的配置乘法、4L、初始累计baseline加N或初始deadline溢出为INVALID且不初始化。已活动阶段的下一deadline或票据serial算术耗尽，锁COUNTER首错并进入清理，拒绝该正常许可；若连cleanup deadline也不可表示，直接OFFLINE保留。不能回绕成未到期。阶段不匹配或已有inflight的claim为BUSY；claim本次首先因cleanup期限从未终态进入OFFLINE时必须返回OFFLINE且不发票据，随后同now另一次显式claim才可按迟清理规则授权。执行期限到达而首次进入CLEANUP则不同：若所请动作为STOP且无inflight，可同次返回OK，caller在同锁解锁前完成period.close联动后才执行STOP。已发布其它终态返回TERMINAL。complete正常接受事实或明确FAILED返回OK，已知语义坏事实为CONFLICT；它们的RC从不等同于数据有效或free许可。

板adapter的CONFIG/ARM/cleanup预算分别3s/1s/1s，capture预算为 `ceil(L/47760*1e9)+2s`；纯C测试可注入较短正预算而不改变板profile。supervisor最多10ms间隔独立调用session.tick和period.tick，并按较近的deadline唤醒；period观察到OFFLINE也须使session离线，不等待录音完成。最终结果发表后取消并同步timer引用，不能让旧timer触发新对象。

### 6.5 session独立验收与证据边界

主要健康/取消轨迹使用真实 `asr_audio_period` API推进slot、cookie、完成、acquire/release和stop proof，由独立mock executor生成实际小buffer、CRC、归档及资源账本。仅坏证据拒绝和明确标注的算术边界可人工构造view；不把预定SUCCESS或一组预填ALL当整个集成参考模型。

| 用例 | 必须观察的结果 |
|---|---|
| 两种有限模式/缩小P,N | CONFIG→PREPARE→ISSUE→START→capture→COPY→STOP→RESET→RELEASE→publish；只发布一次，archive完整且独立CRC一致 |
| 独立完成顺序 | 源快照、DRAINED、全部DMA完成和barrier可不同顺序；缺任一证据不能claim COPY；乱序callback仍只按period expected消费 |
| 许可与cancel竞争 | cancel先到不许可；许可先到保留inflight，STOP必须等其退出；COPY迟到OK/SKIPPED不能seal，cancel调用不执行provider |
| 证据拒绝 | 相同最终bundle重复不二次copy；变化bundle、错epoch view、计数、CRC、PCM符号、guard、archive大小及未release lease分别拒绝 |
| 阶段期限 | CONFIG/ARM/capture/COPY各在deadline−1、deadline、deadline+1；无callback只tick也恢复；坏CRC同deadline优先ERROR |
| 清理分步 | terminate返回0但缺DMA读回不许RESET；缺RESET/ALL/任一ref不许RELEASE；RELEASE未实际零账本不许publish |
| 独立监督 | executor受控stall而supervisor继续tick到OFFLINE；pin和inflight保留；迟停止proof/退出可安全清理但永不发布record |
| 最终发表竞争 | cancel/error/cleanup期限先于publish不能SUCCESS；publish已成功后的晚事件保持历史result与唯一publication_count |
| 身份与边界 | 旧对象/票据STALE不释放当前inflight；action冲突保留真正票据；回拨INVALID无变更；重复init保护；checked算术和同now |
| 底层历史与离线 | 非零published/released baseline按增量核验；period OFFLINE从任一活跃phase导入；旧源sticky故障不妨碍新停止proof成立 |
| 资源与归档分离 | 正常DMA refs/bytes归零后CPU archive仍存活；read引用仅影响archive/module，不能重启采集或读取DMA内存 |

记录宿主编译运行、Ubuntu执行、ARM32交叉编译或QEMU执行的各自证据。kernel目标Kbuild只证明与固定headers/provider调用接口编译一致；fake executor和QEMU不证明真实MMIO顺序、IRQ退出、DMA停写、域reset或module remove行为。板未连接时这些项明确NOT_RUN，后续Linux adapter与真实板测另验，不扩大本纯C小片结论。

### 6.6 下一PS小片：Linux只读archive生命周期

下一片先交付可单独Kbuild的Linux私有archive helper及其测试宿主模型/可选内核测试封装，不要求一次完成真实platform adapter。建议源码为 `ps/driver/asr_mic_archive.c/.h`；正式module组合这些helper、session和period核心，禁止helper自行查DT、申请DMA、访问CSR或录音。测试封装只能发布标为synthetic的CPU字节；内核未运行时只记录Kbuild，不把C模型或QEMU用户程序的通过写成Linux fops/kref实测。

正式module的加载参数冻结为：bool `allow_mic_capture`默认0，charp `run_id`默认空，charp `mode`默认空，ullong `epoch`默认0；所有参数加载后0444只读。必须显式allow_mic_capture=1、run_id符合7.2、mode=short/long、epoch非零才注册并安排一次后台执行；缺opt-in返回−EPERM，非法参数返回−EINVAL，无DMA/CSR副作用。这里只定义最终adapter入口，离线archive helper自身不触发该流程。

只读 `status` getter在短锁下复制一致快照后格式化，至少含 `session_id,epoch,phase,result,completed,safe,quarantine,record_published,dma_buffers,dma_bytes,descriptor_refs,lease_refs,context_refs,executor_refs,channel_refs,timer_refs,worker_refs,archive_bytes,reader_refs`。内部session enum与Linux result errno分别标清；PENDING映射−EINPROGRESS，SUCCESS为0，ERROR为−EIO，CANCELLED为−ECANCELED，TIMEOUT为−ETIMEDOUT，OFFLINE为−ENODEV。completed表示历史终态已确定；safe表示DMA相关资源实际安全释放，不能从completed推导safe。OFFLINE后迟清理可令safe=1，quarantine仍保留离线历史，不自动重新采集。

archive record只含不可变CPU数据、长度、mode/P/N/L、session/epoch和CRC，不含DMA地址、channel、MMIO指针或session状态机指针。constructor从稳定的caller CPU字节私有复制，再核对精确4L长度、24位符号扩展及CRC；无论成功失败，caller始终拥有输入，之后改变或释放原输入不得影响record。内部使用配对的kvalloc/kvfree且不导出可写record指针；不把DMA coherent buffer直接封装成archive。暂存与私有copy并存最多增加另一份4L CPU容量，caller完成交接后释放暂存；将这次复制计入COPY阶段，不在最终publish后补数据。

record使用kref：创建者初始持1；registry在发布锁内先取得自己的引用再安装指针；每个成功open在同一锁内取record引用；release仅put本fd引用。注销先从registry摘除，再put registry引用；最后一份引用退出才free CPU字节。fops.owner=THIS_MODULE保护模块代码，不能代替record kref，反之record kref也不能代替module pin。这个取引用先于跨线程交付的规则依据[Linux kref文档](https://docs.kernel.org/core-api/kref.html)。

已验收session view没有CRC字段，不为helper修改它。执行器在COPY被session接受的锁边沿保存独立seal结构，含相同ID、expected_bytes及实际source/axis/cpu CRC；最终helper将这个seal、view和私有record绑定。fixture可人工构造view/seal来测试门控，但必须标为synthetic gate测试，不能将这种对象声称为实际session或硬件事实。

helper的内部C接口冻结如下，u32/u64为Linux定宽类型：

```c
struct asr_mic_archive_meta {
    struct asr_mic_finite_id id;
    u32 mode;                 /* 0 short, 1 long */
    u64 sample_count;
    u32 crc32;
};
struct asr_mic_archive_seal {
    struct asr_mic_finite_id id;
    u64 expected_bytes;
    u32 source_crc32, axis_crc32, cpu_crc32;
};
struct asr_mic_archive_view {
    int result;
    u32 registered, closing, published, registry_refs;
};
struct asr_mic_archive_stats {
    u64 record_gets, record_puts, records_freed;
    u64 live_records, reader_refs, archive_bytes;
};
```

record私有，registry由caller提供零初始化storage并保持到unregister返回及外层使用者退出。全部函数以 `asr_mic_archive_` 开头：

| 签名后缀 / 参数 | 结果及引用合同 |
|---|---|
| record_create(const void *data,size_t bytes,const meta *m)→record* | 成功返回私有record及caller持有的初始kref=1；错误用ERR_PTR。ID非零、mode/P/N/L/bytes非法为−EINVAL；坏24位符号扩展或CRC为−EBADMSG；分配失败−ENOMEM |
| record_get(record*) / record_put(record*)→void | get要求caller已有活引用；put交还一份。最后put才free一次 |
| register(reg,struct device *parent,const char *name)→int | 初始化并注册misc，初始result=−EINPROGRESS。parent可NULL用于无硬件fixture，name为长期常量；不覆盖已活跃registry |
| publish(reg,record,const session_view*,const seal*)→int | 不消费caller引用；成功在registry锁内另加一份registry引用并安装record |
| set_failure(reg,int error)→int | 仅接受−EIO/−ECANCELED/−ETIMEDOUT/−ENODEV，pending转失败；其它error为−EINVAL |
| unregister(reg)→void | 幂等关闭；锁内closing及摘指针、解锁deregister、put registry引用；不等待reader主动close |
| observe(reg,archive_view*)→void | 短锁一致快照；published表示本registry曾成功安装record，detach后保持该历史值 |
| get_stats(archive_stats*)→void | 只读module/helper生命周期统计，不取得record引用 |

publish须phase=TERMINAL、RESULT_SUCCESS、record_sealed=record_published=1、publication_count=1、resources_released=release_allowed=1、device_offline=0。view.expected_bytes、record bytes、seal.expected_bytes相等，三份ID完全相同，record CRC等于seal的source/axis/cpu三项CRC。gate未齐（含record_sealed=0）返回−EAGAIN；错误身份/长度/CRC、非法字段或明确最终非SUCCESS为−EINVAL。closing优先返回−ENODEV；registry已有发布或失败终态返回−EALREADY，不替换旧record。set_failure也遵守closing/已终态优先；失败record从不安装。

stats为独立于registry存储的module级统计，旧fd的record.release不访问已注销registry。record_gets包括成功constructor的初始一份及每次新增引用；record_puts计每次归还；reader_refs计成功open对应的file description，dup不增它。live_records和archive_bytes按仍存活的私有record计，detach后仍由reader持有时不能提前归零。计数仅作诊断，不代替真正kref/锁；fixture按初始baseline验证增量，不能因附加负例构造过record便假设历史freed永远等于1。

misc设备名 `/dev/asr_mic_capture_test`，mode=0400，动态minor。可在任务pending时注册以提供明确open拒绝；只有成功发布record才可读。其调用合同为：

| 操作 | 结果 |
|---|---|
| open只读，registry正在注销 | −ENODEV，不取得record引用 |
| open带写访问或O_TRUNC | −EACCES；不建立写路径 |
| open只读，pending/尚未发布 | −EAGAIN；非阻塞与阻塞open相同，不在open等待采集 |
| open只读，失败终态 | ERROR→−EIO、CANCELLED→−ECANCELED、TIMEOUT→−ETIMEDOUT、OFFLINE→−ENODEV |
| open只读，成功record | 在锁内取kref，file.private_data改为该record，独立f_pos=0 |
| read | 最多返回min(count,bytes−pos)个原始PCM32LE字节，允许非word对齐read；只访问本fd的record |
| read到EOF或count=0 | 返回0；不发EOF硬件命令、不释放record、不重新采集 |
| copy_to_user部分/完全失败 | 已复制部分按正常短read返回并推进相同字节数；一字节未复制为−EFAULT且位置不变 |
| llseek | 只支持SEEK_SET/CUR/END，checked运算且结果在[0,bytes]；负值、越界、溢出或其它whence为−EINVAL且位置不变 |
| release | put本fd的record引用，返回0；不cancel、不调用DMA/CSR、不改变历史结果 |
| mmap / ioctl | 分别−ENODEV / −ENOTTY；没有地址共享或控制命令 |

open与注销必须解决锁序：在registry锁内置closing并摘除record，释放该锁后再misc_deregister，不能持registry锁调用deregister。Linux 6.12的misc_open在misc全局mutex内调用自定义open，而deregister也取该mutex；反向锁序会死锁。deregister返回前registry/misc存储必须仍存活；成功open已转为独立record引用，之后read/release不再访问registry。[Linux 6.12 misc实现](https://raw.githubusercontent.com/torvalds/linux/v6.12/drivers/char/misc.c)及[注册生命周期说明](https://docs.kernel.org/driver-api/misc_devices.html)是这个helper的内核依据，目标BSP仍须确认对应实现一致。

module自引用用于保护尚未安全退出的provider/callback/executor；fd的fops.owner和record kref保护读档，两者分开计数。正常发布前supervisor须停止并同步；最终worker可只保留执行发布/退出的引用，但其DMA/MMIO/copy guard必须为0，不能再执行硬件动作。module_exit先同步退出所有work/timer，再撤注册及释放registry；不能在worker尚可访问session时先free。若任何停止证明未成立，保留硬件可能访问的对象和self-pin，不能借自动devm回收绕过隔离。实际platform remove/overlay协调属于后续真实adapter验收。

离线验收至少覆盖pending/失败/成功open、两个fd独立seek/read、任意分段重建完整raw、EOF、越界seek和用户拷贝失败模型；open与unpublish两种锁序；注销后已有fd仍完整读历史record；最后put只free一次且无DMA调用。目标Kbuild保存固定headers/vermagic/编译器/命令/退出码及模块hash。缺少可加载匹配内核时，实际misc并发、module unload与copy_to_user故障明确NOT_RUN，不以host模型替代。

当前已有可用的Ubuntu 22.04 VM：x86_64 Linux `5.15.0-203-generic`、匹配headers、可用sudo和modules_disabled=0，因此允许一个有限的无硬件原生内核fixture工作流。测试模块固定为 `asr_mic_archive_fixture.ko`，设备为 `/dev/asr_mic_archive_test`，不匹配DT、不申请DMA、不访问CSR。ARM Linux 6.12仍单独做目标Kbuild，不能把VM的5.15运行说成目标6.12运行。

fixture的显式参数为allow_synthetic_archive=1、mode=short/long、非零epoch；fixture session_id=1。未opt-in为−EPERM，非法mode/epoch为−EINVAL。0200写权限的command接受 `publish,error,cancel,timeout,offline,detach`，允许echo的末尾LF；其它−EINVAL。前五项仅pending接受，之后−EALREADY；detach可从任一未closing状态摘除设备，重复−EALREADY。error/cancel/timeout/offline分别调用set_failure对应errno；publish构造明确标记synthetic的view/seal，不能调用真实session executor。

fixture合成PCM oracle固定：i=0..4依次为−8388608、−1、0、1、8388607；i>=5时，`v24=(i*65537+(epoch & 0xffffff)*257+0x123456)&0xffffff`，bit23为1则减2^24，最后符号扩展成PCM32LE。独立用户程序全字节推导，不从record内部生成预期。publish后改变/释放原输入可验证私有复制隔离。

0444的fixture status固定一行：

```text
version=1 synthetic=1 result=<signed_errno> registered=<0|1> closing=<0|1> published=<0|1> registry_refs=<0|1> reader_refs=<u64> live_records=<u64> record_gets=<u64> record_puts=<u64> records_freed=<u64> archive_bytes=<u64>
```

fixture可在init做独立helper负例selfcheck，失败必须注销并返回非零；后续按初始统计baseline比较正常record的增量。原生VM最少验证pending open、写拒绝、两fd独立read/seek/完整hash、EOF、非法seek、mmap/ioctl拒绝、四种失败终态、detach后旧fd继续读取；持有reader时rmmod应因module引用而拒绝，全部close后gets/puts平衡、live_records/bytes为0且该record只free一次，然后成功卸载。detach后新路径通常为ENOENT，竞争中的open可为ENODEV，二者不混同数据失败。整个测试结束不得留下模块、设备节点或后台任务；保存实际insmod/status/errno/read hash/rmmod原始记录。该fixture不涉及真实MIC数据，也不证明真实provider停止。

### 6.7 下一PS小片：CSR事实桥与虚拟executor

事实桥接受只读raw CSR快照、实际DMA/provider诊断、period view和引用账本，生成6.3的facts；不生成新的硬件接口或自定寄存器值。CSR offset/掩码仍取第5节及后续同源生成的PS profile header。首次纯PS实现可只提供portable raw snapshot解码器和caller ops，以fake backend测试，无需访问开发板。

最小CSR访问依赖为caller提供的 `csr_read(opaque,local_offset,u32_out)`、`csr_write(opaque,local_offset,u32_value)`和 `monotonic_ns(opaque)`；返回值/时间均来自backend。每次访问记录offset、值、读写方向、session/epoch、动作ticket和调用时刻；一个读失败不能被零值掩盖。实际Linux只在已拥有并校验的reg范围内使用readl/writel，wrapper返回成功不等于捕获了平台总线abort。mock可以延迟或失败这些调用，但只能声称覆盖适配器反应，不能声称测过AXI或板时序。

快照先读有效性/状态和ACTIVE_EPOCH，再读取冻结的低高字段，末尾再次读状态/epoch；两端epoch必须相同且等于当前session、所需VALID仍在且没有新错误。SOURCE_VALID以前的source counters、DRAINED以前的axis counters、缺CLOCK_VALID的首末时间不得转成健康facts。固定64位快照可按低高字读，但不得将改变中的两字拼成一个成功记录；mock应改变任一端状态/epoch来验证拒绝。CONFIG/ARM/START读回也必须基于实际字段，不以已经发出命令替代接受证据。

硬件raw ERROR保持原值留证。捕获阶段的新错误先调用session.fail并联动period invalidation；清理阶段只把新的停止/reset错误放入facts.error_mask，旧sticky错误另带诊断，不反复阻塞合法STOP/RESET。supervisor在同一锁内tick两个核心，观察period OFFLINE时调用命名明确的桥接helper（例如note_period_offline），以真实now和完整period view进入6.4的typed离线分支，不伪造未来deadline，不手写session终态字段。

虚拟executor应分别提供可控prepare/submit、issue、source CONFIG/START/ABORT、snapshot读取、copy、provider terminate/synchronize、局部reset和release步骤。submit得到cookie后先bind并发布完整context，再取得ISSUE许可；源START之前真实ARM条件必须成立。每一动作仅消费对应claim票据一次，结束时将实际结果complete；mock必须能在各动作前/中/后注入cancel、期限、错误或旧对象事实，并记录资源分配/持有/释放。不能只用一个无条件返回所有成功flags的run_action桩完成验收。

第一份无需板的交付以archive helper、raw事实解码/虚拟执行测试和固定目标Kbuild为界；真实DMA channel、IRQ、Codec、CSR写入和录音均NOT_RUN。正式platform adapter的组合运行在后续恢复接板后单独验收，旧P3探针及生产UAPI保持原样。

#### 6.7.1 portable最终快照与DMA停止诊断桥

本子片源码固定为 `ps/driver/asr_mic_capture_facts.c/.h`，纯C11/内核可编译，不执行write、等待、timer、provider调用或内存分配。单一配置为 `configs/verification/mic_finite_board_test.json`，schema=`mic-finite-ps-control-v1`、profile=`m1-m5-mic-finite-test-v1`、deployable=false；本轮generator只输出带来源hash的 `asr_mic_finite_board_generated.h`，不生成或修改PL。C常量使用ASR_MIC_PS_前缀，覆盖第5节寄存器、ID、状态/error掩码、两模式与参考时钟，以及本节DMA只读诊断掩码。测试的预期从本合同独立推导，不能import被测decoder或生成头作为Golden。

公开别名 `asr_mic_facts_u32/u64` 在kernel/host分别映射Linux定宽类型/stdint。以下u32/u64指这些别名：

```c
struct asr_mic_facts_expect {
    struct asr_mic_finite_id id;
    u32 mode;
};
struct asr_mic_csr_io {
    void *opaque;
    int (*read32)(void *opaque, u32 local_offset, u32 *value);
};
struct asr_mic_csr_snapshot {
    u32 regs[48];
    u64 valid_mask;
    u32 status_before, error_before, status_after, error_after;
    u64 epoch_before, epoch_after;
    u32 anchors_valid, io_failed_offset;
    int io_error;
};
struct asr_mic_dma_stop_diagnostics {
    struct asr_mic_finite_id id;
    u32 valid;
    int terminate_rc;
    u32 cr, sr, irq_synced, callbacks_synced, context_refs, executor_refs;
};
struct asr_mic_facts_decoded {
    struct asr_mic_finite_facts facts;
    u32 reason, raw_error_mask, period_proof_mask;
};
```

expect的session_id/epoch非零，mode只能0/1。返回类型 `enum asr_mic_facts_rc`，常量前缀ASR_MIC_FACTS_RC_，精确为OK=0、INVALID=1、IO=2、NOT_READY=3、STALE=4、UNSTABLE=5、PROTOCOL=6、SOURCE_ERROR=7、COUNTS=8、CRC=9、CLOCK=10、DMA_ERROR=11、UNSAFE=12。三函数前缀 `asr_mic_capture_facts_`：`read_final(const io*,snapshot*)`、`decode_final(const expect*,const snapshot*,decoded*)`、`decode_stop(const expect*,const stop_diagnostics*,decoded*)`。输出非NULL时先清零，snapshot.io_failed_offset初始化UINT32_MAX；NULL/非法参数返回INVALID。decoded.reason使用已有ASR_MIC_FINITE_REASON枚举，不另造session结果。

read32返回0并填写实际u32才是成功；负errno为读取失败；正值为backend违约。reader只读一遍，不自行重试或提供now。每次成功立即标记对应有效项，任一步负错误立即IO并保留prefix/failed_offset/实际负io_error；正值为INVALID并保留positive io_error和offset。无效输出不能因默认0被当作硬件0。

reader的完整ready路径恰48次读，顺序固定：

1. ID四项：00、04、08、0C。
2. before锚：STATUS14、ERROR18、ACTIVE_EPOCH_LO B4、HI B8。
3. **先资格检查**：四ID不符或STATUS/ERROR保留位非零为PROTOCOL；合法前ERROR非零为SOURCE_ERROR；FAULT=1而ERROR=0为PROTOCOL；SOURCE_VALID/CLOCK_VALID/DRAINED的CSR位mask `0x1A0` 未齐为NOT_READY。上述情况均在第8次读后立即结束，不读payload或after锚。
4. 资格齐全才读body：MODE20，然后2C至B0每4bytes升序，再BC，共36项。
5. after锚再次读14、18、B4、B8，共4项。全部成功只表示完整raw读到，返回OK后仍须decode_final；不凭reader OK认为录音健康。

ID/body40项保存于regs[offset/4]，valid_mask对应位，完整mask为 `0x00009FFFFFFFF90F`。锚另存字段；anchors_valid bit0..3分别对应before四次成功，bit4..7对应after四次成功，完整0xFF。epoch按实际低/高字组合；不读WO COMMAND10、HOST_FLAGS1C或影子epoch24/28。这个早退保证第5节要求的VALID/DRAINED以前不读相应u64结果；不能将48读写成无条件路径。

reader没有expect，early SOURCE_ERROR只是带前锚的原始观测。caller在传播session.fail前必须确认前四锚完整、epoch_before等于当前epoch，且持有当前session/ticket身份；不同epoch记为stale并丢弃，不让旧sticky错误污染新session。前锚不完整不能将某个ERROR字归为本epoch；IO失败仍按当前访问动作的错误处理。early non-OK的prefix不是完整snapshot，不能绕过read返回码直接给decode假成功。

reader与dispatcher共用纯函数 `asr_mic_capture_facts_classify_prefix(const struct asr_mic_csr_snapshot*)`，返回同一facts RC。NULL、前四anchor位或四个ID有效位不齐、io_error非0为INVALID；否则只按上述四ID、保留位、ERROR、FAULT、VALID顺序分类前锚。OK只代表可继续读body，不代表最终录音成功。该函数不读取IO、不修改snapshot、不检查epoch归属；reader第8读后调用它，dispatcher先验证自身严格prefix格式和当前epoch后再调用。共享的是实现中的规范判定，独立测试仍自行推导oracle。

decode_final按以下顺序判定，非OK时成功flags/proof始终0：

| 检查 | 返回 / reason |
|---|---|
| expect非法、anchors_valid未知位、io_error正值 | INVALID |
| snapshot.io_error负值 | IO，不接受prefix |
| 正常snapshot的io_failed_offset非UINT32_MAX、anchors不为FF、valid_mask不恰等完整mask | INVALID |
| 四ID不等4D494346/80000001/F2000401/F2040001 | PROTOCOL / PROTOCOL |
| epoch_before不等epoch_after | UNSTABLE |
| 两端epoch稳定但不等expect.capture_epoch | STALE |
| STATUS有0x1FF以外位，或ERROR有0xFF以外位 | PROTOCOL / PROTOCOL |
| 当前稳定epoch的任一端合法ERROR非零 | SOURCE_ERROR / SOURCE；facts.error_mask为两端ERROR的OR |
| 任一端FAULT=1但两端ERROR的OR为0 | PROTOCOL / PROTOCOL |
| 无错误但两端STATUS不同 | UNSTABLE |
| 稳定STATUS缺final必要mask0x1B7 | NOT_READY |
| MODE/P/L、事务ACK18、逐byte ACK54或LAST_WRITE00110255不符 | PROTOCOL / PROTOCOL |
| source/push/axis/ref_count不为L，drop/first_gap非0，axis_packets不为N | COUNTS / COUNTS |
| source/axis CRC不同 | CRC / CRC |
| 以下任一整数时钟检查失败 | CLOCK / SOURCE |

snapshot格式完整后可保留raw_error_mask为两端原始ERROR的OR，即使后续profile/epoch拒绝，它也只是未归属的raw诊断；不得截掉未知位。只有当前稳定epoch的SOURCE_ERROR才将它放facts.error_mask。CLOCK来自软件检验原始计数，不伪造硬件ERROR.CLOCK=2；原始ERROR可能仍为0。NOT_READY、STALE和UNSTABLE不是本函数给出的成功或新source错误。

final必要CSR mask0x1B7为CODEC_READY、RESET_READY、CONFIGURED、SOURCE_CLOSED、DRAINED、SOURCE_SNAPSHOT_VALID、CLOCK_SNAPSHOT_VALID；不额外假定RUNNING bit3在终态为0。最终flags仅设置session的CODEC_READY、RESET_READY、WINDOW_VALID、SOURCE_CLOSED、DRAINED、SOURCE_VALID、CLOCK_VALID，并复制source/push/drop/axis/ref计数、packet数和source/axis CRC。facts.period、CPU数据、callback/停止proof字段仍0，必须由caller从真实period/provider/复制事实补齐；这个桥不能自造CALLBACKS_DRAINED或ALL。FIFO_HIGH_WATER为纯诊断，允许其保守上界超过512，本轮不添加HWM<=L等额外健康门槛。

时钟检查只用精确整数：REF_HZ=WINDOW_CYCLES=100000000，M/B/R均非零；将4B/64R提升到u64后比较绝对差<=5/65，R在[47760,48240]。last_sample_ref>first_sample_ref；last_lrck>=first_lrck且差L−1；ref_count前面已要求L。令num=(L−1)×100000000，sample参考跨度必须位于闭区间 `[ceil(num/48240),floor(num/47760)]`：

| mode | num | 最小跨度 | 最大跨度 |
|---|---:|---:|---:|
| short | 819100000000 | 16979685 | 17150335 |
| long | 26214300000000 | 543414180 | 548875628 |

generator可从同一参数checked生成这些常量；decoder不计算浮点Fs、不对raw任意u64做可能溢出的乘除。特别避免ARM kernel裸动态u64除法引入不受支持的运行时除法符号。CPU/WAV导出阶段仍按7.2从原始整数生成可读频率/ppm，不能把此处通过区间当作已测真实频率值。

decode_stop仅检查caller提供的独立音频S2MM停止诊断，不执行terminate或DMA寄存器写入，也不读M1源ERROR。规则依次为：

| 输入/缺项 | 返回 / reason |
|---|---|
| ID格式非法，valid/irq_synced/callbacks_synced不是0或1，terminate_rc>0 | INVALID |
| 合法ID不等expect ID | STALE |
| valid=0 | NOT_READY |
| terminate_rc<0 | DMA_ERROR / STOP |
| SR & 0x770 非零 | DMA_ERROR / DMA |
| 以下任一实际停止条件缺失 | UNSAFE / STOP |

实际停止条件为CR.RUN bit0=0、CR.RESET bit2=0，SR.HALTED bit0=1、SGIncld bit3=1，SR中IRQ位0x7000为0；irq_synced=callbacks_synced=1、context_refs=executor_refs=0。SR.IDLE不作条件，不强制无关CR/SR位全零。只有全部成立才OK，输出facts.flags为DMA_QUIET|CALLBACKS_DRAINED，period_proof_mask为已有DMA_QUIET|CALLBACKS_DRAINED|EXECUTOR_QUIET=25。source quiescent、stream clear、RESET_READY和ALL均不得由本函数推导。stop的raw_error_mask和facts.error_mask恒0；原CR/SR/terminate返回用于DMA诊断，不能把DMA位当M1源错误位。

#### 6.7.2 本子片独立验收

用fake read32核对ready路径48个offset及次序、8读早退、禁止offset、48个位置逐一负错误和正返回违约、每个prefix valid位；只在完整ready路径进入最终decoder。独立构造short/long raw检查四ID、保留位、两端epoch/status、旧epoch带ERROR不归当前、错误优先、缺VALID、counts/CRC与每个clock边界。至少覆盖min−1/min/max/max+1参考跨度、u64首末端差、零/反向计数、M/B/R容差恰边及HWM>512仍健康。测试不得从生成C头导入预期span/掩码。

STOP逐个缺失terminate、CR/SR、IRQ/回调同步和引用证明都不可获得成功flag/proof；SR.IDLE=0/1都能在其它条件成立时通过，DMA错误优先于普通UNSAFE。成功仅proof25、绝非31。Windows/Ubuntu宿主、ARM32用户QEMU与目标Kbuild分别保存源码/profile/header hash及命令；这些是读序和事实归约的PS证明，真实AXI读取、源时钟、DMA停写仍待接板。

### 6.8 最小PS caller与只读transaction dispatcher

首片 `ps/driver/asr_mic_finite_dispatch.c/.h` 提供三个可立即独立验收的helper：构造profile plan、分类已获ISSUE票据的ARM事实、将最终CSR快照与真实period/barrier绑定。它只接受const views，不拥有core state、不调用mutator、不分配内存、不读写CSR，不新增FSM、线程、锁或timer。独立测试建议入口 `tests/dma/mock/test_mic_finite_dispatch.c`；测试侧fake caller用实际period/session API完成编排和受控副作用记录。COPY/STOP/RESET的自动执行器及真实platform adapter留待后续小片，不能把这三个helper称作已经完成Linux采集驱动。

类型中的u32/u64复用asr_mic_facts_u32/u64；结构为：

```c
struct asr_mic_dispatch_plan {
    struct asr_mic_facts_expect expect;
    struct asr_mic_finite_cfg session_cfg;
    struct asr_audio_period_cfg period_cfg;
    u64 samples, bytes;
};
struct asr_mic_dispatch_arm {
    struct asr_mic_finite_id id;
    u32 valid, consumer_ready;
    u32 cr, sr, curdesc, taildesc, expected_tail;
    u32 source_status, source_error;
    u64 source_epoch, source_limit;
};
struct asr_mic_dispatch_barrier {
    struct asr_mic_finite_id id;
    u32 valid, irq_synced, callbacks_synced, context_refs;
};
struct asr_mic_dispatch_output {
    struct asr_mic_facts_decoded decoded;
    u32 ready_mask;
};
```

所有函数返回既有 `enum asr_mic_facts_rc`，前缀 `asr_mic_finite_dispatch_`：

- `build_plan(const id*,u32 mode,plan*)`。
- `classify_arm(const plan*,const session_view*,const period_view*,const ticket*,const arm*,output*)`。
- `classify_capture(const plan*,const session_view*,const period_view*,u32 read_rc,const snapshot*,const barrier*,output*)`。

非NULL输出每次先清0；NULL、非零ID要求不满足、非法mode/枚举/bool、plan任何字段不等本profile精确构造结果均INVALID。所有判断按命名字段，不用struct padding做外部ABI。INVALID/STALE/NOT_READY未另指定reason时保持NONE；PROTOCOL的reason为PROTOCOL。非OK的flags、ready_mask、period_proof_mask始终0，允许表中明确的原始错误诊断。

build_plan的mode0/1分别构造P4096、N2/64、L8192/262144、bytes=4L；period cfg为slot_count=N、period_samples=4096、sample_rate_hz=48000、valid_bits=24、min_ready=N、recovery_budget_ns=1000000000。session cfg使用相同ID/P/N，config/arm/cleanup预算分别3000000000/1000000000/1000000000 ns，capture预算为 `ceil(L*1e9/47760)+2e9`，short=2171524289、long=7488777220 ns。这些预算及派生常量从6.7同一个PS config/generator产生；扩展该配置后重新记录hash，不生成PL或宣称旧bitstream采用了新PS产物。

#### 6.8.1 ARM分类

classify_arm按以下顺序判定；这里输入是ISSUE后、源START前的诊断，区别于6.7的最终数据快照：

| 检查 | 返回 / reason |
|---|---|
| ticket.serial=0或ticket.action不是ISSUE | INVALID，即使view的inflight serial也为0 |
| session/arm/ticket ID不等plan，或非零ticket.serial不等当前inflight serial | STALE |
| session非PENDING/ARM，prepared!=1、issued!=0或inflight_action不是ISSUE | NOT_READY |
| period epoch或slot_count不匹配plan | PROTOCOL |
| period非PREPARING或epoch_valid=0 | NOT_READY |
| PREPARING中device_slots/descriptor_refs不为N，available/queued/complete/cpu_owned/lease_refs非0，next_sequence不为N或expected_sequence非0 | PROTOCOL |
| arm.valid=0 | NOT_READY |
| source_epoch不等当前epoch | STALE，在source_error归因之前 |
| source STATUS/ERROR出现已定义mask以外位 | PROTOCOL |
| 当前source_error非零 | SOURCE_ERROR / SOURCE，facts.error_mask保留实际值 |
| source FAULT=1但source_error=0 | PROTOCOL |
| DMA SR & 0x770 非零 | DMA_ERROR / DMA |
| source_limit不等L，或START前出现RUNNING/SOURCE_CLOSED/DRAINED/SOURCE_VALID（mask0xB8） | PROTOCOL |
| CODEC_READY/RESET_READY/CONFIGURED/CLOCK_VALID（mask0x107）未齐，或consumer_ready=0 | NOT_READY |
| 以下DMA ARM条件任一缺失 | UNSAFE / DMA |

source_epoch匹配后即可将source_error完整保留在decoded.raw_error_mask；未知位导致PROTOCOL时也不截断。旧source_epoch在此前返回STALE，raw_error_mask保持0。valid与consumer_ready必须为0/1，不能把其它数当true。

DMA ARM条件为CR.RUN=1/RESET=0、SR.HALTED=0/IDLE=0/SGIncld=1、IRQ位0x7000=0，CR coalesce[23:16]=N，expected_tail非零且TAILDESC完全匹配。CURDESC只保留诊断，不要求它等于首BD，不因预取位置增加未经实际provider证明的强条件；DMA地址范围、alignment和provider身份由真正资源adapter验证，本helper不编程地址。

成功输出ready_mask=ASR_AUDIO_PERIOD_READY_ALL（7），facts.flags仅DMA_ARMED，facts.period为输入的真实PREPARING view；不能把phase手写成RUNNING。caller在同一状态锁下重新tick并确认当前票据、取消/期限及period仍可推进，才调用period.run(READY_ALL)。仅其OK后重新observe实际RUNNING view，替换完成facts.period，再complete ISSUE。这个先分类、后真实状态转移的边界不能用构造view代替。

#### 6.8.2 最终capture绑定

classify_capture首先检查session ID匹配plan（否则STALE）；session须PENDING/CAPTURE且start_accepted=1，否则NOT_READY；period epoch/slot_count须匹配plan，否则PROTOCOL。它不在COPY/清理阶段重新发布初始完成证据，既有supervisor仍按6.4处理独立错误和period OFFLINE。

read_rc只能为reader实际可能返回的OK、INVALID、IO、NOT_READY、PROTOCOL、SOURCE_ERROR；其它值INVALID。INVALID/IO原样返回。early NOT_READY/PROTOCOL/SOURCE_ERROR必须是完整8读prefix：valid_mask=0xF、anchors_valid=0xF、io_error=0、io_failed_offset=UINT32_MAX，否则INVALID。先比较epoch_before，旧epoch直接STALE；当前epoch再按6.7 reader前锚规则重推返回码，与传入read_rc不一致为INVALID。SOURCE_ERROR保留实际raw/error mask和SOURCE reason。read_rc=OK则必须调用真实decode_final，非OK分类原样返回，不能以独立抄写的简化检查绕开桥。

只有raw健康后才绑定callback屏障：barrier ID零或布尔非法为INVALID，合法旧ID为STALE；valid/irq_synced/callbacks_synced未齐或context_refs>0为NOT_READY。period非RUNNING或epoch_valid=0也为NOT_READY；CPU_OWNED/lease_refs非0、next_sequence不为N或expected_sequence非0为PROTOCOL，表明已发生本阶段不允许的消费。complete_slots未到N、available/queued/device尚未全0、descriptor_refs既非0也非N时NOT_READY，不能把退休中的view提前归为完整稳定组。

全部成立才OK：复制6.7解码的硬件facts，加CALLBACKS_DRAINED，加入当前真实period view并令callback_refs=0；ready_mask和stop proof仍0，CPU复制字段仍0。caller随后在同一锁边沿用当前now调用session.capture，再依据其view申请COPY许可；本函数不直接声明record_sealed或record_published。

#### 6.8.3 fake caller时序与验收边界

测试caller显式执行以下真实core流程并记操作日志，fake backend不接触任何板资源：

1. build_plan，准备有界slot storage/唯一allocation身份/CPU缓冲；真实period.init/begin_epoch，session.init；按CONFIG票据完成已分类的配置事实。
2. claim PREPARE后逐slot：period.queue保留descriptor义务，fake prep/submit产生不可变cookie和完整callback context，再bind_cookie、device。每步都检查RC；全部N完成才complete PREPARE，绝不在PREPARE中issue。
3. claim ISSUE后记录一次fake issue，提供ARM raw给classify_arm；按6.8.1实际period.run、更新真实view、complete ISSUE。之后才claim START并记录一次源START/接受见证。正常healthy callback仅在源START以后产生。
4. callback逐个调用实际period.complete，覆盖乱序/相同重复/冲突/旧身份；通过真实read_final及classify_capture取得完整绑定后才session.capture与COPY许可。没有完整barrier不能消费。
5. COPY用实际period.acquire/release、独立buffer/CRC和唯一EOF前的归档规则；STOP/RESET/RELEASE继续调用已验收core API及6.7 decoder，分别记录fake proof来源。收尾只有session.publish可给成功，不能以classifier OK直接对外给record。

每次core变更使用同一调用方锁和真实/虚拟单调now；原有独立supervisor规则不在dispatcher里重新实现。分类发生后到提交前仍须重查当前票据与期限，const view只是一份观察，不能成为可跨取消无限使用的授权。

cancel可以落在PREPARE的queue、submit、bind、device之间。caller必须保留已建立的descriptor/context义务，核对每个后续core返回；一旦period进入RECOVERING，不补报整批PREPARE成功，也不凭分类函数继续submit/issue。已许可动作退出后用SKIPPED归还票据，再依停止证明清理；不能因某个bind返回BUSY/STALE就释放可能已交给provider的对象。

ISSUE可重入触发callback，所以context/cookie/DEVICE必须在此前全部建立。当前策略依赖源门控：healthy callback不应在period.run与START之前出现；在PREPARING收到它时，真实period核心会作PROTOCOL恢复，caller不得继续正常ARM/START。若先收到真正DMA ERROR，先保留该真实session首错并记录period原始裁定，不能为了成功测试把早callback延后或改cookie。fake caller覆盖这个失败入口，但不声称证明真实provider不会出现它。

独立用例至少覆盖两模式精确plan/预算、所有ARM缺项、不同CURDESC仍成功、缺/错TAIL、旧ticket、PREPARE中取消、ISSUE中早callback、健康全链及COPY前全部门槛；重点用旧epoch的前锚ERROR得到STALE后，让当前epoch健康完成，证明旧sticky没有污染当前首错。再覆盖final snapshot有效而barrier缺失/旧ID、乱序callback、consumer提前acquire拒绝、view分类后cancel/到期使提交停下。用前后状态快照确认三个helper自身没有变更core或执行副作用。

本片可冻结PS结构构造、事实归属、caller顺序与拒绝行为；实际寄存器读取可达性、DMA预取/IRQ时序、callback并发、source门控、停止/reset/释放仍须Linux adapter及接板证据。按Windows、Ubuntu sanitizer、ARM用户QEMU、目标Kbuild分别报告，保持synthetic/deployable=false，不恢复PL工作。

## 7. 本地读取、WAV与ARM32输入

独立测试模块建议名 `asr_mic_sg_probe.ko`，载入必须显式 `allow_mic_capture=1`（默认0）、唯一run_id和mode=short/long；背景执行一次，禁止隐式循环录音。只读result/completed/safe/quarantine沿用有限probe的可观察语义；insmod成功不是录音PASS。

读取面为独立只读misc设备 `/dev/asr_mic_capture_test`，只在成功封存并完成DMA安全清理后允许open；此前返回EAGAIN，失败返回相应错误。read/seek只访问固定长度的CPU录音副本，不支持写/mmap/ioctl DMA地址。fops.owner及每open的记录引用保证打开文件阻止模块卸载；关闭文件只释放该副本引用，不触发新的采集或改变硬件。模块卸载时在无reader后释放保留副本。分别报告 `dma_buffers=0` 与仍供读取的 `archive_bytes=4L`，不把尚存录音副本记成内存泄漏或账本归零。

用户态工具只将本次数据保存到板上指定run目录和用户授权的项目工作区证据目录。原始文件格式固定：

| 产物 | 编码和校验 |
|---|---|
| `capture.pcm32le` | 恰4L字节；每样本signed24右对齐并符号扩展至32-bit；little-endian；高byte必须等于bit23符号扩展 |
| `capture.wav` | 首选标准mono PCM24 packed，恰3L数据字节；每个原始word取低3个little-endian字节；WAV sample_rate=48000为名义值，block_align=3、byte_rate=144000 |
| `capture.json` | run/profile/bit/module/provider hashes、模式、epoch/P/N/L、原始计数/CRC、名义Fs、独立FCLK实测Fs和ppm、时钟参考身份、已知声源状态、raw/WAV SHA-256、命令/退出码 |
| `wave16k.f32le` | M2输出IEEE binary32 little-endian，模型rate16000；输出长度及EOF由实际输入数校验 |

WAV header中的48000不能作为采样率实测；实际估计值及不确定度保留在sidecar。PCM24 WAV的低3byte往返符号扩展后应逐样本等于PCM32LE。禁止把右对齐24有效位直接写成普通PCM32 WAV：那会产生错误等效幅度。若另导出PCM32 WAV，必须显式左移8位并声明转换；首片不需要此变体。

ARM32新runner验证完整PCM32LE长度与manifest后，按P=4096构造有序 `PeriodMetadata`/`PeriodLease`，W=24、flags=0、sequence0..N−1、first_sample_index=sequence×P、名义Fin=48000；调用现有PeriodIngest复制并恰一次release，Normalizer除以2^23。沿用已验证StreamResampler参数Fin=48000/Fout=16000/cutoff7600/num_zeros6和AudioFrontend顺序/EOF规则，输出应为 `ceil(L/3)`：short2731、long87382个样本。period末尾全部完整，不添加伪造尾样本。

用户态回放的lease来自已封存文件buffer，与内核真实DMA lease分层记录；不得称为生产用户态直接持DMA lease。可在ARM32和宿主对同一实测raw文件各运行一次，比较样本数、每次release、EOF恰一次、连续索引和预先规定的浮点容差；已有双精度sinc参考可对选定位置/片段验证，避免对26万样本使用无意义的全量O(N²)检查。M2模型目标采样率及现有模型/Fbank归属不改变，不重复执行Fbank。

### 7.1 固定重放CLI与离线验收

入口为 `ps/app/audio/mic_finite_replay.cc`，命令固定为：

```text
mic_finite_replay <input.pcm32le> <output.f32le> <short|long> <epoch>
```

恰四个参数；mode严格区分大小写，epoch只接受非零、无符号、十进制u64，拒绝负号、加号、空白、非数字和溢出。允许前导零，成功marker使用数值的规范十进制形式。short/long分别要求恰32768/1048576输入字节，所有word通过24位符号扩展检查；多一个或少一个字节均失败。这个CLI不读取board manifest，实板调用方必须先按本节归档规则核验来源和完整性；单独CLI成功不证明输入来自MIC。

先完整验证输入，之后才建立目标同目录的独占临时文件。输出逐float显式编码为IEEE binary32小端，全部值有限。完成flush/close和数量/EOF校验后，以不会替换既有目标的方式提交最终名称；若文件系统不支持当前实现的no-replace提交，明确失败，不回退为覆盖写。任何失败均非零退出、stderr说明原因、没有PASS；不得改变输入、既有输出或留下被误认为成功的部分最终文件。正常异常路径删除自己创建的临时文件；异常断电/强杀的残留不被视为有效产物。

成功只输出一次以下marker，并返回0：

```text
PASS: MIC_FINITE_REPLAY epoch=<u64> input_samples=<L> output_samples=<ceil(L/3)> releases=<N> eof=1
```

独立验证至少包含short/long、0/正负极值/交替符号/跨period边界的合法PCM24，以及长度、符号扩展、mode、epoch、缺文件、已有目标、输入输出同路径等拒绝用例。核对输入前后SHA-256、输出精确长度、有限浮点值、连续model index、每period一次release和唯一EOF；在开始、period边界、中段及尾部选点，用独立双精度sinc参考要求绝对误差不超过 `2e-6`，不从被测实现生成预期。Windows和Ubuntu宿主执行、ARM32交叉编译、QEMU Cortex-A9执行分别记录工具/目标/命令/退出码；QEMU通过是ARM用户程序仿真证据，不能替代板上真实MIC、DMA或时钟验收。板未连接期间这些实板项保持NOT_RUN。

### 7.2 PCM24 WAV与JSON导出CLI

仅用Python标准库的新入口为 `ps/app/audio/mic_finite_export.py`，命令固定为：

```text
python ps/app/audio/mic_finite_export.py <input.pcm32le> <evidence.json> <output-dir>
```

output-dir必须尚不存在；已存在的空目录、文件或链接也拒绝。首先完整读取并验证raw和evidence，然后以独占mkdir取得新目录，创建 `capture.pcm32le` 和 `capture.wav`，最后提交 `capture.json`。不得覆盖输入、evidence或已有输出，不创建隐式循环、网络上传或音频播放。提交前失败非零退出、stderr说明原因且无PASS，只清理本次调用创建的项；若I/O故障使清理不能完成，保留没有有效JSON提交标记的incomplete目录并报错。不要把这个流程描述为多文件原子事务或断电持久性保证；消费者只有在最终JSON存在且所列hash/大小全部匹配时才接受该组文件。

JSON严格解析：拒绝重复key、未知key、缺少必需key、NaN/Infinity以及以bool冒充整数。SHA-256固定64个小写十六进制字符，CRC固定8个小写十六进制字符。u64字符串只接受十进制digits且数值不超过UINT64_MAX；允许前导零，epoch还须非零并在输出中规范化。下面所有对象的key集合为精确集合，不能靠忽略多余字段兼容另一套schema。

输入顶层固定为：

| key | 类型 / 约束 |
|---|---|
| schema / profile / deployable | `mic-finite-evidence-v1` / `m1-m5-mic-finite-test-v1` / 真正bool false |
| source_kind | `synthetic`或`board_mic`，不得由数据看起来合理而推断 |
| run_id | 8..32个ASCII字母、数字或下划线 |
| mode / epoch | `short`或`long` / 非零u64十进制字符串 |
| period_samples / period_count / sample_count | 整数4096 / 2或64 / 8192或262144，与mode严格一致 |
| valid_bits / nominal_sample_rate_hz | 整数24 / 48000 |
| raw_sha256 / raw_crc32 | 对完整raw实际重新计算并匹配；CRC-32/ISO-HDLC，可用`zlib.crc32(raw)` |
| synthetic / board | 按下述discriminator恰一个为对象、另一个为null |

`source_kind=synthetic`时，synthetic恰为 `{generator_sha256,case_id}`；前者为生成器SHA-256，后者为1..64个ASCII字母、数字、下划线或短横线。board必须null，不要求伪造时钟或DMA字段。合成源的hash是可追溯身份，不是MIC真实性证明。

`source_kind=board_mic`时synthetic必须null，board必须来自既有、由板测归档流程审查的manifest。导出器验证以下内部一致性，保留这些来源断言；它不认证manifest作者，不自行读取所列bitstream/trace，也不把人工构造的schema测试对象变成真实板测证据。

| board精确key集合 | 类型 / 验收值 |
|---|---|
| archive_schema | `mic-finite-board-archive-v1` |
| transport_pass / cleanup_pass / clock_pass | 各为真正bool true |
| known_signal | `NOT_RUN`、`PASS`或`FAIL`；只保留既有声源判定，不由文件转换推导 |
| hashes | 下表规定的7个身份hash |
| source_closed / drained / source_snapshot_valid / clock_snapshot_valid | 各为真正bool true |
| error_mask | 整数0 |
| source_count / fifo_push_count / axis_count / drop_count | u64字符串；前三项数值L，drop为0 |
| axis_packets / callbacks | 整数，均为N |
| source_crc32 / axis_crc32 | 均等于raw_crc32 |
| all_dma_complete / guards_ok / safe | 各为真正bool true |
| actual_bytes / residue_bytes | u64字符串，分别4L / 0 |
| stop_proofs | 整数31，即已有period核心ALL；不是新定义另一套proof位图 |
| dma_buffers / descriptor_refs / lease_refs / context_refs / executor_refs / channel_refs | 各为整数0；CPU归档自身仍可存活 |
| clock_data | 下述严格时钟对象 |

hashes恰含 `profile,bit,bin,dt,module,provider,trace`，均为SHA-256；provider还须等于本合同固定BSP源码hash `62ee5ecbe3b0a13b23ba19e40bffe3dae3ac927c732bd0a325d01b3673ed8e0b`。本表记录归档身份，没有要求导出器从文件名或模块名猜测hash。

clock_data恰含以下字段：

| key | 类型 / 验收值 |
|---|---|
| ref_hz / window_cycles | 整数，均100000000 |
| mclk_edges / bclk_edges / lrck_edges | 正u32整数，分别M/B/R |
| first_sample_ref / last_sample_ref / ref_sample_count | u64字符串；last>first，count=L |
| first_lrck_count / last_lrck_count | u64字符串；last>=first且差为L−1 |
| mmcm_locked / clock_fault | 真正bool true / 整数0 |

还须满足 `abs(M−4B)<=5`、`abs(B−64R)<=65`。由整数差计算 `Fs=(L−1)*ref_hz/(last_sample_ref−first_sample_ref)`，由参考窗计算 `Fwin=R*ref_hz/window_cycles`；两者均须有限且位于[47760,48240] Hz。不得用manifest中预填的频率替代这些推导，不得把无clock_data当零或当通过。

raw格式按7.1完整验证，重新保存的raw必须逐字节相同。WAV采用固定44-byte RIFF/WAVE头：RIFF size=`36+3L`、fmt chunk size16、format tag1、channels1、sample_rate48000、byte_rate144000、block_align3、bits_per_sample24、data size=`3L`，所有多字节数小端。每个raw word恰取低3byte，不归一化、不重采样、不左移、不产生float WAV；本两种L使data长度为偶数，无额外pad。short/long WAV总长度分别24620/786476 bytes。独立解码这些24位样本并符号扩展回32位，必须逐样本等于raw。

输出capture.json顶层恰含 `schema,deployable,evidence,raw,wav,clock_derived,validation`：

| key / 子对象精确key集合 | 内容 |
|---|---|
| schema / deployable | `mic-finite-export-v1` / false |
| evidence | 上述已验证输入对象，仅epoch规范化为无前导零的十进制字符串 |
| raw：file,bytes,sha256,crc32 | file=`capture.pcm32le`，bytes=4L，其余为实际输出全文件校验 |
| wav：file,bytes,sha256,encoding,channels,sample_rate_hz,bits_per_sample,block_align,data_bytes | `capture.wav`、44+3L、实际SHA-256、`PCM24LE`、1、48000、24、3、3L |
| clock_derived | synthetic为null；board为下述5字段对象 |
| validation：pcm_sign_extension,wav_roundtrip,hardware_evidence | true、true、synthetic为`NOT_RUN`/board为`ARCHIVED_MANIFEST` |

board的clock_derived恰含 `sample_rate_hz=Fs, lrck_window_rate_hz=Fwin, ppm_nominal=(Fs/48000−1)*1e6, ppm_configured=(Fs/Fcfg−1)*1e6, reference_hz=100000000`，其中 `Fcfg=(50000000*61)/(3*82.75*256)`。各浮点值必须有限。WAV仍使用名义48000，不随该相对测量修改时轴。输出JSON为UTF-8，末尾LF，完成数据文件flush/close及回读校验后，经同目录临时文件提交最终JSON；JSON最后发布是这组文件的有效性边界。成功创建最终JSON即锁定提交成功，此后临时文件unlink等best-effort清理失败只能warning并允许残留scratch，不能逆转成功、返回失败或删除已提交的raw/WAV/JSON。强杀、断电或stdout管道失效不保证进程退出与文件提交原子一致，消费者仍按最终JSON及hash判定，不从缺失marker推断文件一定未提交。

成功返回0并仅输出一次：

```text
PASS: MIC_FINITE_EXPORT source=<synthetic|board_mic> epoch=<u64> input_samples=<L> raw_bytes=<4L> wav_bytes=<44+3L>
```

这个marker只证明格式、hash和归档声明的一致性，不产生新的 `MIC_FINITE_EXPERIMENT`、MIC响应或硬件时钟PASS。board_mic分支的人工构造测试必须在报告标为schema-only；它不改变实际板测状态。

### 7.3 导出独立测试矩阵

在Windows和Ubuntu对short/long合成raw运行同一CLI，用独立byte解析器检查全部44-byte header、全部24位payload、回转PCM、CRC/SHA及JSON精确key/type。合法数据覆盖−8388608、−1、0、1、8388607及跨period符号变化。不能只用Python wave能打开或仅检查首末sample来判通过。

拒绝用例包括截短/多余raw、坏符号扩展、raw hash/CRC不符、mode/P/N/L/W/Fs不符、非法epoch、重复/缺少/未知JSON key、bool代整数、非有限数字、synthetic/board错误组合、错误provider、缺停止proof或任一活引用、时钟差/比值/范围失败，以及已有输出目录/文件和输入不变性。board schema-only正例须从独立整数时钟事实推导Fs/ppm，至少对计数恰边和u64范围作负例；浮点对照依据同一公式独立计算，不能读取导出器内部函数当oracle。

还应以可控文件系统失败或独立mock验证数据写失败、JSON提交前失败和清理失败的边界：提交前失败时没有有效提交JSON，原有文件保持，未完成目录不可当录音成功；提交成功后scratch清理失败仍返回成功且正式产物保持有效，允许残留临时文件。离线程序没有DMA副作用；这些用例不构成真实provider停止、IRQ、M1 CDC或Linux adapter资源释放证明。

录音内容只用于本任务。未经本任务另行授权，不上传云端识别、文件分享服务、外部issue/PR附件或发送给他人；构建/测试报告公开时不得默认附带原始MIC录音。板到用户项目工作区的受控证据复制与hash核验单独记录，不混同外部发布。

## 8. 已知声源与必要时唯一实物步骤

先完成无人介入的short数字/时钟/停止自测。long的已知声源优先由当前电脑默认播放设备播放工作区生成的本地测试WAV，不改变系统音量、不切换默认设备、不经网络播放。固定mono48 kHz PCM16，峰值0.1 FS（约−20 dBFS），10 ms淡入淡出；每2 s循环为0.2 s静音、0.6 s的997 Hz、0.2 s静音、0.6 s的1499 Hz、0.4 s静音。保存生成器/源文件hash及实际开始/结束时间，连续播放覆盖一次long窗口后停止，不留下后台持续声音。

实际MIC接收到的相位/增益/噪声不可能逐样本等于数字播放文件。先声明实验响应条件：两个目标频率各至少有一个200 ms稳定片段，主要谱峰落在目标±1%内，目标邻域能量高于对应非tone/邻近噪声估计至少10 dB，且能找到正确的双tone先后次序；报告DC、RMS、peak和接近满量程样本比例（`abs(pcm24)>=0x7F0000`）而不把这些短测指标当正式SNR/幅频验收。若默认播放确实可达MIC而幅度不够，不自动改变Codec增益来追逐结果。

如未出现清晰的预定响应，唯一需要用户实物协助的事项是：确认实际使用板载MIC输入，并将正在播放该本地测试音的电脑扬声器/音箱靠近MIC、移除不合适的耳机输出路径。只有该物理路径不明或不可达时再请求这一步；软件开发、有限录音、文件转换和ARM重放无需先等待用户手动发声。用户若不便操作，保留数字链PASS与已知声源NOT_RUN/未通过的独立状态，不把底噪变化写成MIC响应PASS。不得要求未经授权的焊线、改电源或连接Line-in。

## 9. 验证边界、原始证据和通过条件

独立RTL验证首先用可控I²S BFM覆盖精确窗口：启动半slot、L−1/L/L+1边沿、最后sample与full/FRAME/ABORT同拍、最后AXIS beat长期stall、源已closed但FIFO未空、BCLK缺失/恢复、快照CDC/epoch、CRC末word包含性、两个模式的TLAST数量。错误路径不得发健康DRAIN完成，已有VALID保持至fire/协调reset。参考BFM的样本数与CRC独立计算，不引用DUT内部计数作Golden。

板上最少顺序为：匹配身份/独占资源→short有限捕获和真实stop/reset→long已知声源捕获→真实safe cleanup→导出raw/WAV→ARM32前处理→相同raw宿主对照→正常关闭reader及卸载。若本机扬声器不可达，可先完成long的数字/时钟/格式子项并将声源项单列，不能用一个总PASS覆盖缺项。

原始记录须包含：

- 运行profile/RTL/BD/XDC/bit/bin/DT/module/provider hash、工具版本和vermagic；实际IP四ID、GPIO旧fixture不匹配拒绝、DMA OF identity/IRQ/SGIncld/HP1来源。
- 每次Codec写序号/reg/value/ACK结果、100 ms等待完成、MMCM lock、FIFO两域ready、模式/epoch/L，以及DMA全部N个immutable cookie/BD身份、TAIL/coalesce与START前ARM原始CR/SR。
- 固定参考窗口的cycle数和MCLK/BCLK/LRCK原始整数；首末sample参考周期/LRCK累计值，ref_sample_count、source_count、push_count、drop_count、first_gap、FIFO高水位及sticky fault。
- SOURCE_CLOSED与DRAINED不同时间点、axis fire count/TLAST数、源/AXIS/CPU CRC、全部实际callback_result.residue/cookie状态；全过程无在途追加描述符的执行记录。
- 所有period的ordered acquire/release、guard校验、raw完整文件及SHA；不能仅打印首末样本就声称录音完整。
- 停止前后CR/SR、实际IRQ/tasklet/client同步、source双域reset完成、proof与refs；正常安全释放记录和CPU archive/read引用的独立账本。
- 已知音源文件hash、播放时间/默认设备和是否用户协助、频谱/响应指标；WAV往返PCM校验、ARM输入输出sample数、唯一EOF/release计数和宿主对照结果。

可分别产生 `PASS: MIC_FINITE_SHORT_TRANSPORT`、`PASS: MIC_FINITE_CLOCK_CHECK`、`PASS: MIC_FINITE_KNOWN_SIGNAL`、`PASS: MIC_FINITE_WAV_ROUNDTRIP`、`PASS: MIC_FINITE_ARM_PREPROCESSING`。汇总 `PASS: MIC_FINITE_EXPERIMENT` 只在所选long完整合同全部通过时生成，仍保留 `deployable=false`、模式和时长。P2-004整体及生产音频Gate仍按TEST_PLAN逐项关闭，不能由实验marker推导。

## 10. 后续连续录音的门槛

有限录音验证了从真实源到有界文件的完整链，避免在本片同时引入持续补链竞态。后续连续ring必须独立解决固定provider在完成IRQ中自动启动pending batch的行为、cookie绑定/DEVICE发布先于可能执行、CPU lease与descriptor ref、可靠无缝预挂策略和FIFO容量/调度期限。不能直接把本片N=64减到小环，再在callback中盲目submit。

若继续采用批间完整屏障，应先测最坏gap并据此配置足够真实sample reservoir及水位监督；真实ADC不能停在TREADY上等待软件，容量不足必须显式overflow/new epoch。另一方案是审查并实现有明确锁/提交协议的provider适配或可证明的持续队列，均需要新规格与实板压力证据。两条方向都保留加速器复位/IRQ独立性，不以当前有限录音参数冻结生产架构。
