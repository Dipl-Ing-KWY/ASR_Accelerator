# ASR Accelerator

面向领航者 Zynq-7020（XC7Z020、1 GB DDR3、ES8388）的 FPGA 语音识别加速器。ARM32 Linux 在处理系统（PS）上运行 Sherpa-ONNX 和流式 Zipformer Small CTC INT8。可编程逻辑（PL）实现 I²S 采集和矩阵运算，PS 与 PL 通过 AXI DMA 交换数据。

- **软件基线**已验证 Windows x64 文件及流式推理，并在 ARM32 实板完成原模型和最小 Custom Op 会话验证。[推理复跑](#文件和流式推理) · [ARM32 烟测](reports/P1-003/20261122-arm32-board-smoke/summary.md)
- **采集与加速**已有 ES8388 ADC、AXI DMA 回环及脉动阵列的分项板测。当前优化以 16×16 INT8、100 MHz 为基准，以同精度完整 ASR 对比 CPU 为验收目标。[ADC 板测](reports/P2-001/20261121-es8388-adc-diagnostics/summary.md) · [v0.6 优化计划](docs/DEVELOPMENT_PLAN_V0.6.md)
- **使用入口**可在 PC 复跑原模型、音频前处理及 RTL 仿真，也可按板测指南在 XC7Z020 上复现相应验证。[PC 原模型](#复跑原模型-pc-基线) · [RTL 原型](#复跑-m8-pl-矩阵原型) · [板测指南](docs/verification/PL_BOARD_SMOKE.md)

[许可与署名](#许可与署名) · [贡献](#贡献)

## 从这里开始

1. 阅读[项目结构与开发位置](docs/PROJECT_STRUCTURE.md)，确定源码、测试、配置和报告的归属。
2. 阅读[总体设计](docs/OVERALL_DESIGN.md)、[公共接口](docs/spec/00_INTERFACE_CONTRACT.md)及对应的[子模块实现规格](docs/spec/implementation/00_IMPLEMENTATION_INDEX.md)。
3. 按[开发计划](docs/AGENT_DEVELOPMENT_PLAN.md)的任务依赖工作，以[测试计划](docs/verification/TEST_PLAN.md)和[需求追踪](docs/verification/REQUIREMENTS_TRACEABILITY.md)交接。
4. 开发约定见 [AGENTS.md](AGENTS.md)；未决模型、参数和板级证据见 [ADR / TBD](docs/decisions/ARCHITECTURE_DECISIONS.md)。
5. PS 上层应用优先推进串口原型。PC 串口工作台可在 Linux 串口调试和 ASR 控制（PTY）之间切换，并导入性能 Profile。实机 ASR 控制按 P8-S04 验证串口独占后启用。[串口操作指南](docs/verification/SERIAL_PROTOTYPE.md) · [M9 串口规格](docs/spec/09A_PS_SERIAL_PROTOTYPE.md) · [网口扩展规格](docs/spec/09_PS_APPLICATION_SERVICE.md)
6. 中文语音输出从 [TTS 增量开发计划](docs/TTS_DEVELOPMENT_PLAN.md)领取 P9-T01～T08：保留现有 ASR，按[半双工模式](docs/spec/09B_SPEECH_MODE_CONTROL.md)切换，PS 运行[小型 TTS](docs/spec/10_TTS_RUNTIME.md)，经[DMA / I²S TX](docs/spec/11_AUDIO_PLAYBACK.md)播放。独立 PS 中文合成、模型准备和 ARM32 测量见 [TTS 复跑指南](docs/verification/TTS_PS_RUNTIME.md)。实板播放与半双工闭环继续按 P9 验收。

7. 当前加速优化从 [v0.6 PL 自主访存、硬件矩阵重排与宽数据通路](docs/DEVELOPMENT_PLAN_V0.6.md) 领取 V06-00～08；基于 develop `23ec9b8`，固定 INT8/16×16/100 MHz M8，PS 提交 DDR 矩阵描述符，PL 自主读写、Tile/Banking 与结果重排，按有效带宽筛选 AXIS 宽度、数据时钟及 HP0+HP2。旧 [v0.5](docs/DEVELOPMENT_PLAN_V0.5.md) 和 [U0～U8](docs/ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md) 保留历史候选、证据及未验事项，不重复领取；新 profile 合同冻结前不得改变旧 DMA owner，候选不等于发布。

当前各活动开发任务采用 [FAST_DEV 精简验证](docs/DEVELOPMENT_PLAN_V0.5.md#31-当前验证模式fast_dev所有-v05-任务适用)：核心功能和性能筛选优先，完整测试矩阵留待用户单独安排的集中验证；开发完成不等于正式验收或 release。

8. 无开发板时按[云端开发指南](docs/CLOUD_DEVELOPMENT.md)配置 Codex Cloud，运行 Linux/ARM32 PS 检查、RTL 仿真与综合。

## 许可与署名

项目原创代码和文档采用 [Apache License 2.0](LICENSE)，允许商业与研究使用、修改及再分发。再分发时须附上许可证，保留适用的版权与 [NOTICE](NOTICE) 署名，并对改过的文件作显著标记。Linux 驱动、UAPI 头文件及其他明确标注的文件沿用各自条款。模型、数据集、样例录音及第三方依赖按各自的来源和许可使用。[许可范围](NOTICE) · [第三方来源](third_party/README.md) · [固定模型来源](configs/model_preparation/fixed_source.json)

论文、学位论文或研究报告使用本项目时，请在参考文献中引用仓库，并记录实验所用的 Git commit SHA。GitHub 的 **Cite this repository** 可导出引用。[CITATION.cff](CITATION.cff)

> Dipl-Ing-KWY (2026). *ASR Accelerator* [Software]. [GitHub](https://github.com/Dipl-Ing-KWY/ASR_Accelerator).

## 贡献

- 使用 [GitHub Issues](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues) 报告问题或讨论变更，附上 commit、工具版本、板卡配置与可复跑的证据。
- 在 `develop` 集成，从 `develop` 向 `main` 提交 Pull Request，写明变更范围、影响的模块或接口，以及已运行的验证结果。[开发约定](AGENTS.md) · [测试计划](docs/verification/TEST_PLAN.md)

## 目录入口

| 目录 | 用途 |
|---|---|
| `docs/` | 设计、开发计划、规格、测试与决策；目录总表见[开发位置](docs/PROJECT_STRUCTURE.md) |
| [ps/](ps/README.md) | ARM32 应用、Custom Op、HAL、Linux 驱动和公共头 |
| [pl/](pl/README.md) | RTL、Block Design、IP 配置、约束和仿真环境 |
| [model/](model/README.md) | 原始模型、改图产物、元数据和真实模型 Golden |
| [scripts/](scripts/README.md) | 模型准备、构建、验证和性能测量入口 |
| [tests/](tests/README.md) | 软件、驱动和系统测试，以及小型固定输入 |
| [configs/](configs/README.md) | 板卡身份、运行、工具链和验证配置 |
| [third_party/](third_party/README.md) | 外部依赖来源、许可证和补丁 |
| [reports/](reports/README.md) | 按 task/run 留存的验证证据 |
| [build/](build/README.md) / [artifacts/](artifacts/README.md) | 可再生成的构建工作区 / 经核验的交付包 |
| [work/](work/README.md) | 已有文档编辑记录和临时工作文件 |

根目录 `OVERALL_DESIGN.md` 是保留的历史原文；后续维护入口是 `docs/OVERALL_DESIGN.md`。源码文件名已规划在规格与目录总表中，尚未创建空实现。空目录中的 `.gitkeep` 仅用于将来保留目录结构。

## 复跑音频本机整链

在项目根目录运行下列命令。本机编译器需支持 C++11 线程，Vivado 的 `xvlog`、`xelab`、`xsim` 需在 `PATH` 中。

```powershell
python scripts/build/fetch_sherpa_resample.py
python scripts/verification/run_audio_preprocessing_tests.py
python scripts/verification/run_capture_frontend_bridge.py --cxx clang++
```

本工作区也可以将 `--cxx` 指向 `build/host/llvm-mingw-20260616/llvm-mingw-20260616-ucrt-x86_64/bin/clang++.exe`。每次整链运行创建独立的 `build/tests/audio_bridge_*` 目录。验收记录包括采集综合、前处理验证和实际从仿真导出的 PCM 数据。[采集和综合](reports/P2-002/20261118-capture-xpm/summary.md) · [前处理回归](reports/P2-003/20261118-preprocessing-host/summary.md) · [整链验收](reports/P2-004/20261118-host-bridge-final/summary.md)

首轮叶子验证入口仍为 `python scripts/verification/run_audio_leaf_tests.py`。[首轮音频验收](reports/P2-002/20261117-referee-audio/summary.md)

XC7Z020 上已通过 JTAG 验证合成 I²S 数字接收与真实 ES8388 ADC 接收。实板 ADC 连跑三次，每次校验 256 个 PCM 样本的符号、AXIS 帧边界与丢样快照。[数字链路板测](reports/P2-002/20261121-audio-board/summary.md) · [ES8388 ADC 板测](reports/P2-001/20261121-es8388-adc-diagnostics/summary.md) · [JTAG 复跑入口](docs/verification/PL_BOARD_SMOKE.md)

同一份 RTL 输出的合成 PCM 已在领航者 ARM32 上通过前处理重放，另通过跨 period 重采样、EOF 和复位回归。[ARM32 验收](reports/P2-004/20261124-arm32-preprocessing/summary.md)

有限录音的离线 `mic_finite_replay` 入口将完整的 24 位符号扩展 PCM32LE 转为 16 kHz `f32le`。合成 short/long 输入在 Windows、Ubuntu 与 QEMU Cortex-A9 上生成相同的完整波形。[离线验收](reports/P2-004/20261125-mic-ps-replay/summary.md) · [构建入口](scripts/build/build_mic_finite_replay.py)

`mic_finite_export.py` 校验同一 PCM32LE 文件，生成可逐样本还原的单声道 PCM24 WAV 与归档 JSON。[离线导出验收](reports/P2-004/20261125-mic-ps-export/summary.md)

有限采集的 PS 控制通过独立 mock 回归，覆盖 period 乱序完成、发布前安全停机及 OFFLINE 后迟到的清理，并通过目标 ARM Linux Kbuild。[离线控制验收](reports/P2-004/20261125-mic-ps-session/summary.md)

只读录音归档通过 Ubuntu 内核并发读取、注销和引用回收测试。使用固定模型自带的两段语音，离线归档重放的 Zipformer CPU 转写均与直接输入一致。[Linux 归档验收](reports/P2-004/20261125-mic-ps-linux-archive/summary.md) · [语音闭环验收](reports/P2-004/20261125-mic-ps-speech-smoke/summary.md)

## 文件和流式推理

已校验的 Windows 文件推理支持 `--wave`。同一个启动器的 `--stdin` 可接收分块写入的 16 kHz 单声道 `f32le`，并逐行输出 UTF-8 JSON 的 `partial` 和 `final`。发送完音频时关闭 stdin。复跑所需包、样本和命令见[流式推理验收](reports/P6-001/20261125-m4-stdin-streaming/summary.md)。

## 复跑原模型 PC 基线

在 Windows x64 的项目根目录使用 Python 3.11。模型下载入口核验固定压缩包和原始文件哈希。重复验证时为新的报告使用新路径，可改用 `--archive <已核验压缩包>`。波形验证首次用 `--fetch-fleurs` 取固定 revision 的标注和所需音频字节，随后可复用哈希一致的本地缓存。

```powershell
python -m venv build/host/m3_pc_venv
$py = 'build/host/m3_pc_venv/Scripts/python.exe'
& $py -m pip install --only-binary=:all: -r scripts/build/requirements-m3-pc-win64.txt
$id = 'sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01'
$model = "model/original/$id"
$source = 'reports/P1-001/pc-source-replay/source_manifest.json'
& $py scripts/model_preparation/freeze_sources.py --download --output-dir $model `
    --manifest-out $source
& $py scripts/model_preparation/inspect_graph.py --model "$model/model.int8.onnx" `
    --source-manifest $source --optimization-level EXTENDED --output-dir reports/P1-002/pc-graph-replay
& $py -X utf8 scripts/model_preparation/trace_stream.py --audio "$model/test_wavs/0.wav" `
    --source-manifest $source --output-dir reports/P1-002/pc-stream-replay
& $py -X utf8 scripts/verification/run_m3_model_verification.py --model-dir $model `
    --archive "build/host/model_source_cache/$id.tar.bz2" --manifest $source --audio "$model/test_wavs/0.wav" `
    --inspect-dir reports/P1-002/pc-graph-replay --trace-dir reports/P1-002/pc-stream-replay `
    --report-dir reports/P1-002/pc-verification-replay
& $py scripts/build/fetch_sherpa_resample.py --check
& $py scripts/verification/run_m2_sherpa_pc_bridge.py --model-dir $model `
    --output-dir reports/P1-002/pc-asr-replay --fetch-fleurs --cxx clang++
```

`--cxx` 可使用上节的 llvm-mingw 路径。模型来源和 PC 条件见[来源验收](reports/P1-001/20261118-model-source/summary.md)、[M3 裁判验收](reports/P1-002/20261120-m3-referee/summary.md)和[原模型 PC 报告](reports/P1-002/20261120-pc-baseline/summary.md)。

## 复跑 M8 PL 矩阵原型

输出驻留脉动阵列支持连续接收 K 向量、跨分片累加及结果背压。复跑需将 Icarus Verilog 或 Vivado 工具置于 `PATH`，并为每次运行指定新报告目录。[原型规格](docs/spec/implementation/M8_SYSTOLIC_PROTOTYPE.md) · [仿真与综合记录](reports/P4-002/20261121-systolic-icarus-synth/summary.md)

```powershell
python scripts/verification/run_m8_systolic_tests.py --output-dir reports/P4-002/replay-iverilog --synth
python scripts/verification/run_m8_systolic_tests.py --simulator xsim --output-dir reports/P4-002/replay-xsim
```

4×4 原型还可用 XC7Z020 的 JTAG 执行上板自检。[板上结果](reports/P4-002/20261121-systolic-board/summary.md) · [JTAG 复跑入口](docs/verification/PL_BOARD_SMOKE.md)

## 后续开发

领航者 ARM32 Linux 已通过 P1-003 原模型与最小 Custom Op 探针烟测，并完成 P1-004 CPU_ONLY 两档探索性基线。单线程与双线程离线 RTF 分别为 2.0455 和 1.4101，识别文本均与 PC 基线一致。[P1-003 板上结果](reports/P1-003/20261122-arm32-board-smoke/summary.md) · [P1-004 板上基线](reports/P1-004/20261122-navigator-b1/summary.md)

P1-005 已将 `/out/MatMul_quant` 和 `/feed_forward3/out_proj/MatMul_quant` 纳入同一个 Windows x64 CPU Reference。P1-006 的 8×8 双投影参考包已通过包字节、copy plan 和 INT64 对照，状态为 `REFERENCE_READY`、`deployable=false`。[8×8 参考包](reports/P1-006/20261123-navigator-8x8-reference/summary.md)

P4-003 已完成 8×8 M7 的供数、INT32 结果提交和 64 位 AXIS 输出。P4-004 联合核心以真实 M6 调度两个投影的代表工作，并验证 DONE、错包、中止排空及复位恢复。[M7/M8 结果验收](reports/P4-003/20261125-m7-result-tx/summary.md) · [M6/M7/M8 联合验收](reports/P4-004/20261125-navigator-projection-core/summary.md)

P4-005 已将 8×8 DSP 核心接入 Navigator 的 GP0、HP0 和 Simple AXI DMA。整机 100 MHz 布线时序通过，系统 bitstream、固定 XSA 和 ARM32 回放入口已生成。真实 DMA 回放和 G3 板级验收待完成。[系统实现与回放](reports/P4-005/20261125-navigator-projection-system/summary.md)

PS 端 P3-002 已实现主机预检、Linux coherent staging、固定投影 HAL 和内核固定提交。领航者实板已验证 coherent 分配、TX mmap、两个固定投影的提交与丢弃，以及引用和内存账本回收。固定投影的 DMA 执行和 Custom Op 接入待验。[板级验证](reports/P3-002/20261124-target-staging/summary.md) · [固定提交验收与复跑](reports/P3-002/20261124-fixed-submit/summary.md)

P3-003 的 M6 控制面已通过合成配置验证。P3-004 的 Simple AXI DMA 回环与 M5/M6 联合探针均已在领航者实板通过，覆盖 RX 先行、M6 START 接受、三方完成、实际接收长度和缺失 TX 后的停机复位重试。[M6 控制面](reports/P3-003/20261124-m6-control-synthetic/summary.md) · [DMA 物理回环](reports/P3-004/20261124-navigator-dma-loopback/summary.md) · [M5/M6 联合板测](reports/P3-004/20261124-navigator-m6-joint/summary.md)

M5.S06 完成核心已通过 Windows、Linux 及 ARM32 用户态重放。异步联合探针的七个实板作业通过真实 fd 关闭、START 后取消、真实事件迟投递以及独立 OFFLINE 监督。当前推进 M5.S08 的音频 SG period 分发和归还。[异步归约验收](reports/P3-004/20261124-m5-async-events/summary.md) · [异步实板报告](reports/P3-004/20261124-navigator-m6-async/summary.md) · [Audio SG 候选](reports/P3-005/20261124-audio-sg-provider-audit/summary.md)

独立 Audio SG 已在领航者通过两轮合成 PCM 板测，每轮六个 period 逐字节匹配，实际验证了稳定背压、同一次发送续挂、跨 epoch 租约和安全停机。目前推进真实 MIC 的有限录音。[Audio SG 实板验收](reports/P3-005/20261124-navigator-audio-sg/summary.md) · [有限录音合同](docs/spec/implementation/M1_M5_P2_004_MIC_BOARD.md)

领航者当前 PetaLinux 启动卡已验证从 COM3 直接进入 ttyPS0 的 root 会话。验证记录和原镜像恢复方式见[串口自动登录](reports/P1-003/20261124-navigator-serial-autologin/summary.md)。
