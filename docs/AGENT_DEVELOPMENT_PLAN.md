# ASR Accelerator — Agent Development Plan

**Version:** 1.23  
**Date:** 2026-12-02  
**Status:** M1 ES8388 到 PL 短样本板测通过，M2 本机验证，M3 双投影 PC CPU Reference 通过，M4 最小 Custom Op 与 ARM32 CPU_ONLY 探索性基线完成，M8 4×4 合成原型板测通过  
**Target:** 领航者 XC7Z020 / 1 GB DDR3 / ES8388 / Zipformer Small CTC INT8 / ARM32 Linux  
**Project Root:** `D:\Github_Project\ASR_Accelerator`  
**修订来源：** 用户提供的 v0.1 开发计划，结合现有九份公共接口/模块规格、验证计划、性能基准及 ADR 完善。

导航：[总体设计](OVERALL_DESIGN.md) · [公共接口](spec/00_INTERFACE_CONTRACT.md) · [测试计划](verification/TEST_PLAN.md) · [性能基准](verification/PERFORMANCE_BENCHMARK.md) · [架构决策与 TBD](decisions/ARCHITECTURE_DECISIONS.md)

2026-11-27 增量：[中文 TTS 开发计划](TTS_DEVELOPMENT_PLAN.md) 为 P9 的任务权威入口；M9 模式扩展、M10 合成和 M11 播放按固定 ASR、互斥推理、有限窗口和 M5 DMA 所有权实施。P9 任务状态按 §25 与对应实测证据核对。

2026-12-02 当前增量：[v0.6 PL 自主访存、硬件矩阵重排与宽数据通路](DEVELOPMENT_PLAN_V0.6.md) 为当前 P4/P7 唯一任务领取入口，基线 develop `23ec9b8`，继承 [v0.5](DEVELOPMENT_PLAN_V0.5.md) 的离线成果与 FAST_DEV；不重复领取旧排程。新 matrix profile 先冻结控制权、DDR 描述符与布局，再实施；见 §29。

## 1. 当前基线与计划范围

本计划将既有规格转为可分派、可验证的开发任务，保留 P0–P7 阶段组织。**P 表示工作包，M 表示功能模块，G 表示验收门槛**；P 的数字不表示必须整阶段串行完成。总体设计中的旧 M0–M6 里程碑只通过 TEST_PLAN 的 G0–G5 对照，不与功能模块 M1–M8 混用。

v0.6 建立工程目录、文件归属、入口和忽略规则。v0.7 完成了 M1/M2 的 RTL、C++ 和合成输入本机整链。v0.8 归档了 [P0-001 环境与资料审计](../reports/P0-001/20261118-p1-host-audit/baseline.md)、[P0-003 主机执行入口](../reports/P0-003/20261118-p1-host-entrypoints/summary.md)、[P1-001 固定来源](../reports/P1-001/20261118-model-source/summary.md)和 [P1-002 PC 原模型与 M2 桥接](../reports/P1-002/20261118-pc-asr-baseline/summary.md)。

v0.9 补齐 PC 原图与 ORT 优化图对应、首中尾状态跟踪、静音/短输入/中断后新流和代表量化节点采样。P1-001 来源验收及 P1-002 的 PC 执行范围已复跑。ARM32 性能基线、部署所需全量数值合同和首个 PL 子图由 P1-003/004/005 继续推进。[裁判验收](../reports/P1-002/20261120-m3-referee/summary.md) · [PC 基线复核](../reports/P1-002/20261120-pc-baseline/summary.md)

v1.0 记录 P1-003 的 Windows sherpa 实际会话正负例与 ARM32 跨编译结果。该 Cortex-A9 构建要求 `GLIBC_2.38`、`GLIBCXX_3.4.32` 与 ARM hard-float 加载器。该版计划记录的板上运行状态为 `BLOCKED`。[结果与复跑](verification/P1_003_RUNTIME_SMOKE.md)

v1.1 增补 M8 输出驻留脉动阵列的 `deployable=false` 原型和独立验证，并记录 JTAG 枚举 XC7Z020。[M8 原型规格](spec/implementation/M8_SYSTOLIC_PROTOTYPE.md) · [板卡连接记录](../reports/P1-003/20261121-board-link/summary.md)

v1.2 记录 P1-003 原图和最小 Custom Op 探针在领航者 ARM32 Linux 上实际执行通过。两图均与 PC 基线逐字节一致且解码 9 次，探针调用序列为 1 至 9。P1-004 可开展 CPU_ONLY 基线测量。[ARM32 板上烟测](../reports/P1-003/20261122-arm32-board-smoke/summary.md)

v1.3 记录 P1-004 的 ARM32 CPU_ONLY FLEURS 对照和逐节点 profile。单线程和双线程 RTF 分别为 2.0455 和 1.4101，两档文本与 PC 一致。P1-005 以候选节点的名称、shape、真实调用及搬运开销为输入，推进首个 PL 子图选择。[ARM32 CPU_ONLY 板测](../reports/P1-004/20261122-navigator-b1/summary.md)

v1.4 记录 P1-005 的候选筛选、`/out/MatMul_quant` 数值合同，以及改图在 PC 上的原图/Custom Op/独立整数参考对照。该证据完成 P1-005 CPU Reference 范围。P1-006 的固定 pack/work 工作表、工作集容量和部署验收仍待执行，直接依赖 P3-001 的 DMA/IP 能力与配置边界。[P1-005 验收](../reports/P1-005/20261123-out-projection/summary.md)

v1.5 扩展 P1-005 到 `/feed_forward3/out_proj/MatMul_quant`，用同一 CPU 参考和同一 M8 原型回放两种 K 长度。逻辑 work 表支持直接驱动 M8 仿真。P1-006 将在容量约束下建立真实 pack/work/Golden，后续替换更多 INT8 投影时继续复用该路径。[双投影验收与复跑](../reports/P1-005/20261123-dual-projection/summary.md)

v1.6 完成 P3-001 的 64-bit Simple DMA 候选离线核对及回环 bitstream。P1-006 的 8×8 参考包覆盖两节点共 192 个 work、4 MiB 单 job 数据分区和真实整数校验，状态为 `REFERENCE_READY`。P3-004 需在板上证明 RX armed、长度和停止条件。P4-003 需验证每拍提供一组 16 B 的 M7 并行读口及其背压、取消行为。[P3-001 离线证据](../reports/P3-001/20261123-navigator-8x8-dma/summary.md) · [P1-006 参考包](../reports/P1-006/20261123-navigator-8x8-reference/summary.md)

v1.7 交付 P4-003 的 M7.S02–S04 8×8 输入子路径。两种投影的真实代表 work 已接入 M8 仿真，核对了包字节、分片、向量与 INT32 结果。M7.S05/S06 的结果写提交和 AXIS 输出是下一项离线交付。[8×8 供数合同](spec/implementation/M7_8X8_PROJECTION_FEED.md) · [P4-003 输入子项证据](../reports/P4-003/20261123-m7-feed-8x8/summary.md)

v1.8 交付 P3-002 的主机参考子项，覆盖固定表预检、Buffer 角色和引用、提交快照、等待、取消及不可复用隔离。正式 Linux coherent pool、UAPI 和 HAL 仍属于 P3-002。 [PS 端证据](../reports/P3-002/20261124-submit-registry/summary.md)

v1.9 交付 P3-002 的 Linux coherent staging 草案。QUERY、ALLOC、RELEASE 和 TX mmap 已通过目标内核构建及定宽 ABI 检查。板上 VMA/分配和固定 job 接入尚待验证。[Linux staging 验收](../reports/P3-002/20261124-linux-staging/summary.md)

v1.10 交付 P3-002 的 M5.S04 固定投影准备和 Linux staging 客户端。双投影输入包与行拷贝计划通过验收，ARM32 用户态可构建。板上 staging、内核 submit 与 Custom Op 路径仍待验。[HAL 验收](../reports/P3-002/20261124-hal-staging/summary.md)

v1.11 交付 P3-002 的内核固定提交与私有 TX 快照。目标内核和 ARM32 HAL 通过构建，核心替身验证覆盖发布、回滚和引用。真实设备提交、DMA 执行和输出发布待验。[固定提交证据](../reports/P3-002/20261124-fixed-submit/summary.md)

v1.13 交付 P4-003 的 INT32 结果写入和 64 位 AXIS 输出，完成 P4-004 双投影代表性联合仿真。验收覆盖完成、错误、中止、复位及停机后的 START 拒绝。P4-005 的 8×8 DSP 联合核心完成 OOC 布线，10 ns 内部约束的 WNS 为 +0.146 ns。[结果验收](../reports/P4-003/20261125-m7-result-tx/summary.md) · [联合仿真](../reports/P4-004/20261125-navigator-projection-core/summary.md) · [离线实现](../reports/P4-005/20261125-projection-core-ooc/summary.md)

v1.14 完成 P4-005 的 Navigator 整机离线实现。真实投影核心通过 GP0 和 HP0 接入 PS 与 AXI DMA，100 MHz 布线时序通过。系统固件和 ARM32 双投影回放随测试配置绑定，实板回放及 G3 待验。[系统实现](../reports/P4-005/20261125-navigator-projection-system/summary.md)

M1 的合成 I²S 与实板 ES8388 输入都已通过接收、XPM FIFO、PCM/AXIS 分包和零掉样快照自检。ES8388 复测三轮，每轮 256 样本。P2-004 的已知声源、长录音、DMA→DDR→WAV 和 ARM 前处理仍待验。[数字链路](../reports/P2-002/20261121-audio-board/summary.md) · [实板 ADC](../reports/P2-001/20261121-es8388-adc-diagnostics/summary.md) · [复跑入口](verification/PL_BOARD_SMOKE.md)

### 1.1 系统目标

在固定 Zipformer Small CTC INT8 模型上，使用 sherpa-onnx / ONNX Runtime CPU EP 执行流式 ASR，通过离线改图和固定 Custom Op 将至少一个真实子图交给 PL。共享 DDR 由 Linux DMA API 管理，GP 用于控制、HP 用于 DMA 数据通路。完整系统由 MIC 采集、前处理、推理、CTC 输出构成。

实时识别、加速倍数、内存余量和资源预算必须用实测验证。RTF≤1 保留为目标。原模型的 PC 图与量化证据供分析使用；部署精度门槛、首个 PL 子图、时钟/阵列及 DMA pool 按 ADR 的 TBD 分别收敛。

### 1.2 开发原则

1. 复用已固定版本的开源实现和厂商例程，记录来源、许可证、补丁及构建配置。
2. 固定模型、固定子图、固定工作表；不增加通用 NPU 指令集、在线图分区或 Custom EP。
3. 原模型、CPU Reference 和 PL 实现分层比较；量化/图变换误差与硬件误差分别定位。
4. 接口合同先于跨模块实现；草案可用于原型，生产部署必须具有匹配的冻结版本及证据。
5. 优先把正确性链跑通，再根据完整调用开销优化。综合成功、单矩阵速度或单句识别成功都不能代替相应系统验收。
6. 只阻塞受缺失证据影响的任务；其他已满足依赖的资料分析、PC 参考或模块仿真可以继续。

## 2. 规格分工与不可跨越的边界

### 2.1 模块与工作包映射

