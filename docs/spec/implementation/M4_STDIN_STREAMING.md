# M4.S04/S06 文件与管道流式推理

适用 M4 的 PS 离线流式输入和结果发布子项。复用 [InferenceWorker](M4_INFERENCE_WORKER_FILE.md)、[sherpa 固定投影](M4_SHERPA_FIXED_DECODE.md) 和 [Windows 启动校验](M4_P5_002_OFFLINE_STARTUP.md)。

- 支持在已校验启动入口使用 `--stdin`，与 `--wave`、`--validate-only` 互斥。原生程序的输入位置使用 `-` 表示 stdin。父进程保持 stdin、stdout、stderr 继承，包身份校验仍先于启动。`CPU_ONLY` 和 `OFFLINE_FIXED` 两种模式可使用 stdin。现有文件调用保持 `transcript=`、`decode_calls=` 和成功标记。
- 输入为单声道 16 kHz IEEE-754 binary32 little-endian 原始样本。stdin 必须按二进制读取，每次调用处理操作系统已交付的字节，不等待应用缓冲区填满。每次最多读取 16 KiB，跨读取保留最多 3 个未完整样本字节。完整且有限的样本才送到现有 WaveQueue，样本索引连续，单 owner 线程调用 Step。输入端关闭才发布 EOF 与既有尾部处理。无数据的正常关闭仍发一次空 final。尾部不足一个样本、非有限样本或读错时退出非零并在 stderr 诊断，不发布 final。
- 流式 stdout 只输出 UTF-8 JSON Lines。每条有 `type`、`epoch`、`generation`、`chunk`、`samples`、`last_sample_index`、`monotonic_us`、`text`。`last_sample_index` 为已送入 worker 的最后一个真实样本索引，空流为 `null`。`monotonic_us` 是进程单调时钟自启动流式输出以来的微秒数。结果发布由现有 worker 决定，partial 可为空且在 EOF 排空时可继续出现。worker 的故障事件使用 `interrupted`，正常流只含 `partial` 和一次 `final`。每条立即 flush，stdout 错误退出非零。已发布的 partial 在后来发生输入或输出错误时可能已被调用方读取。
- 独立用例必须在 writer 保持 stdin 打开的情况下观察至少一个非空 partial，随后继续送样并在关闭前观察后续 chunk。写入要跨非 4 字节对齐的边界，验收比较最终文本、chunk 数和样本数与既有锁定基线，并核对一次 final、顺序及诊断。还需验证没有输入、尾部残字节及非有限输入。文件模式回归沿用现有真实语音。

流式接口消费 PS 侧已标准化的音频。真实 MIC、板卡运行速度及 DMA 同时工作属于各自验收，报告保留环境和模式。
