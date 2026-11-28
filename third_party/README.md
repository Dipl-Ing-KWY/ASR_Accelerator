# 第三方依赖

[项目结构](../docs/PROJECT_STRUCTURE.md) · [开发计划 P0/P1](../docs/AGENT_DEVELOPMENT_PLAN.md)

| 目录 | 内容 |
|---|---|
| `src/` | 固定版本的外部源码工作副本；默认忽略，精确锁定依赖另列例外 |
| `licenses/` | 实际采用版本的许可证、版权和分发义务记录 |
| `patches/` | 相对于固定上游版本的可重放补丁与应用顺序 |

固定的 sherpa `LinearResample` 源码及其许可证已登记在 [`sherpa_resample_manifest.json`](sherpa_resample_manifest.json)。`third_party/src/sherpa_resample_5572246/` 是唯一按 `.gitignore` 例外纳入版本管理的第三方源码；其他外部工作副本仍默认忽略。用 `python scripts/build/fetch_sherpa_resample.py` 下载并核验缺失文件，也可用 `--check` 只核验。该依赖由 M2.S03 消费，主机 include/source 配置见清单。

PC 原模型的 Python 依赖见 [Windows x64 lock](../scripts/build/requirements-m3-pc-win64.txt)。其中 Python `onnxruntime` 用于独立图分析。P1-003 的 C/C++ sherpa/ORT 依赖及 SHA-256 另见[来源锁](../configs/toolchains/p1_003_runtime_sources.json)。该组合在 Windows 执行、在 Cortex-A9 交叉链接，板卡内核、BSP 与 rootfs 仍待核对。[P1-003 证据](../docs/verification/P1_003_RUNTIME_SMOKE.md)

模型与 bundled WAV 的来源、字节身份和授权证据见[固定模型源](../configs/model_preparation/fixed_source.json)。字错率样本来自 Google FLEURS，使用固定 revision 的 `cmn_hans_cn` test split，按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 归属 Google。原 WAV、逐文件哈希、标签和取样方式见[PC 配置](../configs/verification/p1_pc_baseline.json)及[数据集说明](https://huggingface.co/datasets/google/fleurs)。

外部代码与 `ps/`、`pl/` 的本项目实现分开维护；通过版本清单和补丁关联。需要内核/BSP 外部工作区时同样登记准确位置和身份，不把庞大的构建输出复制到项目源码中。

固定投影离线 Decode 使用同一上游 commit 的独立补丁。在一次新解包中选择该补丁或 P1 AddOne 补丁。Windows 构建随后仍使用既有 MinGW 兼容补丁。[固定投影补丁](patches/sherpa-onnx-v1.12.40-fixed-ort-decode.patch) · [构建入口](../scripts/build/build_p1_003_sherpa.py) · [验收](../reports/P6-001/20261125-m4-sherpa-fixed-decode/summary.md)

P9 的独立 CPU 合成构建从同一 sherpa v1.12.40 / ORT 1.24.4 来源锁解包。前端补丁在 VITS 中导出整段预检和预检后生成接口。Windows 构建随后应用既有 MinGW 补丁。[TTS 前端补丁](patches/sherpa-onnx-v1.12.40-tts-frontend-preflight.patch) · [构建入口](../scripts/build/build_tts.py)

| TTS 构建依赖 | 上游 CMake 固定 revision 和 archive SHA-256 | 许可记录 |
|---|---|---|
| eSpeak NG for Piper | `f6fed6c58b5e0998b8e68c6610125e2d07d595a7` · `70cbf4050e7a014aae19140b05e57249da4720f56128459fbe3a93beaf971ae6` | GPL v3 文本及随源码的附加通知。[固定源码](https://github.com/csukuangfj/espeak-ng/tree/f6fed6c58b5e0998b8e68c6610125e2d07d595a7) |
| Piper phonemize | `78a788e0b719013401572d70fef372e77bff8e43` · `89641a46489a4898754643ce57bda9c9b54b4ca46485fdc02bf0dc84b866645d` | MIT。[固定源码](https://github.com/csukuangfj/piper-phonemize/tree/78a788e0b719013401572d70fef372e77bff8e43) |

两套候选使用冻结的中文词典及共用 FST 资产。候选来源锁记录下载 revision、逐文件哈希及许可状态。Huayan 模型卡中的训练数据许可为 Unknown，候选 profile 用于本地探索。[模型来源锁](../model/metadata/tts/candidate_sources.json)
