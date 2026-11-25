# P0-001 项目与环境基线

审计日期为 2026-11-18。工作目录 `D:\Github_Project\ASR_Accelerator`。检查覆盖 P1 主机开发所需能力、已有验证入口、目标机缺口与板级资料索引。

| 项目 | 检查与结果 | 对任务的影响 |
|---|---|---|
| 项目和版本库 | `Get-Location` 返回指定项目路径。`Test-Path .git` 为 `False`。Git 2.44.0.windows.1 的 `git rev-parse --show-toplevel` 返回 128 | 可在项目原位开发和复跑。通过报告、输入/源码哈希和独立 run 追踪结果 |
| 已有项目 | `ps/app/audio/` 有 C++ 前处理，`pl/rtl/audio/` 有采集 RTL，`scripts/verification/` 有叶子、C++ 与整链验证入口 | M1/M2 已有 [XPM 仿真与综合](../../P2-002/20261118-capture-xpm/summary.md)、[前处理](../../P2-003/20261118-preprocessing-host/summary.md) 和 [PCM 整链](../../P2-004/20261118-host-bridge-final/summary.md) 记录 |
| Windows 主机 | x64，Intel Core i5-13500H，12 物理核及 16 逻辑线程。`python --version` 返回 3.11.5 | 可运行 Python ONNX、ORT CPU EP 和 sherpa 原模型验证 |
| Python 依赖 | 项目内独立 venv。`python -m pip check` 返回 0。Windows x64 依赖见[版本锁](../../../scripts/build/requirements-m3-pc-win64.txt) | P1-001/002 可在主机复跑，ORT 1.23.2 是 Python 独立分析环境 |
| C++ 构建 | llvm-mingw Clang 22.1.8，`x86_64-w64-windows-gnu`，POSIX 线程；`clang++ --version` 返回 0。M2 的重采样依赖见[来源清单](../../../third_party/sherpa_resample_manifest.json) | 可编译 C++11 前处理与真实模型波形桥接 |
| FPGA 主机工具 | Vivado Simulator 2025.2、Icarus Verilog 12.0；`Get-Command` 找到 `xvlog`、`xelab`、`xsim`、`iverilog`、`vivado` | 可复跑已有仿真和综合，实板时钟与资源依赖对应板级任务 |
| ARM32 构建 | `Get-Command` 未找到 `arm-linux-gnueabihf-gcc` 或 `petalinux-build`。`wsl --list --quiet` 报告无已安装 Linux 发行版 | P1-003/004 的 ARM 交叉构建、原模型及 Custom Op 执行仍需目标工具链与板卡 |
| 板级目标 | 本轮板卡不可访问，板卡 revision、目标内核、BSP 和设备连接未验证 | 真实 MIC/ES8388/AXI DMA 和板上 RTF 为待验收 |
| 外部资料 | 只读索引 `C:\Users\weiyi\OneDrive\文档\fpga_资料\znyq7020` 中的“正点原子领航者(V2)ZYNQ开发板资料盘(A盘)”。`Get-ChildItem -LiteralPath` 可列出出厂综合测试、文档教程、原理图和硬件文件、`4_Source_Code` 等入口 | 文件正文、离线可用性和实板 revision 的匹配仍待 P2-001 核验 |

项目来源和数据授权见[第三方依赖](../../../third_party/README.md)与[固定模型源](../../../configs/model_preparation/fixed_source.json)。ARM32 和板级检查按上述缺口保留 `BLOCKED`。本次执行的主机验收范围见[开发计划](../../../docs/AGENT_DEVELOPMENT_PLAN.md)。
