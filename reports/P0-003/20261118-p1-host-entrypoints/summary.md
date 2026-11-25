# P0-003 主机复现入口

日期为 2026-11-18。所有入口从项目根目录执行。工具和目标机状态见[环境审计](../../P0-001/20261118-p1-host-audit/baseline.md)。每次运行采用新输出目录，正常完成返回 0，校验或工具失败返回非零并保留已有输出。

| 范围 | 入口 | 环境与证据 |
|---|---|---|
| RTL 仿真与 M2 C++ 整链 | `python scripts/verification/run_capture_frontend_bridge.py --cxx <clang++>` | XSim 2025.2 和 C++11 编译器；[复跑说明和整链证据](../../../README.md#复跑音频本机整链) |
| C++ 前处理回归 | `python scripts/verification/run_audio_preprocessing_tests.py` | 自动选择项目内固定 Clang 或 PATH 中的 Clang，需支持 C++11 POSIX 线程；[本机证据](../../P2-003/20261118-preprocessing-host/summary.md) |
| 模型、状态、量化 | `scripts/model_preparation/` 中的 P1-001/002 入口 | Python 3.11 x64，锁定依赖；[PC 复跑说明](../../../README.md#复跑原模型-pc-基线) |
| 语音到原模型与 PC CER/耗时 | `python scripts/verification/run_m2_sherpa_pc_bridge.py --model-dir <固定模型目录> --output-dir <新运行目录> --fetch-fleurs --cxx <clang++>` | 锁定的 sherpa Python 环境与 C++11 编译器。M2 波形相对独立参考的 host 容差为 `2e-6`，识别文本对照要求完全一致。FLEURS 小样本 CER 和 RTF 用于记录，本轮未定 ARM32 性能门槛 |
| ARM32 / 硬件 | `BLOCKED` | 缺 ARM32 构建环境与目标板。登记 TBD-08/09 的 host 子项后，跨机比较和实板验收由对应工作包补齐 |

M3 原图证据与 M2/PC 证据分别保留有效执行命令、输入哈希、环境、产物和状态。原模型和波形的二进制输入通过来源清单复现。