| 功能模块 | 权威规格 | 主工作包 / 协作方 | 核心交付边界 |
|---|---|---|---|
| 公共接口 | [00_INTERFACE_CONTRACT](spec/00_INTERFACE_CONTRACT.md) | P1/P3 联合维护，集成负责人统筹 | 音频/Tensor/Buffer/job/work、版本、完成和错误语义 |
| M1 Audio Capture | [01_AUDIO_CAPTURE](spec/01_AUDIO_CAPTURE.md) | P2；P3 提供 Audio DMA | MIC/Codec/I²S → 32-bit PCM 容器/AXIS；有效位宽待核对 |
| M2 Audio Preprocessing | [02_AUDIO_PREPROCESSING](spec/02_AUDIO_PREPROCESSING.md) | P2；P1/P6 提供运行对象 | PCM 归一化、连续重采样、WaveBlock、特征参数及参考验证 |
| M3 Model Preparation | [03_MODEL_PREPARATION](spec/03_MODEL_PREPARATION.md) | P1；P4/P5 消费产物 | 原图/改图、量化合同、pack、静态工作表、manifest、Golden |
| M4 ASR Runtime | [04_ASR_RUNTIME](spec/04_ASR_RUNTIME.md) | P1/P5/P6 | 三模式、Custom Op、状态、CTC、线程与资源生命周期 |
| M5 Shared Memory & DMA | [05_SHARED_MEMORY_DMA](spec/05_SHARED_MEMORY_DMA.md) | P3；P2/P5/P6 调用 | 内存/handle、DMA 编程、联合完成、回收和恢复 |
| M6 Accelerator Control | [06_ACCELERATOR_CONTROL](spec/06_ACCELERATOR_CONTROL.md) | P3 建控制骨架，P4 集成真实工作流 | AXI-Lite、本地控制、tag/计数、IRQ/abort；无 DDR 地址管理 |
| M7 Dataflow & Buffer | [07_DATAFLOW_BUFFER](spec/07_DATAFLOW_BUFFER.md) | P4；M3 提供布局，M5 提供 stream | packet/BRAM/K 分片/尾部 mask/数据重组 |
| M8 Compute Engine | [08_COMPUTE_ENGINE](spec/08_COMPUTE_ENGINE.md) | P4；M3 提供数学 Reference | 已确认的乘加、累加及可选后处理语义 |

### 2.2 必须贯穿计划的接口约束

- **DMA 控制权：** 旧 Simple/BTT19/音频 profile 仍由 M5 独占 DMA 编程、M6 控制本地计算；v0.6 新独立 matrix profile 在 V06-01 版本化冻结后由 M5 独占内存授权/job、M6 独占其专属 DataMover CMD/STS。禁止双重控制同一实例，未冻结不得改变旧路径。
- **V1 任务：** 一个设备一个在途逻辑 job；job 顺序执行静态 work 表。每个 work 产生一个输出 Tile，完整完成 K 维归约，一次 MM2S packet、一次 S2MM packet。
- **完成与内存：** MM2S、S2MM 和本地 M6 完成且长度/epoch 正确后才发布成功；timeout 不授予 Buffer 复用权，必须停止 DMA、同步回调并清理本地状态。
- **音频内存：** Audio DMA 独立于加速 DMA。按现规格评估 SG period 归还/重挂，不将纯 cyclic ring 的自动覆盖当作安全的 CPU 所有权。
- **线程：** Audio Worker 消费 PCM、重采样并入队；Inference Worker 独占同一 sherpa stream 的 waveform 输入、内部 Fbank、状态/推理/CTC。不得两次计算 Fbank。
- **数值：** INT8 模型名不能证明 signed INT8×INT8、INT32 永不溢出或每个 block 都需要 requant。以 M3 的实际图/量化推导定义 M8。
- **身份：** 模型、tokens、布局、工作表、Custom Op、UAPI 和 bitstream 身份必须匹配；不支持 shape/版本在 DMA 前拒绝。

以上是现有规格的摘要。本文不重新定义寄存器偏移、packet 布局、量化容差或芯片参数；如与规格出现差异，先修订关联规格/ADR，再发布依赖任务。

## 3. 任务执行、接口冻结与证据

### 3.1 单任务标准流程

1. 从第 15.1 节任务包进入，阅读适用的规格章节、测试和 ADR，按依赖补读并记录所用版本或 hash。首次划定任务边界时，主 Agent 核对总体设计与公共接口。
2. 检查项目文件、Git 根目录/工作区和已有实现，明确用户改动及本任务可写范围。
3. 核对直接依赖及证据；只写出“依赖已存在”而没有产物版本和测试结果不算满足。
4. 明确本次 requirement ID、test ID、交付路径、成功条件及仍需保留的 TBD；不把所有后续 TBD 都作为当前任务的阻塞。
5. 实现并运行与改动相关的检查；缺工具/缺板的部分记录 NOT_RUN 或 BLOCKED 及原因。
6. 以原始日志、命令、退出码、配置和 hash 支撑结果；更新任务报告、影响规格和 TBD 子项。
7. 交接可复现产物及下一任务的已满足/未满足依赖。任务完成不自动使所属 Gate 通过。

任务状态使用 `NOT_STARTED / IN_PROGRESS / BLOCKED / DONE`；测试结果使用 `NOT_RUN / BLOCKED / PASS / FAIL`。初始任务状态均为 NOT_STARTED。仿真通过但板测未完成的任务可以交付仿真子项，不能将包含板测要求的整项标 DONE。

### 3.2 按证据分层冻结

| 冻结对象 | 首次产出任务 | 必须有的证据 | 冻结后可开展 |
|---|---|---|---|
| 模型边界/数值合同 | P1-002、P1-005 | 原图 trace、dtype/量化推导、原图与 CPU Custom Ref 比较 | 真实算子数学设计和 Golden；尚不代表 DMA/RTL 可部署 |
| 音频逻辑格式与板级配置 | P2-001、P2-002 | MIC/时钟/slot/W 资料核对和协议验证；实测项单独保留 | Audio RTL、PCM 规范化、SG period 接口 |
| DMA/UAPI/控制合同 | P3-001～P3-004 | IP/provider 能力、版本化草案、生成常量、loopback/恢复结果 | 正式驱动/HAL 与本地控制集成 |
| 首版 pack/work/计算接口 | P1-006、P4-001 | 有限 shape、容量约束、pack round-trip、位宽证明、同一表身份 | 真实 M7/M8 RTL；更改参数须生成新表并复测 |
| 生产部署包 | P4-005、P5-001～P5-003 | 匹配模型/库/驱动/bitstream、板上算子与完整模型结果 | MIC 混合系统验收与正式 Benchmark |

冻结的是某一版本的合同和适用范围，不是永久禁止优化。M3 的初始工作表可以按已声明的设计容量做 Reference 验证；实际 IP/内存/实现容量未验证前不得标为硬件可部署。配置变化需要重跑受影响的 T-MODEL-02/数据流/计算用例，旧 Gate 证据不能冒用到新版本。

对于修改既有架构、模型或数值语义的提议，先在 ADR 中给出变更原因、受影响字段与回归范围，由当前任务的授权范围和集成流程决定是否实施。普通模块内部实现和已授权范围内的修复不需要反复申请同一项许可。

### 3.3 证据与目录约定

沿用总体设计中的 `ps/`、`pl/`、`model/`、`scripts/`。以下目录骨架已经创建，完整层次、53 个 S 单元逐文件归属及共享维护规则以[PROJECT_STRUCTURE](PROJECT_STRUCTURE.md)为目录权威。它不代替模块行为规格；P0 若发现外部已有工程，先登记映射，不自动迁移。

```text
ASR_Accelerator/
├── README.md / AGENTS.md / .gitignore
├── docs/{spec/implementation,verification,decisions}/
├── model/{original,prepared,metadata/schemas,golden}/
├── ps/{include,app/audio,app/runtime,ort_custom_op,pl_hal,driver/dts}/
├── pl/{rtl,bd,ip,constraints,tb}/
├── scripts/{model_preparation,build,verification,benchmark}/
├── tests/{common,golden,ps_only,audio,dma,end_to_end}/
├── configs/{board,runtime,toolchains,verification}/
├── third_party/{src,licenses,patches}/
├── reports/                          后续按 <task_id>/<run_id> 留证据
├── build/{host,arm,pl,tests}/
├── artifacts/{bitstreams,deploy}/
└── work/                             保留已有临时编辑记录
```

源码、真实配置和构建入口仍由各任务交付，不创建空实现。新增 `configs/` 保存人工评审输入，最终联合 profile 仍归 `model/metadata/`；`build/` 与 `artifacts/` 分别保存中间文件和核验后交付包。任务证据不能只保存在可再生成工作区。

模型大文件、完整语料、Vivado 缓存及生成目录按 P0-002 的规则排除版本控制；下载入口、固定 revision、校验值、转换脚本、小型复现输入和报告 manifest 应可追溯。报告不使用不断覆盖的单一 `cpu_baseline.md` 作为唯一证据。

Windows 主机负责资料/工程和可用本地工具；ARM32 交叉编译、内核构建及板上执行分别记录实际宿主、sysroot 与目标机。不能把 Windows 上库可加载或 PC 测试通过记为 ARM32 PASS。工具版本、仿真器、运行环境和工期估算均在审计后确定，不在本计划中猜定。

## 4. 阶段与依赖总览

| 工作包 | 重点 | 主模块 | 主要出口 |
|---|---|---|---|
| P0 | 工程审计、版本与复现入口 | 全部 | 可分派的环境/路径/依赖清单 |
| P1 | 真实模型、PC/ARM32 基线、早期 Custom Ref、工作表 | M3/M4，M7/M8 协作 | G0 证据；真实数值与布局交接包 |
| P2 | MIC/I²S、PCM、重采样/队列、音频验证 | M1/M2 | 联合 P3 的 Audio DMA 形成 G1 |
| P3 | DMA、共享内存、UAPI、M6 控制骨架、异常恢复 | M5/M6 | G2；音频和加速器的传输服务 |
| P4 | M6/M7/M8 真实算子及板级集成 | M6/M7/M8 | G3；真实算子 Golden 与实现报告 |
| P5 | 已有 Custom Op 接通真实 PL、完整模型回归 | M3/M4/M5 | 文件输入的 HYBRID 验证 |
| P6 | MIC 到文本、双 Worker、长期/故障测试 | M1/M2/M4/M5 | G4；首版功能系统 |
| P7 | 先测量、后优化、再复测与交付 | 全部 | G5；可复现的收益/局限结论 |

```mermaid
flowchart TD
    P0["P0 审计与环境"] --> MODEL["P1 模型 / PC / ARM32 / CPU Custom Ref"]
    P0 --> AUDIO["P2 资料 / I²S / 前处理"]
    P0 --> DMA["P3 DMA / M6 骨架 / Loopback"]
    MODEL --> PACK["P1-006 固定 pack / work 交接"]
    DMA -->|"能力与容量合同"| PACK
    PACK --> RTL["P4 真实 M6 / M7 / M8"]
    DMA -->|"基础传输验证"| RTL
    AUDIO --> RECORD["P2-004 录音与音频验收"]
    DMA -->|"P3-005 Audio SG"| RECORD
    MODEL --> PS["P6-001 MIC CPU_ONLY 闭环"]
    RECORD --> PS
    PS --> FREEZE["P3-006 联合压力 / 初始合同冻结"]
    DMA --> FREEZE
    PACK --> FREEZE
    RTL --> BOARD["P4-005 真实算子板测"]
    FREEZE --> BOARD
    MODEL --> HYBRID["P5 文件输入 HYBRID"]
    BOARD --> HYBRID
    HYBRID --> LIVE["P6-002/003 MIC HYBRID / 长稳"]
    PS --> LIVE
    LIVE --> PERF["P7 正式测量 / 优化 / 回归"]
```

图中的能力输入不要求 P3 整包完成；准确前置以各任务表为准。P2 的 RTL/前处理可先用仿真或 WAV 验证，板级录音才依赖 P3-005。最小 ARM32 Custom Op 与图替换 Reference 放在 P1，避免到 P5 才发现运行时不可用。P6-001 的 CPU_ONLY MIC 闭环可在 PL 完成前验证。

## 5. P0 — Engineering Baseline

**进入条件：** 可读取项目与现有文档。**目标：** 清楚知道已有内容、可用环境和缺口，不以空目录/空脚本宣告工程可构建。

| Task ID | 内容 / 责任 | 直接前置 | 交付物 | 完成判据 |
|---|---|---|---|---|
| P0-001 | 项目、资料、工具链、目标机审计 / 集成负责人 | 无 | `reports/P0-001/<run_id>/baseline.md`、文件/工具/访问能力清单 | 现有文件与来源、Git 状态、可运行/未验证环境、缺失依赖及受影响任务明确；只做检查，不将安装/烧写作为审计动作 |
| P0-002 | 工程组织、版本/许可和协作规则 / 集成负责人 | P0-001 | README、项目约定、忽略规则、路径映射和依赖清单 | 与现有 ps/pl 建议一致；明确主文档、共享文件所有者和报告位置；不覆盖原文或用户改动 |
| P0-003 | 最小复现入口与验证配置 / 验证负责人 | P0-002 | 实际可执行的 host/RTL/target 入口清单、run manifest 模板、验证配置 | 入口注明环境/工作目录/参数/退出码；未具备的入口有具体缺口，不能生成总是成功的占位测试；按 TBD-08/09 登记首批用例阈值 |

