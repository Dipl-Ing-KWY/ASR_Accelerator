# Zynq-7020 端侧 ASR 异构加速系统——总体设计

> **Project:** ASR_Accelerator  
> **Document:** `docs/OVERALL_DESIGN.md`  
> **Version:** v0.1（Architecture Baseline）  
> **Date:** 2026-11-15  
> **Status:** 总体设计草案，模型精度、ARM32 构建与加速收益尚待实测  
> **Target:** 正点原子领航者 ZYNQ-7020（XC7Z020CLG400-2）

> 2026-11-27 设计增量：见 [中文 TTS 开发计划](TTS_DEVELOPMENT_PLAN.md)及本文 §23。以下早期总体设计与历史状态保留；新增 TTS / 播放 / 半双工切换为 Proposed，未有本功能运行与板测证据。

## 1. 项目目标与设计范围

### 1.1 项目目标

基于 Zynq-7020 开发板实现**完全离线、中文流式自动语音识别（ASR）**：

1. 通过板载麦克风和 ES8388 Audio Codec 采集语音；
2. PS（双核 ARM Cortex-A9）运行 Embedded Linux、音频前处理及 ONNX 推理框架；
3. PL（FPGA）对**事先选定**的模型算子或子图执行 INT8 加速；
4. PS/PL 通过共享 DDR3 Buffer 传递 Tensor，使用 AXI 控制、AXI DMA 搬运；
5. 最终比较 CPU-only 与 PS/PL 异构推理的 CER、延迟、RTF、内存及 FPGA 资源消耗。

### 1.2 设计原则

- **固定模型（Model-specific）**：第一版只支持一个特定模型，不设计通用 NPU 指令集。
- **离线分区**：开发阶段确定 CPU/PL 算子边界，避免运行时动态识别、分区及调度。
- **固定执行模板**：PL 端通过简单 FSM + 固定 Tile 规则执行加速 Block。
- **开源优先**：复用 sherpa-onnx、ONNX Runtime、Linux DMA API、厂商音频例程和 AMD AXI DMA IP。
- **共享 DDR、分阶段减少复制**：先实现正确的 DMA Buffer 生命周期，再优化跨算子的共享与零拷贝。
- **基线先行**：每一次硬件替换必须与未修改模型的 CPU Golden Reference 对齐。

### 1.3 第一版非目标

- 通用神经网络编译器、自动图分区或通用 Custom Execution Provider；
- 同时支持多种 ASR 模型、动态量化方案或复杂运行时指令集；
- 整个 Zipformer 网络一次性完整下沉 PL；
- 一开始要求所有 ONNX Runtime 中间 Tensor 都由 DMA Memory Pool 分配；
- 未经实测即承诺实时识别（RTF ≤ 1）或固定加速倍数。

## 2. 硬件平台

| 项目 | 硬件规格 / 设计约束 |
|---|---|
| 开发板 | 正点原子「领航者」ZYNQ-7020 |
| SoC | XC7Z020CLG400-2 |
| PS | 双核 ARM Cortex-A9；Linux SMP；每核 NEON |
| PL | 约 53,200 LUT、220 DSP48E1、约 4.9 Mbit BRAM |
| 外部内存 | 1 GB DDR3，PS 和 PL 通过 Zynq 内存互联访问 |
| 非易失存储 | 8 GB eMMC、32 MB QSPI、可使用 SD 卡 |
| 音频芯片 | ES8388，板载 MIC、Line-in、耳机/喇叭输出 |
| 音频接口 | PL I²S + 配置 I²C（手册给出 7-bit 地址 `0x10`） |
| 数据/控制互联 | PS GP AXI 控制；PS HP AXI 供 PL DMA 访问 DDR |

来源：用户提供的《领航者 ZYNQ 之 FPGA 开发指南 V3.4》，第 73–74、107、128–129、1190–1199 页以及第 45 章（1189–1228 页）。

**硬件注意事项：** 手册中的 I²S 时钟方向、顶层信号声明和实际引脚约束应以最终板卡原理图、XDC 和例程核对为准；不要仅凭一处文字决定时钟主从模式。板载 MIC 连接 ADC 输入通道，原音频环回例程重点演示 Line-in，必须确认 MIC 输入选择及增益配置。

## 3. 模型与 Benchmark

### 3.1 基线模型

- **当前首选**：`sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01`；中文、流式、CTC、INT8 ONNX，模型文件约 26 MB。
- **备用基线**：更小的 Zipformer Transducer/CTC 模型；如目标改为多语言，可重新评估 Whisper Tiny。
- **不作为第一版目标**：Qwen3-ASR-0.6B；其量化权重及实际运行内存对本板 1 GB DDR 压力较大。

模型来源：

- https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01
- https://github.com/k2-fsa/sherpa-onnx
- https://k2-fsa.github.io/sherpa/onnx/pretrained_models/online-ctc/zipformer-ctc-models.html

### 3.2 必须完成的模型分析

正式确定 PL 计算格式前，需在 PC 上导出并记录：

