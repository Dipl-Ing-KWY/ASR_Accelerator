# P1-002 固定来源复验后的 PC 运行

**结果** `PASS`，退出码 0。复跑使用[最新源锁](../../../configs/model_preparation/fixed_source.json)，六文件哈希与上一轮一致。环境、参数、识别结果和原始数据哈希见[运行记录](pc_baseline.json)。

- 8 kHz WAV 经 C++ M2 发布 72,390 个连续 16 kHz 样本，最终识别文本与 sherpa 自带重采样的路径一致，波形最大绝对误差约 `1.12e-7`。
- 8 条 FLEURS 标注样本仍为 58 次编辑、301 个参考字符，CER 19.27%。本次复跑与其他验证并行，记录 RTF 0.1171。上一轮 RTF 为 0.0441、0.0517。该小样本的主机耗时用于探索。
- 对同一 WAV 的 9 个真实 Fbank 窗口，单线程 ORT 1.23.2 CPU EP `EXTENDED` 仍执行 3,786 个优化图节点、34,074 次 kernel 调用。[优化图及节点对应关系](../20261120-m3-graph-recheck/summary.md)

模型原始版本、CER 归一化方法、尾处理和 ARM32 待验范围见[前一轮 PC 说明](../20261118-pc-asr-final/summary.md)。
