# P0-003 云端开发验证

GitHub Actions 和本机 Vivado 的验证快照为 `5cf0278e51f5da0d757139c944fa806b0cbefc61`。
Codex Cloud 环境绑定当时的 `main`，提交为 `8b0b14a79296e387e02951fcd695de4f7b1b1d7b`。
PS 和 RTL 使用仓库现有的独立测试与合成输入。综合检查使用 `deployable=false` 配置。

| 执行项 | 环境与判据 | 结果 |
|---|---|---|
| Codex Cloud | Debian 13 / Clang 19 / Icarus 12。配置会话通过 PS 前处理、DMA、有限录音回放与 M6/M8 仿真。已发布私有环境，服务返回 `ready` 和 `runnable=true`。 | PASS |
| PS | Ubuntu 24.04 / Clang 18.1.3 / Python 3.12.3。前处理、DMA 完成与音频 period 通过现有断言。 | PASS |
| ARM32 PS | Linux armhf 静态交叉编译，QEMU 8.2.2 以 Cortex-A9 运行独立有限录音 oracle。短、长样本最大误差分别为 `2.10431754e-07`、`2.27994373e-07`，低于既有 `2e-6` 门槛。 | PASS |
| RTL | Ubuntu 24.04 / Icarus 12.0。音频叶子、M6 控制及 M8 的 13 个变体均通过既有 testbench。 | PASS |
| Yosys 综合 | Ubuntu 24.04 / Yosys 0.33。`i2s_rx` 映射到 XC7 原语，`check -assert` 通过，网表含 67 个 FDCE 且顶层无未映射内部单元。 | PASS |
| Vivado 综合 | Windows 本机 / Vivado 2025.2，M8 4×4、XC7Z020、10 ns 合成时钟。生成 OOC DCP，合成报告 WNS 2.406 ns。 | PASS |
| 云端 Vivado | 手动工作流等待已安装工具的 Linux runner。 | BLOCKED · [#5](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/5) |
| 实板 | JTAG、物理 DMA/IRQ 和真实音频沿用各任务的板级验收。 | NOT_RUN |

云端三项均由 `scripts/verification/run_cloud_checks.sh` 在同一提交的独立 job 中执行。
详细命令、退出码、M8 profile/hash、PS oracle 数值和 XC7 网表见
[GitHub Actions 运行及产物](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/actions/runs/45855689836)。
Yosys 网表 SHA-256 为 `d189bbcd846722c3bf99f346aa1a1ff108c33381a5abd121dc955c5e3491d99c`。

Vivado 从验证快照工作区运行以下命令。[本机 manifest](../20261126-local-vivado/m8-ooc/manifest.json)
记录命令、配置和报告哈希。DCP 的 SHA-256 为
`6120bb72f7711b817f4c2c9c316fb9402ce07ca0cfb2bb1f2e16a7a98f2e299d`。

```powershell
python scripts/verification/run_m8_systolic_tests.py --synth-only --output-dir reports/P0-003/20261126-local-vivado/m8-ooc
```