- 精确 ONNX 版本、输入输出名称、形状、数据类型、动态维度和 Streaming State；
- ONNX 节点分布及算子耗时、GEMM/Conv 尺寸、MAC 数量、权重布局；
- INT8 图的真实算子表达（如 Q/DQ、MatMulInteger、QLinearMatMul 或融合节点）；
- Scale、Zero-point、Bias、饱和和舍入规则；
- 原生模型与改图后模型的逐层数值、完整文本及 CER 一致性。

**禁止假设**“INT8 ONNX 文件”一定直接包含可与硬件 INT8 GEMM 一一对应的节点。

### 3.3 评测基线

- 标准集：AISHELL-1 Test；扩展集：WenetSpeech Test_Net / Test_Meeting；
- 实测集：开发板 MIC 近场、远场、噪声等场景的录音；
- 精度：CER（相同文本标准化规则）；
- 性能：端到端延迟、逐 Chunk 延迟、RTF、CPU 利用率、内存峰值；
- 比较对象：PC Reference、板卡 ARM-only、板卡 ARM+PL。

**待验证**：上述特定 2025-04-01 INT8 模型的实际 CER、Cortex-A9 RTF 及峰值 RSS。不能以其他 Zipformer Small 的公开 CER 直接替代。

## 4. 总体架构

```mermaid
flowchart TD
    MIC["板载 MIC"] --> ES8388["ES8388 ADC / I²S"]
    ES8388 --> I2S["PL: I²S RX"]
    I2S --> AFIFO["Async FIFO / AXIS"]
    AFIFO --> ADMA["Audio AXI DMA"]
    ADMA <--> DDR[("PS DDR3 · Shared Physical Memory")]

    subgraph PS["PS: Linux · 2× Cortex-A9"]
      AW["Audio Worker: PCM / Resample / Fbank"]
      APP["sherpa-onnx Streaming ASR"]
      ORT["ONNX Runtime CPU EP"]
      COP["Fixed PL Custom Operator"]
      HAL["PL HAL / Linux DMA Driver"]
      AW --> APP --> ORT
      ORT --> COP --> HAL
      ORT --> CTC["CTC Decode / Text Output"]
    end

    DDR <--> AW
    DDR <--> ORT

    subgraph PL["PL: Fixed-function accelerator"]
      CTRL["AXI4-Lite Control Registers"]
      FSM["Fixed Block / Tile FSM"]
      TDMA["AXI DMA: MM2S + S2MM"]
      BRAM["BRAM Scratchpad / FIFO"]
      MAC["INT8 GEMM; later Conv / Requant"]
      CTRL --> FSM --> TDMA
      TDMA <--> BRAM <--> MAC
    end

    HAL -->|"PS M_AXI_GP → PL AXI4-Lite"| CTRL
    TDMA <--> |"AXI4 MM via PS S_AXI_HP"| DDR
    CTRL -.->|"IRQ / completion"| HAL
```

### 4.1 PS 职责

- Linux SMP、音频前处理、流式 ASR 应用；
- ONNX Runtime 图执行与未迁移算子的 CPU 运算；
- 固定 Custom Operator 对应的 PL 加速调用；
- 模型加载、Streaming State、CTC 解码及结果输出；
- DMA Buffer 生命周期、驱动控制、错误处理与性能采样。

### 4.2 PL 职责

- 厂商 ES8388 I²S 接收逻辑、Audio FIFO/DMA 接口；
- 预选 INT8 GEMM（第一步）、卷积或相邻算子融合（后续）；
- DMA Stream Input/Output、BRAM Tile Buffer、固定 FSM；
- AXI4-Lite 寄存器、状态与中断。

### 4.3 互联约定

| 通路 | 协议 | 说明 |
|---|---|---|
| PS 控制 PL | AXI4-Lite，经 PS GP 口 | 配置/启动/查询/状态 |
| PL DMA 访问 DDR | AXI4 Memory-Mapped，经 PS HP 口 | DMA MM2S/S2MM 的外存访问 |
| DMA 与计算 IP | AXI4-Stream | 吞吐 Tensor 数据，valid/ready/TLAST |
| PL 内部缓冲 | Native BRAM + FIFO | Tile 级局部存储 |
| PL 内部控制 | AXI4-Lite 或局部寄存器/握手 | 第一版不额外引入内部总线 |
| AHB-Lite | 可选、暂不采用 | 仅未来出现明确控制互联需求时考虑 |

**关键事实**：AXI4-Stream 不直接连接 DDR；需要 AXI DMA 将 Memory-Mapped AXI 和 Stream 互相转换。

## 5. PS 软件架构与开源复用

### 5.1 软件技术栈

| 模块 | 优先方案 | 自研范围 |
|---|---|---|
| 系统 | ARM32 Embedded Linux | BSP、Device Tree、构建与调试 |
| ASR / Fbank / CTC | sherpa-onnx | 模型配置、音频对接 |
| 计算图 / CPU 计算 | ONNX Runtime CPU EP | Custom Op 注册及配置 |
| PL 计算入口 | ONNX Runtime Custom Operator | 固定 Kernel 包装 |
| DMA / 内存 | Linux DMA API、AMD/Xilinx DMA Proxy 参考 | 适配实际硬件的驱动/HAL |
| FPGA DMA/互联 | AMD Vivado AXI DMA/AXI IP | IP 集成、寄存器连接 |
| 音频 PL | 正点原子第 45 章例程 | MIC 选择、AXIS/DMA 对接 |