P0-001 已列出用户提供的只读资料盘内的文档教程、原理图、出厂测试和源码索引。P2-001 将核对原理图、手册、XDC、例程与 BSP 文件正文、离线可用性及实板 revision。主机工具、Git 和目标机缺口见 [P0-001](../reports/P0-001/20261118-p1-host-audit/baseline.md)。

**阶段出口：** P0-001～003 的范围内证据齐全。缺少硬件可以形成有缺口的审计报告，但不代表后续板测任务已满足条件。各开发任务仍按自己的环境需求判断能否开始。

## 6. P1 — Model Analysis & CPU Baseline

**规格：** M3/M4；涉及 M00-IF-005、M00-IF-006、M00-NUM-001、M00-IF-007、M00-IF-008、M00-FR-004、M00-IF-009、M00-FR-005。**目标：** 先证明模型/软件可运行及替换边界正确，再交付真实硬件输入。模型首选保持 `sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01`。

| Task ID | 内容 / 责任 | 直接前置 | 交付物 | 验收证据 |
|---|---|---|---|---|
| P1-001 | 固定模型与测试输入 / M3 | P0-002 | 下载/校验脚本、原文件清单、revision/hash/许可、tokens/配置 | 固定来源可复现，原文件只读保留；T-MODEL-01 的来源子项 |
| P1-002 | 真实图、状态/量化、PC Golden / M3 | P1-001、P0-003 | operator inventory、tensor contracts、状态 trace、原图输出/逐节点样本、PC CER/耗时 | T-MODEL-01；首/中/尾 chunk、动态 shape 和量化来源完整；每个模型结论有真实文件或运行证据 |
| P1-003 | ARM32 原模型与最小 Custom Op 可行性 / M4 | P1-001、P0-003 | toolchain/ORT/sherpa 构建矩阵、最小 Custom Op、实际注册点及补丁、板上 smoke 日志 | T-RUNTIME-01 的构建/注册/原图子项；最小节点实际执行成功，非仅加载 `.so` |
| P1-004 | ARM32 CPU_ONLY 基线与 profiling / M4、验证 | P1-002、P1-003 | 同一语料 intra-op 1/2、RSS/状态/线程、节点耗时/调用数、初步 RTF | T-RUNTIME-02 的 CPU 子项及 T-PERF-01 探索性数据；PC 和 ARM 比较按已登记阈值 |
| P1-005 | 首个 PL 子图选择、改图与 CPU Custom Ref / M3/M4 | P1-004 | 原节点/边界清单、数值推导、CPU Reference Custom Op、改图模型、跨 chunk 比较 | T-MODEL-02 的改图/状态部分；至少一个真实子图可解释且改图等价，成本估计区分测量和推算 |
| P1-006 | pack/work/Golden 与初始交接包 / M3，M5/M7/M8 协作 | P1-005、P3-001 | block/weight/work metadata、pack/unpack 参考、量化与位宽约束、有限 shape、初始 manifest | T-MODEL-02 的布局/完整 Reference；检查声明的传输/内存容量；无未定义段/尾部规则；明确“Reference 可用”与“板上可部署”状态 |

ONNX 图的 shape/dtype/算子属性与运行时存储布局分别记录。逻辑张量不自动携带某个 CPU allocator 的物理 stride；CPU 连续性/stride、DMA pack 和硬件布局分别依据实际运行与明确转换规则确定。

M3 必须解析实际 signedness、zero-point/scale 的轴和动态来源、bias/输出类型、舍入/饱和/溢出；不强制加入原图不需要的 requant。PC profiling 用来初筛，PL 目标排序依赖板上基线；若没有兼容节点，输出可行性问题和候选修正，不伪造“已选定硬件算子”。

**阶段出口：** T-MODEL-01/02 的全部适用子项、ARM32 最小 Custom Op 和原图基线有证据，构成 G0 评审输入。只有 PC 推理成功不能宣告 G0。P1-006 可以在冻结的候选硬件容量下完成 Reference，但生产包必须经 P4/P5 的实际容量/板测确认；任何改表须重做受影响比较。

## 7. P2 — Audio Capture & Preprocessing

**规格：** M1/M2，M5 提供 DMA。**目标：** 独立建立可验证的采样与前处理链，不等待 PL 算子才发现音频问题。

| Task ID | 内容 / 责任 | 直接前置 | 交付物 | 验收证据 |
|---|---|---|---|---|
| P2-001 | 板卡/Codec/时钟/引脚核对 / M1 | P0-001 | 板卡版本、MIC 路由、I²C、MCLK/BCLK/LRCK、slot/W、XDC 来源表 | T-ARCH-01、T-AUDIO-02 的资料子项；未实测项留 TBD-03，不能只用 Line-in 例程推定 MIC |
| P2-002 | I²S RX、FIFO、PCM packetizer / M1 | P2-001、P0-003 | 复用/修改 RTL、约束、I²S BFM、AXIS/CDC/overflow 计数 | T-AUDIO-01、T-AUDIO-03 的 RTL 子项；正确采样/符号/声道，P 个握手一个 TLAST，stall 稳定 |
| P2-003 | 规范化、连续重采样、有界 WaveBlock 队列 / M2/M4 | P1-002、P0-003 | WAV/合成 PCM 入口、重采样配置、队列与 epoch/EOF 处理、Fbank 对比入口 | T-PRE-01/02 的 host 子项；分块方式不破坏连续滤波，W 位归一化正确，不重复 Fbank |
| P2-004 | MIC→DDR→WAV 与 ARM 前处理 / M1/M2 | P2-002、P2-003、P3-005、P1-003 | 录音应用、实际 WAV、样本/时间/丢样日志、PC/ARM 前处理比较 | T-AUDIO-02/03 的板测子项、T-PRE-01/02 的 ARM 子项；规定时长/负载内无丢样，故障可观测 |

音频 period、WaveBlock、Fbank frame 和模型 chunk 分开处理。正常 EOF、endpoint、采样缺口和用户停止采用不同语义；discontinuity 清重采样/队列并让 M4 新建流，不能静默拼接有缺口的数据。

**阶段出口：** P2-004 加 P1 CPU 基线形成 G1 输入。压力超过支持范围时可以显式报告 overflow，但正常验收负载内不能以“丢样能检测”代替“连续采集不丢样”。负载、时长和容差先登记 TBD-08/09。

## 8. P3 — Shared Memory, DMA & Control Foundation

**规格：** M5/M6，IF-M/IF-C/IF-P。**目标：** 在接入真实计算前验证内存、控制和恢复。P3-001 可与 P1/P2 早期工作并行，避免“等计算完成才验证 DMA，计算又等 DMA 合同”的循环。

| Task ID | 内容 / 责任 | 直接前置 | 交付物 | 验收证据 |
|---|---|---|---|---|
| P3-001 | BSP/IP/provider 能力与传输配置 / M5、PL 集成 | P0-003 | 固定版本矩阵、GP/HP/IRQ/reset 图、Simple/SG 支持说明、stream width/对齐/DMA mask/长度能力及草案 | T-ARCH-01 的配置子项；每个能力值注明资料/配置/实测来源；给 P1-006 明确设计容量，尚未验证能力不标实测 |
| P3-002 | coherent pool、UAPI/HAL 与生命周期 / M5 | P3-001 | allocate/map/submit/wait/cancel/release、handle/generation、ARM32 定宽结构、单在途 job、内存账本 | T-DMA-01/02 的驱动/mock 子项；非法句柄/长度/重叠拒绝；映射/异步引用不会提前释放 |
| P3-003 | M6 AXI-Lite 控制骨架及测试流 / M6 | P3-001 | 寄存器常量单一来源、RTL/软件生成产物、AXI-Lite BFM、M7/M8 stub、IRQ/tag/计数 | T-CTRL-01/02；用独立测试配置验证 START/ABORT/W1C/复位，不把 loopback 测试 ID 当生产 block |
| P3-004 | 加速 DMA loopback、联合完成与恢复 / M5/M6 | P3-002、P3-003 | 可复现 BD/DT/测试 bitstream、板上 loopback、超时/取消/晚到 IRQ/close 测试 | T-DMA-01/02、T-INTEG-01 的传输/stub 子项；逐字节相同、三方完成、停机后才回收，失败可 OFFLINE |
| P3-005 | 独立 Audio SG period 服务 / M5，M1 协作 | P3-002、P2-001 | 描述符队列、period handle/sequence/epoch、完成回调与归还接口、合成 PCM 测试源 | T-DMA-03 的 SG/所有权子项；未归还 period 不重挂、不覆盖 CPU_OWNED；耗尽可背压并上报 |
| P3-006 | 正式接口/内存配置初始冻结 / M5/M6、集成 | P3-004、P3-005、P1-006、P6-001 | UAPI/寄存器/错误码版本、DMA/capacity 配置、build/config ID 记录、初始池/ring/staging 预算 | T-DMA-01/02/03、T-ARCH-01；实际 MIC/CPU 推理叠加加速 DMA loopback 压力，TBD-04/05/07 相关子项有冻结证据 |

音频 SG 测试可先用合成源完成 P3-005，P2-004 再接实际 I²S，P6-001 建立 MIC CPU_ONLY；P3-006 在此基础上同时施加加速 DMA loopback 压力，完成初始 T-DMA-03。P6-003 再在真实 HYBRID 下回归同一用例。不能在合成源测试后将整项板级联合覆盖标 PASS。

P3-006 是经过基础板测和并发压力验证的初始合同冻结；G2 的全部用例以 [TEST_PLAN](verification/TEST_PLAN.md) 为准。P6-001 不依赖真实 PL，因此上述顺序没有循环依赖。Gate 记录应列已通过子项和仍缺子项，不能用“P3 代码已写完”替代 Gate 通过。

**必须证明：** S2MM 先 arm，M6 START 后启动 MM2S；本地末 beat 握手与 DDR 写回完成分开；进程退出/mmap 保留/取消竞争没有 DMA use-after-free；DMA 复位影响双通道时一起恢复。具体字节数、超时、pool 和 reset 范围必须来自冻结配置。

## 9. P4 — Accelerator Control, Dataflow & Compute

**规格：** M6/M7/M8。**进入真实 RTL 的条件：** G0 的当前版本模型/Reference 证据齐全，P3 能提供明确传输能力及基础 loopback。早期合成 PE/协议原型必须标注 synthetic，不能用于宣告真实 Zipformer 支持。

| Task ID | 内容 / 责任 | 直接前置 | 交付物 | 验收证据 |
|---|---|---|---|---|
| P4-001 | 真实算子微架构与接口核对 / M7/M8，M3/M5/M6 协作 | P1-006、P3-004 | 支持矩阵、位宽证明、Tile/BRAM 端口/容量预算、stall 协议、首版参数集和全系统资源分配 | 对照 IF-J/M7/M8；真实包不超 DMA/staging，K 归约完整；不符则回修 P1-006 并重跑 Reference |
| P4-002 | M8 数学引擎 / M8 | P4-001 | PE/阵列/累加和确有需要的后处理、独立数学 TB | T-COMPUTE-01、T-COMPUTE-02 的 stall/reset 子项；真实 signedness/zero-point、tail/bias/round/overflow 与 Golden 一致 |
| P4-003 | M7 packet、scratchpad 与固定数据流 / M7 | P4-001 | 段解析、K 分片/first_k/last_k、mask、输出重组、M8 验证 | T-DATA-01/02/03 的双投影代表性输入、结果提交、背压和取消通过。全部 192 条真实工作已有主机参考证据，RTL 回放覆盖其中 2 条。[输入验收](../reports/P4-003/20261123-m7-feed-8x8/summary.md) · [输出验收](../reports/P4-003/20261125-m7-result-tx/summary.md) |
| P4-004 | M6/M7/M8 顶层及仿真 / PL 集成 | P4-002、P4-003、P3-003 | 顶层/filelist、约束/复位、真实 work 控制、端到端 RTL TB | 真实控制与数据通路的定向 RTL 验收通过，覆盖连续 work、错包、中止排空及复位后首任务。保留计划内 T-CTRL-01/02、T-DATA-01/02、T-COMPUTE-01/02、T-INTEG-01 及追踪表的剩余组合验证和系统顶层约束。[联合验收](../reports/P4-004/20261125-navigator-projection-core/summary.md) |
| P4-005 | 综合、实现与真实算子板测 / PL 集成、M5 | P4-004、P3-006 | 固定工具/part/约束的资源与时序报告、bitstream 身份、真实向量板测和全路径耗时 | Navigator 系统 BD、100 MHz 布线时序、bitstream 和 XSA 已完成离线核对。T-COMPUTE-01/02、T-INTEG-01 的对应板级检查及 G3 待完成。[系统实现](../reports/P4-005/20261125-navigator-projection-system/summary.md) |

