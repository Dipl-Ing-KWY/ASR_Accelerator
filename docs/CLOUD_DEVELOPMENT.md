# 云端开发

云端 Linux 工作区负责 PS 软件、RTL 和无需开发板的验证。开发任务沿用 [AGENTS.md](../AGENTS.md) 的可写范围、规格和验收顺序。

| 任务 | 执行环境 | 已接入的入口 |
|---|---|---|
| PS 软件及驱动逻辑 | Codex Cloud 或 GitHub 托管 Ubuntu | 前处理 C++ 回归、DMA 完成和音频 period host 测试 |
| ARM32 软件 | GitHub 托管 Ubuntu | Cortex-A9 交叉编译及 QEMU 回放 |
| RTL 编写及仿真 | Codex Cloud 或 GitHub 托管 Ubuntu | Icarus 音频叶子、M6 AXI-Lite/控制、M8 脉动阵列回归 |
| 开源 FPGA 综合 | GitHub 托管 Ubuntu | Yosys 将 `i2s_rx` 映射到 Xilinx 7 系列原语并检查网表 |
| Vivado 综合及 Xilinx IP | 已安装 Vivado 的 Linux 机器 | M8 XC7Z020 OOC 综合可手动触发；其他模块沿用 `scripts/build/` 的 Tcl |
| 实板验收 | 连接领航者 XC7Z020 的工作站 | JTAG/UART、镜像启动、DMA/IRQ、ES8388/MIC 与板上延迟，按 [PL 板测入口](verification/PL_BOARD_SMOKE.md)执行 |

## Codex Cloud

创建云端任务时，在 **Work in → Cloud** 选择私有环境 `ASR_Accelerator`。环境绑定
`Dipl-Ing-KWY/ASR_Accelerator` 的 `main`，预装 Clang 和 Icarus。按环境启动技能
激活工具并复跑 PS host、音频、M6 和 M8 的现有用例。需要 ARM32/QEMU、Yosys 或
Vivado 结果时，通过下方的 Actions 工作流运行。

管理环境的入口为 **Settings → Codex Cloud → Environments**。安装脚本或工具发生
变化后，在环境编辑页运行验证，保存并重新发布。
[Codex Cloud 环境说明](https://learn.chatgpt.com/docs/environments/cloud-environments)

## GitHub Actions / Linux 复跑

推送涉及源码、配置、测试或构建脚本的提交会启动
[Board-free development](../.github/workflows/cloud-checks.yml)。三个 job 分别执行
`ps`、`rtl`、`synth`，以相同代码快照运行并独立上传证据。工作流也提供手动触发。
GitHub 保留产物 30 天。需要在仓库长久引用的验收，从对应运行保留报告和哈希。

Actions 与自管 Linux 工作机使用同一套入口。在具有软件包安装权限的
Debian/Ubuntu 仓库根目录执行：

```bash
bash scripts/build/setup_cloud_linux.sh
```

脚本面向 Debian/Ubuntu，安装编译器、Icarus Verilog、Yosys、CMake、ARM32 交叉编译器
及 QEMU，使用 Python 3.11 或更新版。日常检查使用仓库已跟踪的合成输入与 Sherpa
重采样源码，运行时无需下载模型、语料或第三方源码。安装完成后运行：

```bash
bash scripts/verification/run_cloud_checks.sh ps
bash scripts/verification/run_cloud_checks.sh rtl
bash scripts/verification/run_cloud_checks.sh synth
```

可传入第二个参数指定唯一 run ID。调度日志进入
`reports/P0-003/<run-id>-<profile>/`，复用用例按自己的任务编号输出，编译和映射产物
进入 `build/tests/`。日志记录 Git SHA、工具版本、命令、测试结果和可用的哈希。

## Vivado

综合工作机可部署在云上，无需连接开发板。在专用 Linux x64 机器上按项目使用的
Vivado 2025.2 安装 7 Series/Zynq-7000 器件支持，使 `vivado` 在 runner 的
`PATH` 中可用。在该私有仓库登记标签 `asr-vivado` 的自托管 runner 后，用仓库
Actions 手动运行 [Vivado out-of-context synthesis](../.github/workflows/vivado-ooc.yml)。
也可在已加载 Vivado 环境的 Linux 终端直接运行：

```bash
bash scripts/verification/run_cloud_checks.sh vivado
```

Vivado job 归档 XC7Z020 的 M8 OOC 检查点、时序和资源报告。Yosys 和该 M8 OOC
采用 `deployable=false` 的分析配置。部署签核按[测试计划](verification/TEST_PLAN.md)
使用目标设计约束、实现报告和相应板测证据。

## 后续模型微调

微调可使用独立 GPU 环境。开始时确定有权使用的训练 checkpoint、训练 recipe、
语料及数据划分，并记录版本、许可证和哈希。现有部署基线是 [M3 固定
Zipformer INT8 推理资产](../model/README.md)。训练和导出产物按候选版本保存，
依据同一个固定评测集核对 CER、流式 state 和 ONNX 接口。需要接入现有硬件时，
再走 M3 的算子边界、量化、work/pack 和 Golden 流程。GPU 机型、训练依赖和
数据源随实际微调任务确定。