参考：

- https://github.com/microsoft/onnxruntime
- https://onnxruntime.ai/docs/reference/operators/add-custom-op.html
- https://github.com/k2-fsa/sherpa-onnx
- https://github.com/Xilinx-Wiki-Projects/software-prototypes/tree/master/linux-user-space-dma

### 5.2 离线 Graph Preparation（PC 执行一次）

1. 读取固定版本的 Zipformer INT8 ONNX；
2. 从 Profiling、形状、量化格式中**人工选定**适合 PL 的节点/连续子图；
3. 生成自定义 ONNX 节点（示例：`com.asr_accel::PlMatMul`）及对应图输入输出；
4. 预处理硬件所需的权重排列、量化 Scale/Zero-point、Tile 元数据；
5. 导出固定部署模型，保留**未经改写的原模型**供 CPU-only 对比；
6. 对照 Golden Reference 验证改图后完整推理正确性。

**第一版先替换一个明确的 GEMM/MatMul 节点**。只有确保边界数据类型、量化语义、DMA 时延和数值对齐后，才扩大为多个算子的 `PL_Block`。

### 5.3 在线 Runtime（目标极简）

```text
ASR Application
  └─ sherpa-onnx
      └─ ONNX Runtime Session
          ├─ 原生 CPU EP 算子
          └─ Custom Op: PlMatMul / PlBlock
              └─ PL HAL
                  ├─ map / acquire DMA buffer
                  ├─ copy/stage input & weight tiles (V1)
                  ├─ submit fixed job / DMA
                  ├─ wait completion (IRQ, no busy-spin)
                  ├─ acquire result and check status
                  └─ copy result into ORT tensor (V1)
```

Custom Operator 是**固定离线分区入口**，不是运行时动态 Operator Dispatcher。CPU-only 回退可使用保留的原始 ONNX 模型，不需要 V1 在 Custom Op 内增加复杂的动态后备执行器。

**集成风险**：sherpa-onnx 的 ONNX Session 创建代码可能需要增加 Custom Op Library 注册；ARM32 下 ONNX Runtime 与自定义算子使用的版本、ABI 和构建选项必须匹配。第一阶段验证这一点，而不是假定预编译程序能直接加载自定义 IP 后端。

### 5.4 Runtime / HAL 最小 API（接口草案）

```cpp
struct TensorHandle;  // 驱动分配/导出的 buffer 句柄；非直接物理地址
struct PlJob {
    uint32_t block_id;
    TensorHandle* input;
    TensorHandle* weight;
    TensorHandle* output;
    uint32_t shape_id;  // 静态 shape / tile 表索引
};

int pl_submit(const PlJob& job);
int pl_wait(uint32_t timeout_ms);
```

最终 `ioctl`、内核数据结构和 AXI-Lite 寄存器定义需在独立接口规格中冻结。DMA 地址始终由驱动使用 Linux DMA API 获取，不把用户虚拟地址当作设备地址。

## 6. 共享 DDR 与 Linux Cache 一致性

### 6.1 共享物理内存不等于自动 Zero-Copy

- PS 和 PL 共享**同一物理 DDR**；
- Linux 普通 `malloc`/ORT Tensor 内存**不能直接认为**可用于 PL DMA；
- 需要由内核驱动负责 DMA Buffer 的分配、映射、设备地址、缓存可见性与任务完成；
- V1 允许 ORT 内部 Tensor 与 DMA Buffer 之间发生额外内存复制，以确保低风险实现；
- V2 再研究外部 Tensor Buffer、Custom Allocator / I/O Binding 与融合子图减少复制。

### 6.2 V1：DMA-coherent Pool

建议起始测试一块**约 32–64 MiB**的 DMA-capable Buffer 池（具体以 Linux 可用内存和算子工作集实测调整，而非固定预留）。

- 内核：`dma_alloc_coherent()` 获取 CPU 地址和设备 `dma_addr_t`；
- 用户态：驱动通过 `dma_mmap_coherent()` 映射 Buffer；
- 应用：以 Handle/Offset 操作共享 Buffer；
- 驱动：提交 DMA、协调输入输出 Buffer 的生命周期、IRQ/等待和错误状态；
- 普通模型权重可保存在正常 DDR，按 Tile 拷入 DMA Buffer；并非全部权重都要常驻 Coherent Pool。

在 Zynq-7000 HP 非硬件一致性路径上，Coherent 分配保证正确性通常依赖适当缓存属性，因此**CPU 访问可能慢**。使用 API 不等于存在自动硬件缓存一致性。

### 6.3 V2：可缓存 Streaming DMA

如果需要 CPU 高速访问共享 Tensor，可使用受内核管理的 Streaming DMA Mapping，针对访问权切换调用：

- CPU 写完交给设备前：`dma_sync_single_for_device()`；
- 设备写完交给 CPU 前：`dma_sync_single_for_cpu()`；
- 确保正确的 DMA 方向、映射生命周期、缓存行约束和设备完成同步。

