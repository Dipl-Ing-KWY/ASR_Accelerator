# P1-002 PC 原模型、M2 与 ORT 节点调用

**结果** `PASS`，退出码 0。命令、输入与源码哈希、逐句识别输出和原始 profile 的文件名与哈希均在[运行记录](pc_baseline.json)。[复跑命令](../../../README.md#复跑原模型-pc-基线)

| 复跑范围 | 实测结果 |
|---|---|
| 原模型识别 | 固定模型的三个随包 WAV 均输出非空文本；输入 `x` 为 `float32[N,77,80]` |
| M2 波形与 EOF | 36,195 个源样本经 169 个 PCM period 得到 72,390 个连续 16 kHz 样本，EOF/归还计数一致。相对独立 f64 数值参考最大绝对误差 `1.12e-7`（上限 `2e-6`）。原始 WAV 由 sherpa 自带重采样的识别文本与 M2 路径完全一致 |
| M2 实际特征配置 | 16 kHz、80 mel bins、25 ms / 10 ms、20–7600 Hz、`povey`、`dither=0`、`snip_edges=false` 与 C++ 校验配置匹配。音频按 100 ms 提交，采用 660 ms 合成尾补和 `input_finished()` |
| FLEURS 小样本 | `cmn_hans_cn/test` 8 条、105.22 秒、301 个参考字符，58 次编辑，CER **19.27%**。本次 sherpa 单线程累计 5.44 秒，RTF **0.0517**。前一独立 run 为 4.64 秒、RTF 0.0441，CER 相同 |
| ORT 优化图调用统计 | ONNX Runtime 1.23.2，CPU EP，`EXTENDED`，intra/inter-op 各 1。`0.wav` 经实际 sherpa Fbank 产生 9 个窗口，74 个模型状态在独立 ORT 会话逐块续接。记录 **3,786 个优化图节点**、**34,074 次 kernel 调用**。每个节点的调用数与 kernel 时间之和保留在 `raw/ort_cpu_ep_node_calls.json`。`raw/` 中的 Chrome Trace 保留这 34,074 条事件各自的输入及输出实际 dtype/shape |

CER 规则、尾处理、前处理 oracle 和数据归属见[初次原模型 PC 验收](../20261118-pc-asr-baseline/summary.md)。RTF 包含波形接收、特征、解码和尾处理，分母为真实音频时长。ORT profiler 单独运行，kernel 时间用于主机排查。ARM32、Custom Op、真实 MIC/DMA 和 PL 的目标测量见[后续任务](../../../docs/AGENT_DEVELOPMENT_PLAN.md)。
