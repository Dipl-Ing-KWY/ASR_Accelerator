# P2-004 PS 音频归档离线验收

`mic_finite_export.py` 校验 PCM32LE 的长度、24 位符号扩展、CRC 和 SHA-256，随后导出原始 PCM、单声道 PCM24 WAV 和证据 `capture.json`。WAV 使用 48 kHz 名义采样率。JSON 最后发布，已有归档目录保留。当前发布操作使用同目录硬链接。[导出实现](../../../ps/app/audio/mic_finite_export.py) · [验证入口](../../../tests/audio/test_mic_finite_export.py)

Windows 与 Ubuntu 均通过 short 8,192 样本和 long 262,144 样本的逐字节 WAV 检查、PCM→WAV→PCM 往返、JSON 与校验值核对。43 项负向测试覆盖长度、符号扩展、无效元数据、错误的时钟或 DMA 停止证明、重复键、非有限数值和已有目录保护。五项故障注入覆盖文件回读、提交失败及提交后清理异常。提交后立即中断的独立检查确认三份归档均保持有效。[Windows 回归](raw/windows-final-results.json) · [Ubuntu 回归](raw/ubuntu-final-results.json) · [提交后中断检查](raw/after-commit-interrupt.log)

人工 board manifest 用于检查归档字段和采样率计算规则。真实录音、实际时钟和新板级证据待接板后取得。[命令与哈希](manifest.json)

离线联调从归档 JSON 读取 mode、epoch 和 PCM 文件名，调用 `mic_finite_replay` 处理 short 与 long。两份完整输出均与直接重放的 SHA-256 一致。[导出与重放联调](raw/export-replay-integration.log)