其功能目标相当于在 Standalone 进行 DCache Flush/Invalidate，但**不能**从 Linux 用户态对任意 `malloc` 指针直接照搬 `Xil_DCacheFlushRange` / `Xil_DCacheInvalidateRange`，也不应靠 `/dev/mem` 直接操作普通 DDR。

### 6.4 Buffer 状态机

```text
FREE → CPU_PREPARING → READY_FOR_DEVICE → DMA_IN_FLIGHT
     → DEVICE_COMPLETE → CPU_CONSUMING → FREE
```

PL→PL 连续子图可跳过 CPU_CONSUMING，但仍须建立前后 DMA/计算任务的完成顺序和 Buffer 独占/复用规则。**Zero-Copy 表示减少 CPU 内存复制，不表示消除 DDR↔BRAM 的物理搬运。**

## 7. PL 加速器与固定控制流

### 7.1 目标与演进

- V1：单个真实模型算子的 INT8 GEMM；
- V2：加上 Requantization / Bias，必要时支持 Conv；
- V3：将连续算子融合成 `PL_Block`，提升 BRAM 复用，减少 DDR 往返和 PS 提交开销。

候选：100 MHz 起步，4×4 或 8×8 MAC 阵列作为**综合探索点**，不是已承诺的时钟与资源结果。依据 Zynq-7020 220 DSP、BRAM 容量、吞吐和实际矩阵维度调整。

### 7.2 固定执行模板

```text
IDLE → LOAD_INPUT → LOAD_WEIGHT_TILE → COMPUTE
     → [BIAS/REQUANT] → STORE_OUTPUT → MORE_TILES?
     → DONE / IRQ
```

固定：算子类型、Tile 规则、预处理权重格式、Block 执行顺序。动态：当前 Buffer 设备地址、Chunk 内容、必要 Shape/Tile ID、Streaming State 和任务状态。

### 7.3 驱动/寄存器接口设计要点

- Control/Status：`start`, `busy`, `done`, `error`, `irq_enable`；
- Buffer：输入/权重/输出 DMA 地址（由驱动提供，不暴露原始物理地址给应用）；
- 配置：`block_id`, `shape_id` 或固定尺寸参数、传输字节数；
- 安全性：地址合法性、Buffer 长度与对齐检查、超时复位和错误计数；
- 时序：确定 DMA MM2S、S2MM 和计算 FSM 的提交、背压、TLAST、完成先后顺序。

**注意**：AXI DMA 的数据通路和 PL 内核的控制启动并非天然同一个事务；必须明确两者之间的握手/完成协议。

## 8. 双核 Cortex-A9 与并行策略

- Linux 使用 SMP 调度，不为 Audio Worker 固定独占一个 Core；
- 应用级至少两条主执行路径：`Audio Worker`（接收/重采样/Fbank）和 `Inference Worker`（ORT/PL/CTC）；
- ORT 首轮测试 `intra_op_num_threads = 1` 与 `2`；`inter_op_num_threads = 1`，`ORT_SEQUENTIAL`；
- DMA 等待采用中断驱动的阻塞等待，不进行高频轮询空转；
- 尝试重叠 Chunk N+1 的音频准备与 Chunk N 的 PL 计算；
- 单流 Zipformer 的 Encoder Streaming State 存在依赖，不能假设相邻两个 Chunk 的 Encoder 可以完全并行；
- 暂不引入 CPU Affinity 或复杂线程池，只有实测后才考虑。

需记录：`top -H`/`htop` 的核心占用、ORT Profiling、Audio Queue 深度、DMA 等待时间、PL Compute 时间和端到端 RTF。

## 9. 音频子系统

### 9.1 初始方案

```text
板载 MIC → ES8388 ADC → I²S RX（厂商 RTL）
       → Async FIFO → AXI4-Stream → Audio DMA → DDR PCM Ring
       → PS Resample(48 kHz → 16 kHz) → sherpa-onnx Fbank
       → Zipformer Streaming Inference → CTC Text
```

- 复用正点原子第 45 章（音频环回）中的 ES8388 初始化、I²S Receive、时钟及约束；
- 优先沿用厂家 48 kHz 配置，在 PS 重采样至 ASR 的 16 kHz；
- 配置 MIC 对应 ADC Input Channel / Gain；
- 验证样本符号、位宽、左右通道、端序、声道合并和 I²S 位对齐；
- 先从 WAV 回放验证输入质量，再集成 ASR。

### 9.2 验收

持续采集不丢样、无严重削顶/溢出、无 I²S 采样错位；能将板载麦克风 PCM 导出成可正确播放的 WAV，且与 PC Reference 的 16 kHz Fbank 输入一致。

## 10. 测试与性能评估

### 10.1 正确性

- 原模型 PC 与 ARM32 CPU-only 文本一致性/CER；
- 单算子 CPU Golden Vector 与 PL INT8 Output 的逐元素误差（含饱和/舍入）；
- ORT Custom Operator 的输入/输出类型、Shape、量化和 Tensor 生命周期；
- DMA Loopback 一致性、各尺寸与对齐、超时、重复启停；
- 音频环路录音质量、Chunk 边界、FIFO 满/空及 CDC；
- 启用 PL 后端前后，完整识别结果和 CER 不应出现未解释的退化。

