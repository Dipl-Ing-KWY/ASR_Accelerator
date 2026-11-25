# M4.S04/S06 文件和管道流式推理验收

经校验的 Windows 启动器支持 `--wave` 和 `--stdin`。stdin 以二进制接收 16 kHz 单声道 `f32le`，处理一次实际可读的字节，最多保留 3 个跨读取的样本尾字节。每条 JSON Lines 结果立即刷新。关闭 stdin 才触发正常 EOF，输出恰好一个 final。[接口规范](../../../docs/spec/implementation/M4_STDIN_STREAMING.md) · [Windows 离线包](../../../artifacts/offline/20261125-m4-stdin-windows-x64)

| 验证 | 结果 |
|---|---|
| Windows `CPU_ONLY` 和 `OFFLINE_FIXED` 的真实 stdin 流 | 使用两段各 87,382 个样本的锁定语音。首次暂停写入时，两种模式都在 44,800 个已接收样本处输出非空 partial，覆盖整块读取只能到达的 40,960 个样本之后。继续写入后，关闭 stdin 前收到更晚的 chunk。两段 final 各 9 次 Decode，转写与基线一致。[流报告](raw/windows-stream.json) |
| Windows `--wave` 回归 | 两种模式分别回放两段语音，四次输出均与基线一致。[文件回归](raw/windows-file.json) |
| Windows 异常和交付副本 | 空输入产生一次空 final，残字节和 NaN 均退出非零且无 final。写模式 stdin 和关闭 stdout 分别报告读错与写错。发布包从另一工作目录通过 stdin 完成回放。[I/O 诊断](raw/windows-io-probe.json) · [发布副本](raw/windows-published.json) |
| QEMU Cortex-A9 ARM32 | 使用同一原生入口源码和既有已验的 sherpa 库。两种模式均在 EOF 前输出两次结果推进，各 9 次 Decode，转写与基线一致。通过空流、残字节和 NaN 检查。当前目录存在名为 `-` 的 FIFO 时，stdin 空流仍正常结束。测试夹具负责启动原生程序，ARM32 的正式包门禁沿用后续子项。[交叉构建](raw/arm-build.log) · [QEMU 执行](raw/arm-replay.log) · [CPU_ONLY](raw/arm-cpu_only/results.json) · [OFFLINE_FIXED](raw/arm-offline_fixed/results.json) |

复跑 Windows 端的实际双模式管道验证

```powershell
python scripts/verification/run_m4_stdin_streaming.py `
  --staging-run artifacts/offline/20261125-m4-stdin-windows-x64 `
  --speech-run build/tests/p2_004_mic_recorded_speech_run02 `
  --output-dir build/tests/m4_stdin_replay_new
```

输入由 PS 侧生产者预先标准化。物理 MIC、板上实时性、M5 DMA 与完整 HYBRID 未执行。本轮包为 `deployable=false`。[命令、哈希和证据](manifest.json)
