# P9-T02 Navigator ARM32 合成探索

领航者实板的 PetaLinux 6.12.40 运行了预检补丁 `5b8b64b3…fc59` 的 ARM hard-float `tts_demo`。实板应用、sherpa TTS 动态库和 ORT 的 SHA-256 已核对。固定输入为「你好，欢迎使用语音合成。」。每个候选和线程数各新建一个引擎，连续合成三次。ASR 识别器驻留，采集空闲，测试期间保留 COM3 业务串口的独占。测试前后同一个 v1 业务实例均为 READY。[构建记录](arm-build-manifest.json) · [原始记录清单](manifest.json)

| 候选 | 线程 | 准备耗时 | 热生成两次 | 热 RTF 中位数 | 采样峰值 RSS |
|---|---:|---:|---:|---:|---:|
| AISHELL3 low | 1 | 13.92 s | 24.32 / 22.20 s | 6.63 | 90.3 MiB |
| AISHELL3 low | 2 | 14.08 s | 12.88 / 14.01 s | 4.25 | 88.5 MiB |
| Huayan x_low | 1 | 30.04 s | 10.46 / 12.74 s | 5.64 | 77.9 MiB |
| Huayan x_low | 2 | 30.73 s | 6.92 / 7.00 s | 3.67 | 74.4 MiB |

准备耗时从 profile 校验开始，至可构造完整分段计划。生成耗时含独立 PCM 的深拷贝。热 RTF 采用各次生成耗时除以该次 WAV 时长的中位数。采样间隔 250 ms，内存同时记录 VmHWM、PSS 和 MemAvailable。最低采样 MemAvailable 是 700,976 KiB，包含当前镜像、原 ASR 驻留及临时模型文件。四个组合退出码为 0。独立 WAV 读取复核了 12 个非静音文件的声道、帧数和采样率。[机器可读统计](performance.json) · [实板原始数据](raw/candidate-comparison)

首次串口等待窗口为 225 秒，主机等待超时。重新连上维护口后读取到四个组合的成功状态和完整结果。原始档案经十六进制传输恢复，主机 SHA-256 与板上档案相同。

最终 `runtime-v2` ARM32 可执行文件（SHA-256 `90df53ec…5822`）在同一实板重跑了两套双线程 profile。两套都为固定短句生成单声道 WAV，并在多段请求的后段遇到 U+10FFFF 时以 `UNSUPPORTED_PRONUNCIATION` 拒绝，零 Generate、零输出。验收后释放临时文件，两次状态查询均确认原 ASR 实例为 READY。[最终构建](arm-runtime-v2-manifest.json) · [实板复测](raw/board-v2-confirmed.log) · [设备交接](raw/board-cleanup.log)

目标 ABI 和两候选的有限短句合成已取证。生产模型、人工听感、隔离的纯 TTS 内存基线、驻留策略和体验门槛仍待冻结。播放和 ASR→TTS→ASR 往返属于后续联合镜像验收，当前 profile 为 `deployable=false`。[复跑指南](../../../docs/verification/TTS_PS_RUNTIME.md) · [开放项 #14](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/14)