### 10.2 性能

| 指标 | 定义 / 用途 |
|---|---|
| RTF | `ASR 处理耗时 / 音频时长`（<1 表示快于实时） |
| Chunk latency | 单个流式 Chunk 提交到结果就绪的时间 |
| Per-op latency | CPU 同型算子 vs PL 全链路（含 DMA/同步） |
| Effective speedup | CPU-only 完整识别耗时 / PS+PL 完整识别耗时 |
| CPU utilization | 每核占用、线程阻塞及 oversubscription |
| DMA/DDR | 传输吞吐、启动开销、数据总流量 |
| RAM footprint | Linux RSS / DMA Pool / 最大 Streaming State |
| FPGA resource | LUT、FF、BRAM、DSP、Fmax、功耗（若可测） |

判断是否迁 PL 应考虑：

`T_PL_total = T_buffer_copy + T_DMA_in + T_compute + T_DMA_out + T_sync + T_dispatch`

而非仅比较 MAC 阵列核心计算周期。固定子图融合的价值在于减少上述额外开销。

## 11. 开发里程碑与验收门槛

| 阶段 | 主要产出 | 通过条件 |
|---|---|---|
| M0 模型可行性 | PC Golden、ONNX 节点分析、ARM32 交叉编译 PoC | 确定量化语义、形状和可加速节点；ARM32 运行时可用 |
| M1 音频采集 | ES8388 MIC → DDR → WAV | 稳定采集、正确格式、无丢样 |
| M2 PS-only 推理 | sherpa-onnx + ORT + 双核 Profiling | 正确识别、可测 CER/RTF/RSS |
| M3 DMA Shared Pool | Linux DMA Driver/HAL、DDR↔PL Loopback | 共享映射、缓存正确性、异常恢复通过 |
| M4 PL 单算子 | INT8 GEMM + RTL/Synth/Board Tests | 对齐 CPU Golden；测得真实总耗时和资源 |
| M5 Custom Op 混合执行 | 离线改图、注册 PL Kernel、端到端 ASR | CPU/PL 结果一致，无 buffer race |
| M6 端到端优化 | Buffer 复用、双缓冲、子图融合、并行 | 实测性能收益与稳态 RTF，完整报告 |

每个阶段保留可独立运行的测试工程与可复现脚本；失败时可回退到上一基线，不互相阻塞。

## 12. 风险与开放问题

| 风险/待定事项 | 应对措施 |
|---|---|
| 目标 INT8 模型的公开 CER 不完整 | 在 AISHELL-1 上独立评测，并建立板载 MIC 测试集 |
| ONNX ARM32 的版本/NEON/Custom Op ABI | M0 先做最小 Custom Op Registration PoC，固定编译器/ORT 版本 |
| sherpa-onnx 封装不暴露 Custom Op 注册 | 在 Session 创建处做最小补丁，避免重写 ASR 核心 |
| 模型导出算子和预想的 INT8 MAC 数据类型不一致 | 先核对 Q/DQ 和量化语义，再设计硬件格式 |
| 1 GB DDR 的可用空间和 DMA 连续内存不足 | 启动时记录 `/proc/meminfo`，控制 DMA Pool、Tile 大小和权重加载 |
| HP DMA 与 A9 Cache 不一致 | V1 使用 coherent Buffer，后续通过 Linux DMA API 明确同步 |
| PL 加速被 DMA/拷贝/IRQ 开销抵消 | 实测加速路径，逐步扩大 PL Block 与双缓冲 |
| 音频 MIC 配置、时钟方向和约束误配 | 核对 ES8388 手册、第 45 章完整 RTL、板卡原理图/XDC |
| 双核共享内存带宽、线程过多 | ORT intra-op 1/2 对比，保持简单流水线 |
| 现有开源代码适配许可与版本变动 | 固定 Commit/Release，保留 LICENSE、补丁和来源记录 |

## 13. 建议的仓库目录组织

```text
ASR_Accelerator/
├── README.md
├── docs/
│   ├── OVERALL_DESIGN.md          # 本文：总体架构基线
│   ├── MODEL_ANALYSIS.md          # 后续：ONNX 图、算子、形状、量化
│   ├── PS_PL_INTERFACE.md         # 后续：DMA Buffer、控制寄存器、时序
│   ├── MEMORY_PLAN.md             # 后续：Linux/CMA/共享 Pool 预算
│   └── VERIFICATION_PLAN.md       # 后续：Golden、RTL、板级验证
├── model/                         # 模型下载/转换脚本（不提交大权重）
├── scripts/                       # 构建、测评、图转换工具
├── ps/
│   ├── app/                       # ASR Application / Audio Worker
│   ├── ort_custom_op/             # 固定 ONNX Custom Op
│   ├── pl_hal/                    # 提交、等待与 Buffer API
│   └── driver/                    # Linux Kernel / DMA Driver
├── pl/
│   ├── rtl/                       # GEMM/Conv、FIFO、控制 FSM
│   ├── bd/                        # Vivado Block Design / Tcl
│   ├── constraints/               # 板卡 XDC
│   └── tb/                        # RTL 验证
├── tests/
│   ├── golden/                     # 逐层数值基准（可生成）
│   ├── ps_only/
│   ├── dma/
│   └── end_to_end/
└── third_party/                   # 第三方依赖清单/补丁，不盲目复制源码
```

