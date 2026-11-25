# P1-002 PC 原模型与 M2 前处理桥接

**结果** `PASS`，退出码 0。环境为 Windows x64、Intel Core i5-13500H、Python 3.11.5、sherpa-onnx 1.12.40 和 Clang 22.1.8。输入与配置哈希、真实识别输出、单句耗时、编译命令和退出码见 [PC 运行记录](pc_baseline.json)。[复跑命令](../../../README.md#复跑原模型-pc-基线)

| 验证范围 | 结果 |
|---|---|
| 固定原图 | 从项目 `model/original` 读取原模型、词表和三个随包 WAV。实际模型输入 `x` 为 `float32[N,77,80]`。三个 WAV 的流式识别输出均非空 |
| M2.S01–S05 确定性波形 | 8 kHz 音频以 169 个变长 PCM32LE period 进入 `AudioFrontend`。归还 169 次租约，按索引连续发布 72,390 个 16 kHz 样本，源输入 36,195 个样本，EOF 计数一致。相对独立 f64 有限信号参考的最大绝对误差约 `1.12e-7`，容差 `2e-6` |
| M2.S06 特征合同 | 实际 recognizer 为 16 kHz、80 mel bins、dither=0、20–7600 Hz、`snip_edges=false`。25 ms 窗长、10 ms 帧移和 `povey` 来自 v1.12.40 的实现，并在 C++ 的 `ValidateFeatureContract` 中与本轮 PC 配置比较。负高频偏移 `-400` 按 Nyquist 换算为 `7600` Hz |
| 流式识别对照 | M2 输出直接以 16 kHz 输入 sherpa。与原始 8 kHz WAV 由 sherpa 自带重采样的路径相比，最终识别文本完全相同，各执行 7 个 model chunk。Fbank 在 sherpa stream 内完成 |
| 独立标注 CER | Google FLEURS `cmn_hans_cn/test` 的 8 段语音，105.22 秒、301 个参考字符，58 次编辑，CER **19.27%**。参考来自原始 TSV 的标准化转写列。可追踪的固定取样规则为排序后的 tar 成员中前 8 个不同 utterance ID |
| PC 推理耗时 | 8 段语音的流式接收、特征、解码和尾处理累计 **4.64 秒**，RTF **0.0441**。计时排除 WAV 读取、模型构造和样本下载。单次小样本测试，无稳定性能门槛 |

PC 配置使用 CPU、1 线程、greedy search、关闭 endpoint、每 100 ms 提交波形。尾部补 660 ms 合成静音后调用 `input_finished()`，真实音频时长排除尾补。CER 按 Unicode NFKC、casefold 后滤除 Unicode 空白及标点，聚合 Levenshtein 编辑数再除以参考字符总数。随模型的三个示例 WAV 用于 smoke 和桥接对照。CER 的真值仅来自固定 FLEURS 测试子集。[特征实现](https://github.com/k2-fsa/sherpa-onnx/blob/v1.12.40/sherpa-onnx/csrc/features.h) · [尾处理示例](https://github.com/k2-fsa/sherpa-onnx/blob/v1.12.40/python-api-examples/online-decode-files.py) · [PC 配置](../../../configs/verification/p1_pc_baseline.json) · [FLEURS 来源与许可](https://huggingface.co/datasets/google/fleurs)

本轮覆盖 T-MODEL-01 的 PC 原模型识别、T-PRE-01 的实际 M2 波形与特征合同、T-PRE-02 的 period 立即复用。MIC/Codec、ARM32、真实 DMA Buffer 与目标资源和时延依照开发计划待验证。[主机 M2 既有回归](../../P2-003/20261118-p1-m2-regression/manifest.json)
