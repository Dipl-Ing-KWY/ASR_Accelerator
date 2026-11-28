# P9-T07 领航者半双工初始实板验证

验证配置为 `DUAL_RESIDENT_SERIAL`、CPU_ONLY ASR 与 Huayan x_low 双线程中文 TTS。PS 使用 M9 模式控制器授予计算和播放许可，给已有 ASR 常驻进程建立独立的有限流。TTS 的单声道输出经 M11 转为 48 kHz 双声道 S16LE，送入 P9-T04 的 E 标签 TX DMA/I²S 镜像。固定播报是「你好，欢迎使用语音合成。」。[冻结判据](criteria.md) · [构建身份](build/snapshot.sha256) · [P9-T04 播放证据](../../P9-T04/20261128-navigator-playback/summary.md)

输入为已固定 SHA-256 的 ASR 发布版 `0.wav`，Windows 主机在收到每轮硬件 MIC START 标记时，通过扬声器播放一次。领航者板载 MIC 录下实际声学信号。运行经维护 UART 触发，业务串口 v2 仍属于独立验收。

## 实板结果

`p9-t07-live2` 初始功能验收 **PASS**。三轮有限 MIC 均由同一 ASR PID `730` 处理，常驻进程的流序号为 1、2、3。每轮录得 224 × 4,096 = **917,504** 个 48 kHz 样本，重采样送入 ASR 后均为 **305,835** 个样本。三轮均有非空中文 final，最后样本索引为 305,834。独立检查器核对了 PCM 哈希、真实 MIC START/STOP、EOF 与 final 的时间顺序及 DMA 安全停止。[独立判定](verdict.json) · [事件](events.jsonl) · [原始采集](raw/p9-t07-live2/)

| 切换 | TTS 合成 | TX DMA/I²S 播放 | 报告消响完成至实际 MIC START | 恢复结果 |
|---|---:|---|---:|---|
| 第一次 | 6.828 s | 96,000 / 96,000 帧，2.000 s，`0xec017700` | 3,128.447 ms | 第 2 轮录满，产生一条中文 final |
| 第二次 | 6.352 s | 89,088 / 89,088 帧，1.856 s，`0xec015c00` | 3,131.952 ms | 第 3 轮录满，产生一条中文 final |

两次播报请求均在实际录音期间排队，ASR 自然 EOF、final 和资源收尾具备后才进入合成。两次播报进行中尝试开麦均返回 `BUSY`。每段 TX 状态证实 DMA 完成、实际末帧和 Codec 静音，驱动完成 50 ms 消响等待后才恢复 READY，随后由新采集成功启动。表中恢复间隔包含采集助手检查和装载，采用板端同一单调时钟。[运行事件](events.jsonl) · [第一段发送 WAV](raw/p9-t07-live2/tts-1-0.wav) · [第二段发送 WAV](raw/p9-t07-live2/tts-2-0.wav)

采样点的最低 `MemAvailable` 和 `CmaFree` 分别为 783,656 KiB 和 604 KiB。ASR 与语音联调进程的观测峰值 RSS 分别为 75,836 KiB 和 77,196 KiB。长稳和压力下的 CMA 余量、故障注入、实板串口 v2、相同 PCM 数字回放前后对照保持待验。[WAV 和内存核验](wav-and-memory.json) · [后续验收项 #14](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/14)

联调程序已退出，试验模块和 overlay 已释放。板卡重启回到维护环境，FPGA Manager 为 `unknown`，SD 上的 `asr-lab-v1` 演示目录仍在。[释放](raw/board-unload.log) · [恢复检查](raw/board-poststate.log)

## 启动和取证修订

首轮联调录音产生了 305,835 样本的中文 final。原采集测试助手尝试逐条读取 `/dev/kmsg`，在驱动集中记录 224 个周期时遇到日志环覆盖，导致证据不全并阻止进入播报。核对真实 STOP 和 EOF 后释放了 MIC 模块。复跑使用语音测试模式，分别保存本轮 START 和时间戳匹配的 STOP，同时用采集适配器的逐周期读出、样本计数、EOF 与后台最终结果证明完整性。[首次诊断](bringup/first-diagnostic.log) · [安全释放](bringup/first-rx-cleanup.log)

## 复跑入口

- Linux ARM CMake 目标 `navigator_voice_lab` 由 `scripts/build/tts_demo.cmake` 定义。联调二进制使用 Cortex-A9 hard-float 工具链、P9-T02 匹配的 Sherpa TTS 库与 ORT，并复用 P8 的 `asr-sherpa-hybrid` 常驻程序和 `mic-live-stream`。[编译日志](build/build.log) · [应用清单](build/VOICE_SHA256SUMS)
- 在维护环境加载 P9-T04 联合镜像，准备冻结的 Huayan profile 和两套库。把应用包解到同一临时目录后，通过 `sh run_navigator_voice_lab.sh <bundle> <new-output> 2` 执行。主机在 `P9_MIC_STARTED` 行触发固定测试语音。[主机 UART 入口](build/run_uart_voice.ps1)
- `python tests/ps_only/voice/verify_navigator_voice.py <events.jsonl> --evidence-dir <new-output>` 核对独立证据。事件 JSONL 从原始 UART 文件提取带 `p9_t07.voice.v1` schema 的记录，所有原始采集文件、JSONL、日志和发送 WAV 保留在板测归档中。