目录只是目标布局；**本文件本身不表示以上目录或代码已经创建**。

## 14. 主要参考资料

1. 正点原子《领航者 ZYNQ 之 FPGA 开发指南 V3.4》：第 4/5 章、45 章；用户已提供原 PDF。
2. Zipformer INT8 模型：https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01
3. sherpa-onnx：https://github.com/k2-fsa/sherpa-onnx
4. ONNX Runtime：https://github.com/microsoft/onnxruntime
5. ONNX Runtime Custom Operator：https://onnxruntime.ai/docs/reference/operators/add-custom-op.html
6. ONNX Runtime 构建裁剪：https://onnxruntime.ai/docs/build/custom.html
7. AMD/Xilinx Linux User Space DMA：https://github.com/Xilinx-Wiki-Projects/software-prototypes/tree/master/linux-user-space-dma
8. Linux DMA API：https://docs.kernel.org/core-api/dma-api.html
9. AISHELL-1：https://www.openslr.org/33/
10. WenetSpeech：https://github.com/wenet-e2e/WenetSpeech

---

## 15. 决策记录

| 决策 | 当前结论 | 重新评估触发条件 |
|---|---|---|
| 模型 | Zipformer Small CTC INT8（2025-04-01）为首选 | CER、RTF 或 ARM32 内存不满足需求 |
| Runtime | sherpa-onnx + ONNX Runtime CPU EP | ARM32 适配不可行或成本过高 |
| 加速接入 | 离线改图 + 固定 Custom Operator | 单算子过多、跨节点复制瓶颈严重 |
| PL 通路 | AXI DMA / AXI4-Stream + AXI4-Lite | 产生明确的互联性能瓶颈 |
| 共享内存 | V1 coherent DMA Buffer，V2 研究可缓存/Zero-Copy | CPU 访问带宽或复制开销过高 |
| CPU 并行 | Audio/Inference 双 Worker；ORT intra-op 1 vs 2 实测 | Profiling 证明线程/资源竞争问题 |
| 内部 AHB | 暂不使用 | 需要多个可重用 AHB-Lite 从模块 |
| 控制架构 | 固定 Block ID + FSM + Tile 规则 | 模型版本变化或动态形状需求显著增加 |

**文档维护原则**：未来每次更改模型、Cache 策略、PS/PL 分工或 DMA ABI，更新版本号、决策记录和相应的验证证据。先验证，再把“候选”标记成“已确定”。

---

## 16. v0.2 文档体系补充（2026-11-15）

> 本节为本轮新增说明；第 1–15 节原总体设计完整保留，根目录原文件未修改。当前文档集处于整体设计 Specification 阶段，不表示模型分析、ARM32 构建、RTL 实现或板级测试已经完成。

### 16.1 文档入口与优先级

本次检查发现总体设计实际位于项目根目录，原先没有 `docs/`。现将其完整保留于本文并追加导航；后续开发以本 `docs/` 文档体系维护，总体设计仍描述系统方向，公共接口负责跨模块合同，模块规格描述各自职责，测试和 ADR 记录验收与未决项。

| 文档 | 用途 |
|---|---|
| [00_INTERFACE_CONTRACT](spec/00_INTERFACE_CONTRACT.md) | 音频/Tensor/Buffer、固定 work、联合完成、错误与时钟复位合同 |
| [01_AUDIO_CAPTURE](spec/01_AUDIO_CAPTURE.md) | ES8388、I²S、PCM、异步 FIFO、采集连续性 |
| [02_AUDIO_PREPROCESSING](spec/02_AUDIO_PREPROCESSING.md) | 归一化、流式重采样、特征配置与有界队列 |
| [03_MODEL_PREPARATION](spec/03_MODEL_PREPARATION.md) | 真实模型分析、离线改图、布局/量化、静态工作表与 Golden |
| [04_ASR_RUNTIME](spec/04_ASR_RUNTIME.md) | ARM32、sherpa/ORT、Custom Op、状态和双核线程 |
| [05_SHARED_MEMORY_DMA](spec/05_SHARED_MEMORY_DMA.md) | DMA 内存、驱动/HAL、生命周期、提交及恢复 |
| [06_ACCELERATOR_CONTROL](spec/06_ACCELERATOR_CONTROL.md) | AXI-Lite 寄存器草案、本地控制、完成/IRQ/abort |
| [07_DATAFLOW_BUFFER](spec/07_DATAFLOW_BUFFER.md) | AXIS、packet、BRAM、固定分片与握手 |
| [08_COMPUTE_ENGINE](spec/08_COMPUTE_ENGINE.md) | INT8 GEMM 语义、位宽、量化及计算接口 |
| [TEST_PLAN](verification/TEST_PLAN.md) | 需求追踪、测试矩阵、Golden、阶段门槛 |
| [PERFORMANCE_BENCHMARK](verification/PERFORMANCE_BENCHMARK.md) | RTF/延迟/全路径收益/内存/资源/精度测量口径 |
| [ARCHITECTURE_DECISIONS](decisions/ARCHITECTURE_DECISIONS.md) | 已确认架构、本轮设计约定、TBD 登记与变更记录 |