M6 管本地工作，M7 管包/存储和 M8 握手，M8 管数学运算，分别设可独立替换的测试桩。输出 Tile 内完整累加 K，bias/requant 不得每个 K 分片重复应用。填充按 zero-point/mask 语义处理，不默认数值 0 就是实数零。

P4-002 已先用合成矩阵验证输出驻留阵列。其整数累加、跨 K 片、背压及取消已有仿真证据，4×4 还完成两片 K 的 JTAG 板上自检。真实 profile、M7 集成与 G3 验收仍依赖 P4-001/004/005。[原型验收](../reports/P4-002/20261121-systolic-icarus-synth/summary.md) · [板上自检](../reports/P4-002/20261121-systolic-board/summary.md)

P4-001 的尺寸预研按双投影的真实维度对比逻辑 work、搬运量、Vivado 综合与仿真。首轮 DMA 集成优先评估 8×8 DSP 映射。冻结尺寸前需核对 P3-001 的单包容量、M7 每拍供数和完整路径的实际性能。[阵列尺寸评估](../reports/P4-001/20261123-m8-array-sizing/summary.md)

阵列大小、有效 MAC 并行度、累加器宽度、时钟和资源值在 P4-001/005 随证据确定；不将原探索点 4×4/8×8、100 MHz 写成已满足指标。Convolution、融合和 ping-pong 不作为首版强制前置，只在 P7 证明价值后增量扩展。

**阶段出口：** G3 要求真实算子的数值、协议、实现报告和板级数据，不仅是 PE 仿真或综合通过。资源越界、未达时序或未解释的数值差异阻塞真实 PL 接入，但不阻塞已有 CPU_ONLY 音频系统继续验证。

## 10. P5 — ONNX Custom Operator Integration

**规格：** M3/M4/M5。**目标：** 复用 P1 已验证的 Custom Op 和改图产物，接通真实硬件。P5 不再首次尝试注册，也不重新选择子图。

| Task ID | 内容 / 责任 | 直接前置 | 交付物 | 验收证据 |
|---|---|---|---|---|
| P5-001 | Custom Op→HAL 适配及错误传播 / M4/M5 | P1-005、P3-004 | 输入/输出校验、pack/staging、submit/wait/unpack、资源清理，mock/loopback 可测试路径 | T-RUNTIME-01/02 的后端子项；未支持 shape/ABI 在 DMA 前拒绝；Compute 成功返回时输出已可消费 |
| P5-002 | 匹配真实 PL 的部署包 / M3/M4、集成 | P5-001、P4-005 | 原图/改图/tokens/config/量化/work/库/驱动/bitstream 身份清单和启动检查 | T-MODEL-02、T-RUNTIME-01；错 hash/版本负例有效；TBD 必填项不能出现在可部署 manifest |
| P5-003 | 文件输入三模式完整回归 / 验证、M4 | P5-002 | CPU_ONLY、CUSTOM_REF、HYBRID 的 logits/state/text/CER、内存/延迟对比与故障报告 | T-E2E-01 的文件输入部分、T-RUNTIME-02；相同输入/初态/前处理/decoder，差异符合预设标准 |

Custom Op 通过 HAL 访问共享 buffer，不把 ORT 的普通指针当作设备地址。一次计算包含全部静态 work 的组装与联合完成；任何 work 失败都使逻辑输出无效。失败后终止受影响流，可在清理完成后新建 CPU_ONLY 流；不在部分状态已更新的同一 chunk 中无记录切后端。

**阶段出口：** 三模式正确性和真实 PL 调用证据齐全，完整记录开销。P5 不强制“加速比必须大于 1”作为正确性门槛；慢于 CPU 时仍需保留结果并交给 P7 分析，不得只报告核心 MAC 周期。

## 11. P6 — End-to-End ASR Integration

**规格：** M1/M2/M4/M5 及集成合同。**目标：** 在明确负载下运行 MIC 到文本的连续系统，验证启动/停止、状态及恢复。

```text
MIC → ES8388 / I²S → FIFO / Audio DMA → DDR period
    → Audio Worker：复制/归一化/连续重采样
    → 有界 WaveBlock 队列
    → Inference Worker：sherpa waveform 输入 / 内部 Fbank
    → ORT：CPU 算子 + 固定 PL Custom Op（HYBRID 模式）
    → Streaming State / CTC → partial/final text
```

| Task ID | 内容 / 责任 | 直接前置 | 交付物 | 验收证据 |
|---|---|---|---|---|
| P6-001 | MIC→CPU_ONLY 闭环 / M2/M4 | P2-004、P1-004 | 启停/录音/识别入口、双 Worker、queue/state/EOF 日志 | T-RUNTIME-02、T-PRE-02、T-E2E-01 的 MIC CPU 子项；可在 P4/P5 完成前执行 |
| P6-002 | MIC→HYBRID 集成 / M4、系统集成 | P6-001、P5-003 | 同一录音可回放、模式标识、job/chunk/音频时间关联、异常传播 | T-E2E-01 的 MIC HYBRID 部分；多 chunk 状态正确，无静默丢样/模式切换 |
| P6-003 | 长稳、竞争与恢复 / 验证、M4/M5 | P6-002 | 明确时长/负载的长稳、内存/队列、反复启停、音频/推理竞争、故障注入报告 | T-E2E-02、T-DMA-03 完整联合覆盖、T-AUDIO-03/T-PRE-02 回归；形成 G4 与未关闭联合用例的证据 |

### 16×16 双投影候选

基于现有 16×16 RTL，先准备 OUT 与 FFN3 两个节点的离线替换和独立回放。上板依赖所选 8×8 版本的实板验收及基准证据。此后分步执行 16×16 DMA/Golden/恢复回放、完整节点验证与同条件加速对比。[候选接口与验收顺序](spec/implementation/M5_NAVIGATOR_16X16_REPLAY_CANDIDATE.md)

### P7-002 卷积与量化扩展

从模型中的 dense 1×1 卷积入手，先验证 `pointwise_conv1` 的 U8×S8 GEMM、FP32 输出与要素开销，再接入 `pointwise_conv2` 和 `conv.7`。量化评估同时记录 FP32 节点误差、逐帧预测及流式状态。跨段逻辑作业和权重驻留经架构评审后进入硬件实现，板测依赖 8×8 实板基准。[候选规格](spec/implementation/M3_POINTWISE_CONV_GEMM_CANDIDATE.md) · [首节点评估](../reports/P7-002/20261126-pointwise-conv-gemm/summary.md)

`pointwise_conv2` 单节点候选已通过离线改图、FP32 残差逐位对照和两种阵列的 M8 代表性回放。后续卷积映射扩展至 `conv.7`。[第二节点验收](../reports/P7-002/20261126-pointwise-conv2/summary.md)

### P6-003 下一项开发任务 · HP1 在途停止与恢复

