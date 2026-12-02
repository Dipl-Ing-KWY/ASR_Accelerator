# Issue #15 · 常驻识别器预热与实麦验收

2026-11-27，领航者 XC7Z020 / PetaLinux ARM32，P8-S04 固定模型，双线程 `CPU_ONLY`。同一次板卡上电内恢复 COM3 控制台、安装应用包并重新启动板端应用。Boot ID `2d35ee6b-a7f8-429b-b91e-e63396be35d5`。代码基准 `21a4e340f35a7ee39f32629f23407c461e898592` 加本地补丁，规格 09A v0.2，验证项 `T-SER-06`。应用包 SHA-256 `7bc144e2adfea69635204a585fc99354c9a55a5bd423e7e5f6c7ab5f1e0fb811`。

识别器只在进程 `2432` 启动时初始化一次，用时 **16.800 s**，然后发布 warm-ready。预热前与预热后、首轮点击前均无 `/dev/asr-mic-live`，HP1 中断未注册，没有采集启动记录或音频文件。首、次轮分别创建 stream 1 和 2，创建到就绪分别为 5.0 ms 和 6.5 ms。识别器进程 PID 和进程启动时刻一致，两轮健康完成后各剩 4 个文件描述符，RSS 均为 71,248 KiB，预热空闲时为 70,064 KiB。 [启动证明](raw/warm-before-first-click.log) · [首轮资源](raw/board-s1.log) · [后续轮资源](raw/board-s2.log)

| 测量点 | 首轮 `s1` | 后续轮 `s2` |
| --- | ---: | ---: |
| PC 点击 → 板端确认 | 0.141 s | 0.141 s |
| 板端接受 → DMA `START` | 3.141 s | 3.150 s |
| PC 点击 → DMA `START`，上下界 | 3.141–3.282 s | 3.150–3.291 s |
| PC 点击 → 首个有效 DMA period，上下界 | 3.227–3.368 s | 3.235–3.376 s |
| PC 点击 → 首条非空预览 | 9.859 s | 9.844 s |
| PC 点击 → final | 31.984 s | 32.047 s |

`START` 取自内核日志中的采集 GO 之前，首个有效 period 取 `seq=0 valid=1`。板端各事件用同一单调时钟。PC 点击与 ACK 用 PC 单调时钟，板端接受请求位于这两者之间，因而表中跨设备时延用区间表达。上次冷加载识别器用时 16.646 s，独立重跑本次仍逐轮执行的 SHA-256 检查耗时 2.92 s，其中模型、tokens、ORT 库占 2.68 s。 [联合验收](raw/verification.json) · [校验计时](raw/checksum-timing-and-sd.log) · [旧版冷启动记录](../20261127-workbench-followup/summary.md)

两段不同语音经扬声器播给板载麦克风。每轮实测 224 次 HP1 中断并安全停止，各处理 305,835 个模型输入样本。两轮 PCM 和定稿分别不同，使用原应用包的双线程冷加载路径回放各自原始 PCM 后，定稿分别逐字相同。每轮 PC 实际收到一次 final。另使用不存在的 warm socket 验证采集失败，返回非零且没有打开麦克风、生成 PCM 或启动 DMA，驱动模块随后已卸载。 [首轮 GUI](raw/gui/s1/result.json) · [次轮 GUI](raw/gui/s2/result.json) · [冷回放](raw/cold-replay.log) · [故障取证](raw/failure-before-capture.log)

构建和复跑入口为 `scripts/build/build_p6_002_navigator_runtime.ps1 -RunId p8-issue15-warm-r3`、`scripts/build/build_serial_prototype.sh` 和 `tests/end_to_end/serial_app/test_navigator_gui_board.py`。证据运行 `python tests/end_to_end/serial_app/verify_navigator_warm_evidence.py reports/P8-S04/20261127-issue15-warm/raw --samples 305835 --periods 224 --period-samples 4096`。ARM32 构建、两个板端 Shell 脚本语法检查、Python 静态编译和 22 项 Windows host 回归通过，1 项 POSIX PTY 跳过。没有进行整板断电或在途 DMA 故障注入。原 `BOOT.BIN`、`boot.scr`、`image.ub` 的 SHA-256 一致，旧应用包保留在 SD 的 `asr-lab-v1-cold-backup`。应用和识别器保持运行，COM3 等待连接，COM4 可维护。 [构建](raw/runtime-arm-build.log) · [最终适配器构建](raw/mic-final-build.log) · [最终板端状态](raw/final-board-status.log)