原第 13 节为历史建议目录；本次已创建的文档以以上链接为准，MODEL_ANALYSIS、PS_PL_INTERFACE 等建议名称不表示现存文件。后续模型分析产物由 M3 的交付定义承担，避免重复维护两套接口规范。

### 16.2 本轮细化对历史草案的澄清

1. V1 DMA 编程权归 M5 Linux 驱动；M6 仅管理本地工作流。原图中的 FSM→DMA 表示流程协调，不代表 PL FSM 自主写 DMA 寄存器。DDR 地址写入 DMA 控制器，不重复放入 M6 寄存器。
2. M2 负责前处理语义与验证，V1 Fbank 由 M4 的 Inference Worker 在 sherpa 内执行；Audio Worker 负责采集消费与重采样。同一 stream 单一线程拥有，不重复计算 Fbank。
3. V1 逻辑任务串行执行固定 work 表；每 work 完成一个输出 Tile 的完整 K 归约，单次输入/输出 packet。格式、Tile 和真实算子选择仍需模型分析，不等同于已冻结 RTL。
4. 原文约 26 MB 模型大小、32–64 MiB DMA pool、100 MHz、4×4/8×8 MAC 均保留为历史描述/探索点，不是本项目已确认值。模型实际文件/shape/量化、内存容量、频率、资源、CER、RTF、加速比及实测延迟统一为 TBD，见 ADR 登记表。
5. 采集 48 kHz → ASR 16 kHz 是既有初始方向；有效位宽、MIC 通道、时钟主从、真实模型特征/chunk 参数必须核对，不能推断。新 PCM 容器和寄存器偏移是设计约定，非板卡实测事实。
6. 原文最小 C++ API 为职责示意；正式实现还需版本、多个 Tensor、Buffer ownership、联合完成、取消与错误恢复，最终 UAPI/数值编码待冻结。

### 16.3 开发与验收顺序

先完成真实模型及 ARM32 可行性（G0），音频/CPU 基线（G1），再验证 DMA 合同（G2）；真实数据格式冻结后推进单算子与 PL（G3），随后完整混合模型（G4），最后形成性能结论（G5）。G0 未关闭时可以开发通用协议原型，但不能宣称已支持该模型的具体量化算子。

文档中的 MUST/必须是待实现要求，TBD 是未完成证据，寄存器和 packet 草案是待联合冻结的设计选择。不能将规格编写、公开产品参数或合成示例当作系统已通过验收。更改方案时同步公共接口、模块、ADR、测试与部署版本。

## 17. 开发执行计划（2026-11-15）

[AGENT_DEVELOPMENT_PLAN v0.2](AGENT_DEVELOPMENT_PLAN.md) 将现有 M1–M8 规格拆成 P0–P7 工作包下的具体任务，定义任务依赖、交付物、G0–G5 门槛、测试/TBD 责任、接口冻结及协作规则。它用于组织实现，不替代公共接口或模块 Specification。

当前计划状态为 Planning / 待执行；下一开发任务为 P0-001 工程与环境审计。文档计划已完善不表示工具链、模型、驱动、RTL 或板级测试已经完成。

## 18. Specification v0.2：时序与逻辑行为（2026-11-15）

九份接口/模块规格新增了边沿约定、状态转移表、请求/响应握手、事件优先级、字节/分片索引、线程事件伪代码及错误回收路径。具体行为以各规格新增章节为准：M6/M7/M8 采用统一逻辑通道，M5 明确等待与执行期限、联合完成和恢复，M1/M2/M4 明确采样、epoch、EOF/RESET 与唯一流所有者。

[行为审查记录](verification/SPEC_REVIEW.md) 汇总已收敛的歧义和仍需关闭的参数门槛；[测试计划](verification/TEST_PLAN.md) 新增九项行为用例；[开发计划 v0.3](AGENT_DEVELOPMENT_PLAN.md) 已分派这些用例。参数与实测数据仍保留 TBD，本次文档细化不代表模型/RTL/板测通过。

## 19. Specification v0.3：可实现子模块与指标（2026-11-15）

[子模块实现入口](spec/implementation/00_IMPLEMENTATION_INDEX.md) 将 M1～M8 分解为 53 个实现单元，八份实现文档列出源码目标、API/端口、内部存储/FSM、操作顺序和 F/D/M 指标。首版明确 M5 内核工作表执行/结果组装、M7 单缓冲串行供数、M8 输出折叠与 K 顺序累加；依真实模型确定 Tile/并行度/位宽，不预设实测性能。