现有领航者镜像已验证短实麦 HYBRID、后台完成有限采集后回收，以及 HP0 通道复用。当前读端提前关闭后仍会采完本轮。在途立即停止曾导致板卡需要复位，优先定位并修复这一阻塞，再扩展连续采集。以现有联合 bitstream、目标 Linux/provider 版本和已验收的 224-period 夹具为基线。[HP1 阻塞 Issue #2](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/2) · [现有板测](../reports/P6-003/20261125-navigator-dma-close/summary.md)

1. 按 M05-ERR-001/002 冻结停止顺序和板测判据。给源停止、provider halt/reset、IRQ 同步、回调排空和 FIFO 清除分别加阶段记录。先用主机和既有合成 SG 入口复现，验证独立超期观察和资源隔离。
2. 在无活跃 HP0 推理的条件下，使用板载麦克风覆盖两种在途状态，即半个 period 和 AXIS 待交付 beat。修复后验证停止期限内完成、停后无旧回调或写入、普通卸载、重开成功。若停止未获证明，验证 OFFLINE 可观测且保留 DMA 所有权。期限沿用冻结配置，未冻结的数值仍记 TBD。
3. 通过单路 HP1 验收后，再联跑短实麦 HYBRID 及一次受控停止，核对 HP0 独立性、旧 epoch 隔离和结果发布。随后推进连续 SG 与 HP0 在途故障专项。CMA 的全板超限并行追踪，维持原 64 KiB 判据。P6-003/G4 按原条件验收，P7-001 仍依赖 P6-003。[连续采集 Issue #4](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/4) · [HP0 恢复 Issue #3](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/3) · [CMA Issue #1](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/1)

两颗 A9 核不等于只能创建两个线程，也不保证 intra-op=2 更快；测试 ORT sequential、inter-op=1、intra-op=1/2 的实际配置。单一 encoder 流相邻 chunk 存在状态依赖，仅重叠下一段音频准备与当前推理，不无依据并行 encoder 状态更新。

**阶段出口：** G4 要求规定负载内持续采样、队列不无界增长、状态/精度正确、无泄漏/死锁及可观测恢复。超载故障注入允许触发已定义的 discontinuity/新 epoch，但不能将该运行当作通过正常连续性验收。

## 12. P7 — Performance Measurement, Optimization & Delivery

**依据：** [PERFORMANCE_BENCHMARK](verification/PERFORMANCE_BENCHMARK.md) 的 BENCH-001～006。P1/P3/P4 已进行必要的早期 profiling；P7 是正确性与稳定性成立后的正式配对评估和优化，不是首次测性能。

| Task ID | 内容 / 责任 | 直接前置 | 交付物 | 验收证据 |
|---|---|---|---|---|
| P7-001 | 固定配置配对 Benchmark / 性能、验证 | P6-003 | B0～B5 的适用实验、每次原始数据、CER/RTF/延迟/CPU/内存/资源及适用功耗报告 | T-PERF-01；warm-up/次数/语料/线程/时钟一致，重叠时间不重复相加，明确阈值/误差和样本量 |
| P7-002 | 有证据的优化迭代 / 瓶颈所属模块 | P7-001 | 优化假设、单因素修改、前后数据、受影响用例回归及版本变更 | 完整调用和 E2E 收益有配对证据；不以精度/稳定性退化换取未声明收益；无值得做的变更时可记录分析结论、不强制造优化 |
| P7-003 | 固定首版发布与复现包 / 集成、验证 | P7-001；若执行 P7-002，须使用其已回归版本 | 最终版本/hash/配置、构建部署步骤、测试/Gate 台账、性能结论、已知限制与复现说明 | G0～G5 证据对应同一发布配置或明确兼容版本；无未解决的首版关键正确性问题；从记录可复现 |

候选优化按测得瓶颈选择：ORT 线程数、音频/推理重叠、buffer 复用、权重 pack、DDR/突发访问、M7 双缓冲、减少 CPU copy、固定子图融合。cached DMA、外部 Fbank、跨 work 常驻权重和更多在途任务都改变合同，必须先更新 ADR/版本和回归范围，不能作为无接口影响的小改动。

**口径要求：** 离线 RTF 使用无采集节拍 sleep 的服务耗时；实时 MIC 报积压/丢样/响应与 drain。报告完整 Custom Op/整机耗时及每阶段数据，不能用 MAC-only 加速比替代整机结果。功耗未测填 TBD，明确不适用才填 N/A。

**阶段出口：** 形成可复现结论。完整功能系统、性能目标达成和已证明的加速收益分别判定；若收益≤1 或实时目标未达，报告实际结论及后续取舍，不以“有报告”宣告性能目标达成。

## 13. Gate、测试与 TBD 关闭矩阵

### 13.1 Gate 与任务对照

Gate 定义沿用现有 TEST_PLAN，不新增降低要求的替代门槛。一个 test ID 可在多任务分层执行，但只有其全部必需子项和环境完成时才标整项 PASS；例如最小 Custom Op smoke 通过不等于 T-RUNTIME-01 的全部 HYBRID 子项已通过。

| Gate | 主要任务证据 | 核心检查 | 仍不能据此宣称 |
|---|---|---|---|
| G0 可行性 | P1-001～006，P3-001 提供容量合同 | T-MODEL-01/02、ARM32 最小 Custom Op/原图；关键 TBD-01/02 关闭 | PL 已完成、接口已通过板测或全系统实时 |
| G1 音频/CPU 基线 | P2-001～004、P1-004 | T-AUDIO-01/02/03、T-PRE-01/02、CPU_ONLY 结果和内存 | 实际 PL 性能/完整 HYBRID 正确性 |
| G2 DMA 合同 | P3-001～006，P6-001 提供 CPU 音频负载 | T-ARCH-01、T-DMA-01/02/03、基础 T-CTRL-01/02；身份/容量/恢复 | 实际模型数学计算通过 |
| G3 单算子 | P4-001～005 | T-CTRL-01/02、T-DATA-01/02、T-COMPUTE-01/02、T-INTEG-01 及真实板测 | 完整模型精度和整机加速收益 |
| G4 混合系统 | P5-001～003、P6-001～003，当前版本 G0～G3 | T-RUNTIME-01/02、T-E2E-01/02、相关 DMA/音频回归 | 正式性能目标已达成 |
| G5 性能结论 | P7-001～003 | T-PERF-01、BENCH-001～006，匹配版本和原始记录 | 未测工作条件下同样实时/稳定，或性能未达却宣称达标 |

### 13.2 32 项测试的实施责任

此表负责测试分派，全部需求到测试的映射以 TEST_PLAN 为唯一来源；不复制一套会逐渐分歧的 requirement 表。新增时序用例与原用例共同构成对应 Gate 的要求。

| Test ID | 主要任务 / 首次验证与后续补齐 |
|---|---|
| T-ARCH-01 | P2-001、P3-001、P3-006；P5-002 校验部署身份 |
| T-MODEL-01 | P1-001、P1-002 |
| T-MODEL-02 | P1-005、P1-006；P4-001 改表时重跑，P5-002 复核发布包 |
| T-AUDIO-01 | P2-002 |
| T-AUDIO-02 | P2-001 资料、P2-004 实板 |
| T-AUDIO-03 | P2-002 仿真、P2-004 实板，P6-003 联合回归 |
| T-PRE-01 | P2-003 host、P2-004 ARM |
| T-PRE-02 | P2-003/004，P6-001/003 联合状态/生命周期 |
| T-RUNTIME-01 | P1-003 最小构建注册，P5-001/002 完整后端与负例 |
| T-RUNTIME-02 | P1-004 CPU、P5-001/003 后端、P6-001～003 流与退出 |
| T-DMA-01 | P3-002 mock、P3-004 板测、P3-006 冻结复核 |
| T-DMA-02 | P3-002/004，P3-006 及 P6-003 受影响恢复回归 |
| T-DMA-03 | P3-005 合成 SG、P3-006 MIC/CPU/加速 DMA 压力、P6-003 HYBRID 回归 |
| T-CTRL-01 | P3-003 骨架、P4-004 真实配置 |
| T-CTRL-02 | P3-003 骨架、P4-004 真实配置 |
| T-DATA-01 | P4-003 stub、P4-004 真实 M8 |
| T-DATA-02 | P4-003/004 |
| T-COMPUTE-01 | P4-002 独立、P4-004 集成、P4-005 实板 |
| T-COMPUTE-02 | P4-002/004 stall/reset、P4-005 实现报告 |
| T-INTEG-01 | P3-004 stub、P4-004 RTL、P4-005 实板 |
| T-E2E-01 | P5-003 文件输入，P6-001 CPU MIC、P6-002 HYBRID MIC |
| T-E2E-02 | P6-003 |
| T-PERF-01 | P1/P3/P4 探索性数据不代替正式验收；P7-001～003 正式报告 |
| T-CONTRACT-01 | P0-003 建事件轨迹格式；P1-006/P3-006/P4-004/P5-002 联合验证接口版本及优先级 |
| T-AUDIO-04 | P2-002 边沿/成帧 RTL、P2-004 停机/时钟与新 epoch 板测 |
| T-PRE-03 | P2-003/004 队列/lease/RESET/EOF，P6-001/003 联合回归 |
| T-MODEL-03 | P1-002/006 schema/覆盖/pack，P5-002 发布包原子性与身份 |
| T-RUNTIME-03 | P5-001 假后端事件调度，P5-003/P6-003 实际生命周期与旧结果抑制 |
| T-DMA-04 | P3-002 mock 事件归约、P3-004/006 目标 provider 启停竞态，P6-003 联合恢复 |
| T-CTRL-03 | P3-003 AXI-Lite/终态边沿，P4-004 真实 M7 完成与 fault |
| T-DATA-03 | P4-003 不同 BRAM 延迟/握手，P4-004/005 完整数据流与取消 |
| T-COMPUTE-03 | P4-002/004 accepted/committed/分片状态，P4-005 对应真实向量 |

### 13.3 TBD 关闭责任

具体 TBD 内容和最晚 Gate 仍以 ADR 为准；下表只指明执行任务。子项关闭要记录数值/选择、来源、环境、日期、版本及验证证据，不能只把 `TBD` 替换成猜值。

| TBD ID | 负责产生证据的任务 | 关闭方式 |
|---|---|---|
| TBD-01 | P1-001～006，P4-001、P5-002 | 真实模型/状态/量化/工作表及版本化交接；初始 Reference 与最终可部署状态分开 |
| TBD-02 | P1-003、P5-001/002 | ARM32 构建、实际注册执行、版本/ABI 与最小补丁 |
| TBD-03 | P2-001/002/004 | 资料核对、MIC/时钟/格式实测 |
| TBD-04 | P3-001/004/005/006 | IP/provider/BD/DT/IRQ/reset、Simple/SG 能力验证 |
| TBD-05 | P1-004、P3-002/006、P4-001、P6-003 | 内存账本、staging 最大包、ring/队列容量和长稳数据 |
| TBD-06 | P4-001～005 | 数值位宽、Tile/接口/BRAM 设计及实现后的时序/资源结果 |
| TBD-07 | P1-006、P3-002/003/006、P5-002 | 公共版本/编码/布局、生成常量、manifest 身份及负例测试 |
| TBD-08 | P0-003 初始化；P1/P2/P4 用例前补齐，P5/P6 验证 | 语料、文本规则、数值/CER/音频/覆盖目标先登记，再执行正式用例 |
| TBD-09 | P1-004、P3-004、P6-003、P7-001 | 先测正常上界/负载，再固定 timeout、测试时长、重复次数和性能门槛；探索数据与验收数据分开 |
| TBD-10 | P0-001 识别条件，P7-001/003 | 明确是否测量、测点/仪器/边界；没有数据不填功耗数值 |

## 14. Agent 分工与并行约束

### 14.1 调度与调用

| 阶段 / 角色 | 模型 / 推理强度 | 触发与职责 |
|---|---|---|
| 主 Agent | `gpt-6.2-sol` / `medium` | 依计划派工、维护状态、检查交付完整性、汇总证据 |
| `asr_technical_review` | `gpt-6.2-sol` / `high` | 关键 diff、跨模块影响、疑难根因、开发与验证的争议 |
| `asr_architecture` | `gpt-6.2-astra` / `high` | 默认架构评审。新增关键接口或行为约定必须评审 |
| `asr_architecture_deep` | `gpt-6.2-astra` / `max` | 复杂架构权衡、尚未收敛的关键契约或大范围返工风险 |
| `asr_local_spec` | `gpt-6-luna` / `high` | 已有架构和契约下起草局部 Spec，按影响进入相应评审 |
| `asr_implement`、`asr_verify` | 各用 `gpt-6-luna` / `high` | 按同一冻结规格分别实现和独立验证 |

在受信任的项目根目录启动新会话以加载[项目配置](../.codex/config.toml)及 `.codex/agents/` 下的角色文件。主 Agent 在派工时选择具名角色。当前工具若只提供 `model` 和 `reasoning_effort`，按表显式传入这两项，并在任务包里写明角色职责。需要显式启动 CLI 阶段时，在项目根执行 `codex -m gpt-6.2-sol -c 'model_reasoning_effort="medium"'`；单独的技术裁决阶段使用 `high` 并携带该争议的任务包。模型档位由主 Agent 按触发条件选择，风险分类与切档由显式派工实现。

项目层高于用户默认和用户 profile，CLI 显式参数优先于项目层。创建子 Agent 时，角色文件中显式填写的两项设置优先，随后是显式 spawn 参数、`[agents]` 默认值、父 Agent 设置。上级强制策略仍约束可用配置。现有会话延续时核对实际主模型与档位，旧子 Agent 只在角色、档位、任务连续性均匹配时复用。

常规并发上限为两个子 Agent（不含主 Agent）。需评审时使用空位，或在安全边界保存交接并结束一个占位任务后安排评审。若当前调用工具不使用本地并发配置，主 Agent 按同一上限排队。子 Agent 默认将新分派交回主 Agent。机械性变更可由主 Agent 直接完成并执行相关检查。功能与验证分别维护实现与测试，同一文件只设一名当前写入者。

### 14.2 风险与裁定

- 暂未解决的缺陷和风险在本仓库 GitHub Issues 跟踪。提交前搜索已有条目，已有同一问题时更新原 Issue。记录任务和需求或测试 ID、环境与版本、复现步骤或风险触发条件、预期与实际、阻塞影响、证据路径和关闭条件。区分已复现的缺陷、待验证的风险和根因假设。
- 任务交接和验收报告引用 Issue 编号。缓解措施、未执行项和新的复现结果追加到原 Issue。按关闭条件完成复测并链接证据后关闭。完整日志继续放在项目证据目录。
- 张量 shape/layout/stride、量化与累加、DMA buffer 所有权和生命周期、cache 一致性责任、寄存器协议、复位与超时恢复、跨线程共享状态的变化，进入 `asr_technical_review`。
- 发现影响行为的规格歧义、需要越过任务可写范围，或连续两轮同类修复未新增证据时，暂停相关局部修改。提交需求 ID、预期与实际、最小复现、差异及已排除假设，由 Sol High 集中诊断。涉及架构选择，再按表调用 Astra。会改变行为的规格修订经裁定后显式更新版本，功能与验证双方同步使用该版。
- 裁定以公共接口、冻结规格和独立证据为准。归为实现错误由功能方修复，归为验证错误由验证方修复。禁止为取得 PASS 而削弱用例、放宽容限或擅改规格。

### 14.3 工作流与共享资源

各工作流按任务依赖、共享文件和开发板资源安排。

| 工作流 | 可独立推进的任务 | 写入范围（后续目标） | 必须等待的交接 |
|---|---|---|---|
| A Model / CPU Reference | P1-001/002/005/006 | `model/`、`scripts/model_preparation/`、自身报告 | ARM profiling 来自 P1-004；DMA 能力来自 P3-001；最终布局与 M7/M8 联合冻结 |
| B Audio / Preprocessing | P2-001/002/003 | `pl/rtl/audio/`、音频 TB、`ps/app/audio/`、自身报告 | P2-004 等 P3-005；Fbank 对象与 Runtime 单一所有者 |
| C DMA / Linux | P3-001/002/004/005/006 | `ps/driver/`、`ps/pl_hal/`、DMA 测试和自身报告 | M6 接口来自 D；板上复位范围和共享文件由集成负责人维护 |
| D PL Control / Dataflow / Compute | P3-003、P4-001～005 | 按 M6/M7/M8 分配 RTL/TB；一个文件一个当前写入者 | 真实 M7/M8 等 G0 和传输合同；M7 可用 M8 stub 并行验证 |
| E Runtime / Custom Op | P1-003/004、P5、P6 | `ps/app/` 非音频部分、`ps/ort_custom_op/`、运行时测试 | 实际后端等 P4-005；提前以 CPU Ref/mock 验证生命周期 |
| F Verification / Integration | P0-003、各用例、P6-003、P7 | 独立参考/测试配置、汇总报告、集成入口 | 验收相应实现和输入版本；参考实现不能从 RTL 结果反向生成 |

公共接口、ADR、TEST_PLAN、主计划、共享 filelist、公共头文件、顶层 BD/DT/XDC 和发布 manifest 均指定单一整合负责人。其他工作流提交具体变更和兼容性影响，由负责人合入并同步消费者。此“负责人”是任务角色，不虚构已分配的人员。

共享开发板实行一次一位操作所有者：记录当前 bitstream/boot/driver/model 配置、正在执行的测试及占用状态。其他工作流继续 host/仿真或排队，不在对方板测中复位、重配 DMA 或更换 bitstream。交接必须恢复/说明实际设备状态，不能只交付代码。

## 15. 单任务交付、Git 与回归管理

**当前开发模式 FAST_DEV（2026-12-02）：** 用户要求精简各活动开发任务的测试，按 [v0.5 §3.1](DEVELOPMENT_PLAN_V0.5.md#31-当前验证模式fast_dev所有-v05-任务适用) 选择核心功能、直接相关的关键保护及性能筛选；本节完整回归表、报告字段和各正式门作为后续集中验证参考，非每项任务必须执行的清单。开发报告采用最小 summary/manifest，未执行项登记 deferred_tests；DEV_DONE 与完整验收 PASS 严格分离。其他模块如 P8/P9 若当前领取开发任务，也按此精简执行，原功能合同和正式门不改变。集中验证由用户另行启动。

### 15.1 任务包与交接报告

主 Agent 用同一紧凑任务包分派功能和验证，分别标记可写范围，验证包提供独立参考入口。任务包沿用现有 Task/M/S ID 与报告目录。

```text
任务 ID 与目标 / 边界
代码基准 commit 或补丁快照和 hash
冻结 Spec 版本/hash、章节和需求 ID
首读入口、直接依赖、独立参考与已取得证据
允许修改路径
验收判据与 Test ID
已知失败、已有复现、已排除假设
升级条件与当前阻塞
```

优先给路径和章节，按依赖补读。新模块与独立验证优先新建空历史上下文，传入任务包。显式 spawn 工具支持时使用 `fork_turns=none`。同模块连续调试可复用对应角色线程。压缩或换线程前，在同一任务记录保存现象、可复核事实、已试方案、已排除假设及下一步实验，新接手先核对代码和规格身份。追加摘要会沿用线程历史，带历史的 fork 会复制历史。只有明确创建无历史的线程时才按新上下文交接。

主 Agent 维护里程碑、约束、依赖、阻塞和有效交付状态。子 Agent 返回摘要与证据路径，完整日志、波形和调试过程留在相应 run 中。

以下内容保存为 `reports/<task_id>/<run_id>/report.md`，这是未来产物路径，不是已创建报告。

```markdown
# Task Completion Report

Task ID:
Task Status: NOT_STARTED / IN_PROGRESS / BLOCKED / DEV_DONE / DEV_DEFERRED / DONE (正式完成须满足相应完整门)
Objective / Scope:
Owner Role:
Input Spec / Model / ABI / Bitstream Versions:
Verified Code Commit / Patch Snapshot and Hash:
Independent Oracle / Reference Version:
Dependencies and Evidence:
Requirement IDs / Test IDs:
Files Changed:
Implementation Summary:
Commands, Working Directory, Host/Target, Exit Codes:
Test Results: 按仿真、软件参考对比、板测、端到端逐项记录 NOT_RUN / BLOCKED / PASS / FAIL / N/A
Not Run / Blockers and Reasons:
Raw Logs / Output Hashes / Reproduction Steps:
Resource / Performance: measured / estimated / TBD / N/A
TBD Items Closed or Still Open:
Known Issues / Impacted Tasks:
Recovery / Cleanup / Device State:
Next Handoff and Remaining Gate Evidence:
Review Rounds / Usage (when visible) / Escaped Findings:
```

模型/硬件接口交接包必须包括有限 shape、dtype/量化、pack/unpack、work 表、Golden 和容量约束；驱动交接包括 UAPI/ABI、设备配置、所有权/恢复规则及可运行测试；运行时交接包括三模式、注册点、状态/EOF/reset 和线程配置。交接内容必须由同一个 manifest 标识，不能拼接不匹配版本。

### 15.2 代码与 Git

- RTL 采用可综合 SystemVerilog，保持 M6/M7/M8 边界；运行时使用 C/C++，PC 模型准备使用适合的脚本工具。复用原厂语言/代码时记录适配边界，不为统一扩展名而重写。
- 开始修改前检查真正的 Git 根目录与状态。已有仓库可用任务分支/独立 worktree；共享工作目录不可被其他 Agent 随意切分支。无 Git 时如实报告，用限定文件范围和 hash 保留基线，不自动初始化远端、提交或发布。
- 不覆盖用户或其他 Agent 未提交内容。模型大文件、语料、工具生成缓存和凭据不混入代码提交。M1/M2 和 M3/M4 按目录总表的文件归属维护共享目录，模块私有头与源码相邻。仅为当前任务创建真实源码与构建入口，`.gitkeep` 只作空目录占位。 `work/` 旧脚本按迁移记录保留，正式复跑走项目入口。
- FPGA 工程尽量以 Tcl/版本化约束复现；工具版本、IP 配置、device tree、编译选项和许可证来源随报告记录。
- 若项目采用 PR，描述包含问题、实现行为、影响合同、相关验证和未运行部分；仅以已执行结果作合并依据，不强制为本地尚无远端的项目制造 PR 流程。

### 15.3 变更影响与回归

| 变更 | 正式相关回归范围（FAST_DEV 仅取直接相关核心子项，剩余进入 backlog） |
|---|---|
| 模型版本、子图边界、dtype/量化 | T-MODEL-01/02、T-COMPUTE-01、T-RUNTIME-01/02、T-E2E-01；重新评估性能 |
| pack、Tile、work 表或计算接口 | T-MODEL-02、T-DATA-01/02、T-COMPUTE-01/02、T-INTEG-01、T-E2E-01 |
| UAPI、控制寄存器、DMA/Cache/恢复 | T-DMA-01/02/03、T-CTRL-01/02、T-INTEG-01、相关 Runtime/E2E |
| 音频格式、重采样、queue/epoch、特征 | T-AUDIO-01/02/03、T-PRE-01/02、T-RUNTIME-02、T-E2E-01/02 |
| 时钟、约束、资源/存储结构 | 受影响 RTL/CDC、实现时序/资源、算子板测和相关音频/DMA 并发 |
| 仅文档导航/措辞 | 文件/引用/需求追踪检查；不伪造模型或板级回归 |

选择与实际影响相符的回归，不重复执行无关大型测试。新增失败、接口变化或证据不兼容时才扩展复测范围。

验证先用冻结规格、独立参考模型和边界条件定义判据，再检查实现。开发和验证可并行准备，正式结果必须绑定同一明确的 commit 或补丁快照。当前目录无 Git 时，用冻结文件副本或补丁加 SHA-256 清单绑定，注明起点、涵盖文件和规格版本。执行前后核对身份，变化后的版本需重新取得受影响用例的证据。开发解释或 RTL 实际输出只作诊断输入。

主 Agent 检查证据完整性、快照身份和关键差异，针对新增风险、证据缺口或争议复跑关键用例。复核时复用已绑定的有效结果。按每个验收通过任务记录主 Agent 与各子 Agent 的总消耗（含评审与返工）、返工轮数及后续发现的漏检；不可见的用量记为未采集。

## 16. 阻塞处理与首版完成定义

### 16.1 阻塞只作用于依赖链

| 问题 | 必须阻塞 | 可继续 |
|---|---|---|
| 真实模型/量化/shape 与假设不同 | 该版本的 M7/M8 冻结与 PL 改图部署 | 模型修正、PC Golden、音频/通用 DMA 验证 |
| ARM32 构建/注册不可用 | G0 签核、板上混合推理承诺 | PC 分析、运行时兼容性修复、音频/RTL 仿真 |
| DMA 数据损坏/ownership/恢复错误 | 接入受影响 DMA 的正式板级集成 | 独立数学/数据流仿真、驱动诊断；不要继续复用不安全 buffer |
| 算子与 Golden 不一致 | HYBRID 正确性验收 | CPU_ONLY 音频、量化/pack/算术定位 |
| 资源/实现时序不满足 | 使用该 bitstream 的部署验收 | 参数/存储/流水调整及相关 Reference 回归 |
| 缺硬件/工具/资料 | 依赖它的测试及 Gate | 能实际运行的检查和 Reference；明确未执行项 |
| 完整 PL 路径慢于 CPU | 加速/实时目标达成结论 | 保留功能系统与原始数据，分析并选择有依据的优化 |

每个阻塞记录实际失败证据、影响任务、下一步诊断和解除条件；不以取消测试、提高容差或换成合成小例子来关闭真实问题。

### 16.2 完成状态分开报告

**首版功能完成（G4）：** MIC 真采集、ARM32 目标模型、至少一个真实子图由 PL 执行、共享 Buffer/DMA 正确、完整混合推理和连续状态/CTC 运行，在冻结负载内启动/退出/恢复和长期内存稳定；G0～G4 的关键证据齐全，无关键正确性 TBD。只用合成矩阵或 WAV 的演示不满足 MIC 系统完成定义。

**首版评估交付完成（G5）：** 同一配置可复现，CER/RTF/端到端延迟/CPU/内存/PL 资源/时序有报告，功耗按适用性处理，数据可重算，所有性能目标分别标注达成/未达/未测。已测但未达的结论可以形成真实评估报告，不能写成“性能验收通过”。

**加速或实时目标达成：** 在以上基础上，完整路径加速比、离线服务能力、实时积压/丢样/延迟分别满足预先固定的指标；未达到时明确列出限制和后续计划。不能从实时采集期间 wall/audio≈1 推断算法实时。

## 17. 当前下一任务与排期方式

**2026-12-02 当前优化工作流：** 按 [v0.6](DEVELOPMENT_PLAN_V0.6.md) 从 develop 领取 V06-00～08，先完成基线与新矩阵接口冻结，优先单 HP0 自主访存和硬件 layout/结果写回，再对宽数据通路、独立数据时钟与 HP0+HP2 做单因素筛选。FAST_DEV、detached worktree、单一共享写域 owner 和独立验证继续适用；不领取旧 V05/U/INT4/M8 提频任务。

按 PS 推理优先级，先交付了文件和 stdin 流式推理。两种模式能在 EOF 前发布非空 partial，正常结束与锁定语音基线一致。领航者实板的 CPU_ONLY 管道重放已通过，接入 M2 的真实采集输出和验证板端实时性仍待完成。[流式推理验收](../reports/P6-001/20261125-m4-stdin-streaming/summary.md) · [领航者实板重放](../reports/P6-001/20261125-m4-stdin-navigator-b1/summary.md)

实际 sherpa 固定投影 Decode 和 P5-002 Windows 离线启动校验通过验收。启动器在加载 ORT 前验证包，`CPU_ONLY` 与 `OFFLINE_FIXED` 独立运行。ARM32 原生启动门禁保留为后续子项，需在目标 ABI 下验证模型、工作表和运行库身份。HYBRID 与完整 P5-002 仍需匹配实际驱动及 FPGA 构建。完整 P6-001 按表依赖实板录音。[sherpa Decode 验收](../reports/P6-001/20261125-m4-sherpa-fixed-decode/summary.md) · [P5-002 离线启动验收](../reports/P5-002/20261125-offline-startup/summary.md)

开发板断开期间，P2-004 的 PS 离线采集控制、证据绑定和归档已通过。P5-001a 的固定投影 ORT→HAL 离线适配使用已验证 P1-006 工作表，在 Windows 与 QEMU Cortex-A9 通过真实 ORT 测试。P2-004 的实板录音与 P5 的实际 Linux DMA 执行，以及依赖它们的后续验收，按各自依赖恢复。[PS 执行次序](../reports/P2-004/20261125-mic-ps-dispatch/summary.md) · [固定投影离线验收](../reports/P5-001/20261125-fixed-projection-ort-host/summary.md)

**P3-003 合成控制面和 P3-004 三组 DMA 探针已通过各自验收。** 联合探针验证 RX armed、START、三方完成和实际长度。异步探针验证真实 RX armed close、START 后取消、真实事件迟投递、受控恢复超期及后续停写回收。生产固定 work executor、在途 TX 或输出背压下关闭、外部解绑和真实 provider 永久阻塞仍需专项证据。[M6 控制面](../reports/P3-003/20261124-m6-control-synthetic/summary.md) · [Simple DMA 回环](../reports/P3-004/20261124-navigator-dma-loopback/summary.md) · [联合探针](../reports/P3-004/20261124-navigator-m6-joint/summary.md) · [归约验收](../reports/P3-004/20261124-m5-async-events/summary.md) · [异步板测](../reports/P3-004/20261124-navigator-m6-async/summary.md)

**P3-005 的独立合成 Audio SG 子项已完成。** 修正 S2MM Status Stream 配置后，领航者两轮板测均验证了实际回调、背压、跨 epoch 租约、停机与正常释放。下一项为 P2-004 的真实 MIC 有限录音，联合压力与正式容量继续由 P3-006 验收。[Audio SG 实板验收](../reports/P3-005/20261124-navigator-audio-sg/summary.md) · [有限录音合同](spec/implementation/M1_M5_P2_004_MIC_BOARD.md)

**P4-005 的系统级离线实现已通过。** Navigator 的 GP0、HP0 和 Simple DMA 已接到真实 8×8 核心，100 MHz 整机布线达标。板级桥接 RTL 回放继续逐字匹配 Golden。准备板卡后先执行双投影 DMA 测试，再按依赖推进 P5-001 实际后端。[结果与输出验收](../reports/P4-003/20261125-m7-result-tx/summary.md) · [联合 RTL 验收](../reports/P4-004/20261125-navigator-projection-core/summary.md) · [系统实现](../reports/P4-005/20261125-navigator-projection-system/summary.md)

8×8 联合路径的板测仍待完成，实际 DMA 搬运采用 P3-004 回环取证的 provider 能力和停止条件。[回环探针规格](spec/implementation/M5_P3_004_DMA_LOOPBACK.md)

日历排期、负责人姓名、可用板时和人力估算在 P0 审计后填写；本版本不虚构工期。跟踪表应使用 Task ID、owner、status、依赖版本、开始/完成时间、证据路径和阻塞原因，而不只用阶段完成百分比。

## 18. v0.1 → v0.2 主要修订

1. 与 M1–M8 规格及 G0–G5 门槛对齐，明确 P/M/G 三种编号的区别。
2. 将 ARM32 最小 Custom Op 和完整 CPU Reference 改图前移 P1；P5 专注真实 PL 后端。
3. 将 P4 分为 M6 控制、M7 数据流、M8 计算和顶层/板测，M6 骨架前移 P3。
4. 修正 Fbank 所在线程，明确音频 period/WaveBlock/模型 chunk、SG period 所有权和 discontinuity。
5. 增加 MIC CPU_ONLY 提前闭环，细化 Audio DMA、loopback、真实计算之间的任务依赖，避免整阶段互等。
6. 按真实 dtype/zero-point/位宽语义设计算子，取消无依据的 signed INT8、必须 requant 等假设。
7. 将任务映射到既有 23 项测试和 10 项 TBD，加入冻结/交接/共享文件/板卡资源规则。
8. 目录统一沿用 ps/pl；报告按 task/run 归档；区分功能完成、评估报告完成与性能目标达成。

## 19. v0.3：跟随 Specification v0.2 的时序与逻辑合同

本版不新增阶段或自动开始实现，保留 33 个任务和无环依赖。任务实施时必须读取各模块新增的行为章节及 [SPEC_REVIEW](verification/SPEC_REVIEW.md)，不能继续采用旧草案中的任选握手/缓冲方案。

各相关任务的完成判据在原表基础上**必须包含第 13.2 节分派的新行为用例**。具体为：P1-006 交付可校验的段/索引公式；P3-002/004 实现 WAIT_EXPIRED 与 job_deadline 区分和编程封闭；P3-003 遵守 write_commit、busy ERROR 和终态优先级；P4-002/003 使用配对 MAC、分片响应、可背压逻辑接口及 V1 单缓冲；P2/P5/P6 遵守旧 epoch 失效/RESET ACK 和唯一 stream 所有者。

生产 profile 的参数/ID 仍待对应 TBD 关闭，具体尺寸、位宽、频率、期限不能由 Agent 猜定；已明确的事件规则、输出顺序和回收条件不能再作为 TBD 推给后续实现。

## 20. v0.4：子模块级可交接工作项

[实现规格入口](spec/implementation/00_IMPLEMENTATION_INDEX.md) 增加 53 个子模块，每项已有建议源码路径、接口、状态/数据所有者、实现方案、指标和 test ID。保留原 33 个 P 任务与依赖，新增的 S ID 用于任务内部拆解，不再用“完成 M7”代表其所有子项都已验收。

| 模块与子项 | 既有 P 任务 | 模块内实现顺序 | 必须交付的关键证据 |
|---|---|---|---|
| M1.S01～S06 | P2-001/002/004 | profile→I²S→CDC→packet→生命周期/快照→板录音 | bit/slot/period 轨迹、CDC 和 epoch、真实 WAV |
| M2.S01～S06 | P2-003，P6-001 集成 | lease/格式→连续重采样→队列→RESET/EOF→feature 对照 | 分段一致性、所有权、满队列竞争 |
| M3.S01～S07 | P1-001/002/005/006 | 来源→图/trace→数值→改图 Ref→work/pack→校验发布 | shape/量化证明、work 覆盖、容量、同源常量 |
| M4.S01～S07 | P1-003/004/005，P5/P6 | loader/adapter→CPU Ref→单流→MIC CPU→PL→恢复 | ARM32 注册实际生效、generation/取消、三模式 |
| M5.S01～S08 | P3-001/002/004/005/006，P5-001 | provider→UAPI/buffer→planner/events/recovery mock→executor→音频 | RX armed、联合完成、内核组装、外部停写、lease |
| M6.S01～S06 | P3-003，P4-004 | AXI-Lite→寄存器/计数→ROM→FSM/IRQ→M7 | commit/read snapshot、优先级、错误早可见 |
| M7.S01～S07 | P4-001/003/004 | parser/RAM→向量→结果/TX→控制/故障→M8 | byte oracle、RAM latency、完整配对、末 beat stall |
| M8.S01～S06 | P4-001/002 | 位宽/单 lane→分组→多 slice→finalize→response→M7 | 精确数学、group 周期、accepted/committed、取消排空 |

每个 P 任务报告增加 `submodules: [{id,status,profile_hash,test_ids,evidence,open_tbd}]`。有叶子模块完成但所属集成/板测未完成时，只将该叶子标 DONE；整任务与 Gate 保持原判据。代码路径合并/重命名需登记映射，不改变 S ID 的单一职责与验收范围。

P4-001 必须先交付联合 profile、RAM 包装接口、P_LANES 折叠方案和资源/周期公式，再让 P4-002/003 消费；P3-002/004 必须落实 M5 内核 executor 与回调/recovery 的唯一所有权。合成参数只用于不依赖真实模型的协议验证。

新增实现方案未关闭 TBD-01～10，也没有执行 P0/P1/其他开发任务。若首版完整 job staging 不满足实际内存，P1-006/P3-002 的容量检查应失败，先调整分区或提交新的按 work staging 合同，不绕过内存门槛。

## 21. v0.5：审查后执行门槛

使用[需求追踪](verification/REQUIREMENTS_TRACEABILITY.md)的canonical ID交接；旧别名不增加新需求。171条要求映射53个S单元与32项测试。任务包链接[审查报告](verification/SPEC_REVIEW_REPORT.md)的相关条款，选择明确的Proposed合同/profile并记录hash；真实模型/ABI/板级参数未闭合时不能把原型标生产完成。

P3-002/004落实TX/RX/CPU aggregate角色、唯一内核executor、独立deadline和阻塞恢复监督；P3-003落实零strobe访问优先级及START读回；P4-003落实最终result写提交与param_snapshot；P1/P5/P6落实ORT worker RunContext、空EOF与新stream READY后重启。对应测试执行步骤已补入TEST_PLAN第9节。

原33个P任务和依赖保留。本次仅文档修订，所有开发/硬件测试仍待执行；不能以Gap状态“文档已修订”关闭TBD或G0～G5。

## 22. v0.6：开发目录落地

已按[项目结构与开发位置](PROJECT_STRUCTURE.md)建立 PS/PL、模型、工具、验证、配置、依赖、构建和交付目录；53 个 S 单元与公共接口/集成文件均有开发位置。根目录 README、AGENTS 和忽略规则，以及各主要区域 README 已建立；历史总体设计和原文档保留。

P0-002 的上述组织子项完成，依赖版本/许可清单、P0-001 环境审计及 P0-003 真正可运行入口仍待执行。原 33 个 P 任务及依赖不变，不能以目录骨架将 P0-002 整项、模型/RTL/板测或 Gate 标为 DONE/PASS。

## 23. v0.7 音频实现和验收状态

| 工作包 | 已验证结果 | 待完成 |
|---|---|---|
| P2-001 | 底板 V3.9 原理图、XDC、MIC 和 Codec 接线资料核对。参见[资料记录](../reports/P2-001/20261117-board-docs/summary.md)。 | 实物 revision、匹配 BSP、Codec 读回和时钟/格式实测。 |
| P2-002 | I²S、XPM 异步 FIFO、PCM 分包、采集状态与快照的本机仿真和 XC7Z020 独立综合通过。参见[采集验收](../reports/P2-002/20261118-capture-xpm/summary.md)。 | 以实际板级时钟复核布线后的约束与 CDC。 |
| P2-003 | PCM 租约、归一化、流式重采样、WaveBlock/EOF 的合成配置已通过主机测试，并在领航者 ARM32 复跑了前处理集成和重采样。参见[实施合同](spec/implementation/AUDIO_IMPLEMENTATION_HANDOFF.md)及[ARM32 回归](../reports/P2-004/20261124-arm32-preprocessing/summary.md)。 | 目标模型特征配置与 sherpa 实际生效值比对。 |
| P2-004 / G1 | 合成整链与 ARM32 前处理重放通过。有限采集数据通路通过 Icarus、Vivado XPM 和独立综合，修订后 CDC 结构检查无临界告警。ES8388 初始化通过 I²C 回归与独立综合。[ARM32 回归](../reports/P2-004/20261124-arm32-preprocessing/summary.md) · [有限采集 CDC](../reports/P2-004/20261125-mic-finite-cdc/summary.md) · [Codec 初始化](../reports/P2-004/20261125-es8388-capture-init/summary.md) | 建立时钟测量与控制接口，验证集成布线的 Gray/快照总线约束，接入现有 Audio SG 后取得 MIC→DDR→WAV 实测。[有限录音合同](spec/implementation/M1_M5_P2_004_MIC_BOARD.md) |

板卡暂不可用时，P2-004 优先完成 PS 侧。PCM32LE 重放通过 Windows、Ubuntu 与 QEMU Cortex-A9，WAV 和归档 JSON 导出通过 Windows 与 Ubuntu 回归。有限采集控制、证据解码和模拟调用次序通过主机与 QEMU 验证和目标 ARM Linux Kbuild。Linux 只读归档通过 Ubuntu 真内核读档、引用回收和并发注销测试。固定模型自带的两段语音通过归档、重放与 Zipformer 原图 CPU 推理闭环。Linux 真实平台调度和 MIC、时钟、DMA、WAV、前处理的联合验收保留待接板项。[PS 重放](../reports/P2-004/20261125-mic-ps-replay/summary.md) · [WAV 导出](../reports/P2-004/20261125-mic-ps-export/summary.md) · [采集控制](../reports/P2-004/20261125-mic-ps-session/summary.md) · [证据解码](../reports/P2-004/20261125-mic-ps-facts/summary.md) · [执行次序](../reports/P2-004/20261125-mic-ps-dispatch/summary.md) · [Linux 归档](../reports/P2-004/20261125-mic-ps-linux-archive/summary.md) · [语音推理闭环](../reports/P2-004/20261125-mic-ps-speech-smoke/summary.md)

## 24. P8：PS 应用服务与外部接口（2026-11-26；2026-11-27 调整优先级）

**当前先做串口原型。** [M9 串口规格](spec/09A_PS_SERIAL_PROTOTYPE.md) 为 P8-S01～S04 的行为、归属和验收入口；先完成阶段 A 被动接收/人工总结，再做阶段 B 独占 UART 的简单控制。所有实现任务 NOT_STARTED；本轮仅补充规格。原 P8-001～008 网口工作包延期保留，不是串口前置；数据库/ACK/补传不加入本轮。

| 当前任务 | 最小交付 | 验收入口 |
|---|---|---|
| P8-S01 | PC 串口接收、人工终端、文本保存、总结 stub | T-SER-01/02；阶段 A 可先交付 |
| P8-S02 | PS 串口包装应用、三命令、有限会话和有界收发 | T-SER-02/03/04 host/mock；不重写推理/DMA |
| P8-S03 | 简单 UI、控制与异步总结 | T-SER-03/05；与 S01 同文件顺序修改 |
| P8-S04 | ARM32 与真实 UART/console 移交、有限实麦联调 | T-SER-04/06；未隔离控制台时只支持阶段 A |

### 24.1 后续网口工作包（延期）

新增[M9规格](spec/09_PS_APPLICATION_SERVICE.md)，在M4结果/控制边界之上开发Linux应用服务。详细任务、文件归属和验收以该文§3、§13–15为准。本节扩展原P0～P7计划，保留所有既有任务和Gate的含义与状态；本次只完成规格文档子项，P8各实现任务均NOT_STARTED。

| Task | 输出 | 依赖与验收入口 |
|---|---|---|
| P8-001 | API/schema/fixture与依赖、平台能力和参数冻结 | 当前M9合同；APP-G0；本轮文档审查不代替平台取证 |
| P8-002 | 会话状态机、RuntimeBridge、mock控制/结果 | P8-001；T-APP-02～05 |
| P8-003 | codec、唯一dispatcher、持久journal与恢复 | P8-001/冻结的bridge；T-APP-01/03/06/09 |
| P8-004 | HTTP/WS、角色、cursor/ACK与连接隔离 | P8-002/003；T-APP-01/02/07/08/14 |
| P8-005 | 独立reference collector与异步summary stub/outbox | 冻结wire contract；T-APP-10 |
| P8-006 | ARM32打包、服务生命周期与真实ASR源接入 | P8-002～005 host结果与对应板级证据；T-APP-11/15 |
| P8-007 | 有限实麦、网络、PC接收的板级闭环 | P8-006；T-APP-12；APP-G2 |
| P8-008 | 容量/故障/长稳、配对指标与交付包 | APP-G2；T-APP-13及适用故障场景；APP-G3 |

主整合者维护Spec/schema/索引，PS功能与独立验证分别领取允许路径。真实HP1即时停止、HP0恢复、CMA和持续采集继续引用Issue #1～4；网络服务不得用关闭进程或HTTP超时绕过原恢复合同。APP-G0～3仅是应用门槛，不关闭G0～G5或提升加速/实时结论。

## 25. P9：中文 TTS、音频播放与模式切换（2026-11-27）

用户要求保留 ASR 模型并加入中文小型 TTS，ASR/TTS 根据情况切换、暂不同时推理。详细任务包、可写范围、依赖、验收与后续 agent 入口在 [TTS_DEVELOPMENT_PLAN](TTS_DEVELOPMENT_PLAN.md)，该文件为 P9 任务权威定义，本表仅导航。

| Task | 交付与依赖 | 状态 |
|---|---|---|
| P9-T01 | 候选来源/hash、中文前端、PC 文本到 WAV | Windows API 和 CLI 已验，人工听感待验 |
| P9-T02 | T01 后 ARM32 兼容性、1/2线程、选型、常驻/切换内存预算 | 实板合成与对照已验，生产选型和驻留预算待冻结 |
| P9-T03 | 播放物理/格式/时钟/DMA/停止合同；可与 T01 并行 | V3.9 播放合同已冻结 |
| P9-T04 | T03 后独立固定 WAV 播放、M5 TX、FIFO/I²S、板级排空 | 固定 WAV 实板资格通过，完整部署门见 P9 计划 |
| P9-T05 | 有限 ASR 收尾、互斥许可、常驻生命周期、取消与新 epoch | 双驻留主机/ARM 仿真控制已验，真实 owner 与期限监督待集成 |
| P9-T06 | 复用 P8 串口基础，显式 v2 的 speak/cancel/status 与 PC UI | 统一工作台与连续两轮复读已在实体 UART 验证，取消和部署验收待执行。[验证](../reports/P9-T06/20261128-voice-workbench/summary.md) |
| P9-T07 | 匹配构建的真实 ASR→TTS→ASR、负例、内存/长期稳定与 Gate | 初始实板闭环通过，完整 Gate 待验。见 [P9-T07 实测](../reports/P9-T07/20261128-initial/summary.md)。 |
| P9-T08 | 功能闭环后可选句间预生成/固定提示缓存/测得瓶颈优化 | NOT_STARTED / OPTIONAL |

规格：[M9 模式](spec/09B_SPEECH_MODE_CONTROL.md)、[M10](spec/10_TTS_RUNTIME.md)、[M11](spec/11_AUDIO_PLAYBACK.md)。T-TTS-01～06、T-PLAY-01～06、T-SWITCH-01～08 由对应规格定义执行合同，测试追踪和 TBD-TTS-01～06 已登记。按 P9 计划核对已执行证据；模型、软件、RTL、UART、板级与性能状态均不得自动改 PASS。继续按 §14～15 的角色、单文件 owner、单板 owner 与证据快照执行。

## 26. INT8 加速器供数、调度与利用率优化（2026-11-29，历史排程）

本节历史执行权威为 [吞吐优化计划 v2.0](ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md)，延续 P4-001/P4-003/P4-004、P7-001/P7-002 与 M5 DMA 所有权。历史微架构评估见 [固定版本报告](reviews/ACCELERATOR_THROUGHPUT_REVIEW_20261128.md)。已完成 T0a 主机冻结、T3 16×16 W8 双缓冲、T5 A panel 复用及匹配 M5/HAL、100 MHz R2 完整实现、实板与单录音流式配对；不重复领取。T5 仍比原图 CPU 慢，完整 Custom Op 约41.78 ms/Decode，M6 仅2.138 ms、有效利用率34.5%；当前单64-bit AXIS @100 MHz 带宽上限和 PS 逐 work 诊断/调度共同限制收益。[原始配对](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/53c3208664c4cd798eaae8079f2c6589ed9feb2d/reports/P7-001/20261129-t5-streaming-profile/raw/paired-profile-02.json)

| 任务 | 优先级 | 主要交付 | 初始状态 |
|---|---|---|---|
| U0 | P0 | 独立账本、细粒度供数/计算/输出/调度计数、CPU 同边界及 DMA 微基准 | NOT_STARTED；旧 T0a/T0b 证据复用 |
| U1 | P0 | 生产/诊断路径分离；安全合同下减少完整缓冲重读校验 | NOT_STARTED |
| U2 | P0 | 静态权重池、预布局、动态缓冲复用、减少构包/复制 | NOT_STARTED |
| U3 | P0 | 有界 group 自主调度、真实 DMA/IRQ 合并、整 job 原子发布 | NOT_STARTED |
| U4 | P1 | A/B 双复用、bank 生命周期、固定工作表与实际字节 | NOT_STARTED |
| U5 | P1 | 装载 K64 与计算分片解耦、非末片不强制排空 | NOT_STARTED |
| U6 | P1 | credit 预读、AXIS II=1、跨 work 结果流水 | NOT_STARTED |
| U7 | P2 | 仅在供数瓶颈证据支持时扩展 DMA/独立数据时钟 | NOT_STARTED / CONDITIONAL |
| U8 | P2 | 有收益的静态白名单、同精度 CPU/PL 多轮配对与系统签核 | NOT_STARTED |

建议目标：先将完整双投影 Custom Op 降至≤10 ms/Decode、各路物理成功 IRQ 48→≤8；再争取 M6 有效利用率≥65%、TX约0.69 MB、IRQ≤4，并取得同边界 CPU 局部收益及原图 ASR 净加速。均为待验证目标；真正发布需功能、故障恢复、完整 route、板测、资源、精度不变的多语料配对全部符合相应门。报告按主计划 §15 和吞吐计划 §13 留存。T6/T7/T8 分别由 U3/U6/U8 承接；旧 T1 高频、T2/T4 低精度专用任务退出排程。Issue #3/#11 继续管理恢复和完整调用；#17/#18 仅历史提频问题，不关闭或领取。

## 27. 当前排程变更与历史证据（2026-11-29）

用户明确先解决 INT8 供数与 PS 调度、去掉 INT4 开发计划。撤销原 I0～I7 及 W4A8/W4A4 紧凑传输、新阵列、低精度累加的当前执行授权；不因某项 INT8 指标未达到而自动切换精度。恢复 INT4 需用户另行决定。已存在 INT4 原型、规格、实验报告与 Git 历史继续保留，不把历史设计发布视作新增任务或已验收实现。旧计划内容可在 [历史固定提交](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/blob/bc74c535f90da9f5e925373b85eb7cabe045e1e1/docs/ACCELERATOR_INT4_NEXT_PHASE_PLAN.md) 查阅，仅供追溯，不能用于领取。P8/P9 既有独立计划未改变。此次修改仅为开发排程与验收设计，不新增 RTL/驱动/模型实现或测试通过。

## 28. 项目 v0.5 排程（2026-12-02，历史）

[V05-01～08 执行计划](DEVELOPMENT_PLAN_V0.5.md) 以 develop `67d6fb4` 为源码锚点。PR #21 已整合历史分支，opt-in 候选未因合并取得新的板测或发布资格。V05-01 复核合并后基线、关闭实际时钟问题并冻结全模型性能预算；V05-02 完成 BTT19 四组系统执行，V05-03 优化 PS group 热路径，V05-06a 并行完成 HP0 实测；再按增量收益执行 V05-04/05、条件 V05-06b 和 V05-07 静态节点扩展。V05-08 以代表性固定录音的核心集成与性能筛选作为开发阶段出口，并汇总集中验证 backlog；多语料、正式 G0～G5、异常/稳定性回归留待用户另行安排的 QUALIFICATION，release 门不变。本文 §14–15 与 AGENTS 分工继续生效。项目阶段 v0.5 不等于主文档修订号或 release；本次文档提交不增加测试 PASS。

## 29. 项目 v0.6 排程（2026-12-02）

[当前 V06-00～08 开发计划](DEVELOPMENT_PLAN_V0.6.md) 以 `23ec9b8` 为源码锚点，继承 v0.5 BTT19 整机实现、U4 单 B 与连续 K 离线结果及待板验项。PS 热路径改为受控 DDR 矩阵池与描述符；PL 在独立 ABI/profile 下自主访存、Tile/Banking、复用和标准 C 写回。V06-01 必须先冻结 M5 内存授权与 M6 专属 DataMover 命令的所有权及停写语义；旧 profile 和 audio 不受影响。固定 INT8、16×16、100 MHz M8，宽数据通路和 HP0+HP2 依据实测筛选。FAST_DEV 只做核心功能、相关保护和性能筛选；后续集中验证由用户启动，release 门不变。v0.5 余项按新计划 §2 转移，不宣告完成。本文修订不增加实现或测试 PASS。