[开发计划 v0.4](AGENT_DEVELOPMENT_PLAN.md) 把 S ID 分配回原 33 个任务；[测试计划](verification/TEST_PLAN.md) 建立逐子模块追踪；[性能计划](verification/PERFORMANCE_BENCHMARK.md) 增加计数和资源账本；ADR-020～022 记录本次实现选择及容量/性能再评估条件。原始总体设计完整保留，未新增模型、源码、bitstream 或板测结果。

## 20. Specification 审查精修（2026-11-15）

现有公共合同与M1～M8原位升级v0.4，子模块实现参考升级v0.2；保留八模块、53个S单元及原总体设计。统一类型化requirement并保留旧别名，补充ownership/期限、参数快照、ORT工作线程和空输入/重启边界；配置区分Fixed、Proposed和TBD。

新交付为[规范模板](spec/SPEC_TEMPLATE.md)、[需求追踪](verification/REQUIREMENTS_TRACEABILITY.md)及[审查报告](verification/SPEC_REVIEW_REPORT.md)。它们分别用于未来文档、Requirement→Implementation→Test与Gap/就绪结论，不是另一套模块Spec。[开发计划v0.5](AGENT_DEVELOPMENT_PLAN.md)和测试/ADR已同步。实际模型、ARM32、DMA/provider、RTL/板测证据仍待相关任务取得。

## 21. 开发目录骨架（2026-11-15）

[项目结构与开发位置](PROJECT_STRUCTURE.md) 将既有 53 个子模块映射到已经建立的 PS/PL、模型准备、测试与集成目录，并区分源码/配置、构建工作区、发布包与运行证据。[项目入口](../README.md)和[开发约定](../AGENTS.md)提供后续任务的阅读和文件归属规则；[开发计划 v0.6](AGENT_DEVELOPMENT_PLAN.md)已同步实际目录状态。

本轮保留原总体设计、规格与已有工作文件，没有迁移或删除既有内容。只完成目录组织及相关导航，源码和真实参数尚未实现；P0-002 整项及模型/硬件 Gate 仍按各自证据验收。

## 22. PS 应用服务与外部总结扩展（2026-11-26；2026-11-27 串口优先）

**当前原型路线：** [M9 串口上位机](spec/09A_PS_SERIAL_PROTOTYPE.md)，复用 PS Linux UART 与现有转录 JSONL；先完成单板/单 PC 的文本显示和总结，再加入独占串口后的有限会话控制。保留 M4/M5 所有权及安全收尾，省略网络服务器、板端数据库、持久补传和多客户端。以下网口方案保留为后续扩展，相关“首版”仅指网络 profile。

按新增用户需求，在现有ASR执行层上方增加[M9应用服务](spec/09_PS_APPLICATION_SERVICE.md)。PS Linux用户态提供会话控制、HTTP/WebSocket、转录事件与有界持久记录；经现有网口与PC/另一块Zynq通信。外部接收服务先保存文本并确认，再异步调用总结模型，向上位机展示字幕与总结。

首版是有限会话：实时partial展示、健康EOF后final、外部总结。连续分段、其他物理端口和下一块板的模型部署另行扩展。应用控制不得绕过M4流所有权或M5停写/清理证据，真实MIC按已验证有限窗口停止策略声明能力。M9 v0.1含30条规范要求、8个实施单元、15项测试执行合同和P8-001～008计划；规格交付不改变原G0～G5、运行结果或性能状态。

## 23. 中文 TTS 与半双工交互扩展（2026-11-27）

保持现有 Zipformer 及固定 ASR 子图架构，在 PS C/C++ 的 sherpa-onnx / ORT 上增加单一中文 VITS TTS。模型候选为 AISHELL3 low 与 Piper huayan x_low；经来源/PC/ARM32 对照后固定一个。M9 串行授予 ASR/TTS 推理执行权，播放期间不开新采集。优先验证两会话驻留，内存不足才评估单驻留加载策略；每轮 ASR stream 与模型 session 的生命周期分开。

新增 [M10](spec/10_TTS_RUNTIME.md) 负责文本到拥有的 native mono f32 PCM，[M11](spec/11_AUDIO_PLAYBACK.md) 负责重采样、格式、播放队列和 PL FIFO/I²S TX，经 M5 的音频 MM2S 到 ES8388 DAC。模型权重与 ORT 中间张量在普通内存，只有实际 TX 数据进入 M5 管理的有界 coherent 缓冲。共享 Codec/时钟由原 audio profile owner 管理。

[模式控制](spec/09B_SPEECH_MODE_CONTROL.md) 继承有限窗口自然 EOF；有 final 仍需等待资源安全。恢复 ASR 要同时具有模型退出与输出静默证明，DMA callback 不等于声学播完。串口使用显式 voice_serial_v2，受理与完成分开，取消不堵在满音频队列后。首个闭环以固定联合镜像运行，逐轮不切 bitstream/overlay。

[TTS 增量计划](TTS_DEVELOPMENT_PLAN.md) 分派 P9-T01～T08，先来源/PC 与播放合同，再 ARM32、固定 WAV 播放、模式控制、串口与真实闭环；TTS-G0～G4 独立于原 G0～G5。全部新增运行测试 NOT_RUN，所有实际模型 hash、目标性能、DMA/provider/板级参数、阈值均由相应任务取证后冻结。
