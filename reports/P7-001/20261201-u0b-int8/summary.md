# U0b 同边界 CPU 主机预检

U0a eca2d54 固定的原始 ONNX 与两节点激活输入。用原图 MatMulInteger 节点、原始 S8 权重和 Zb 初始化值构造精确相同输入输出边界的 ORT CPU EP 小图。双线程、图优化全部开启，保存原图与投影小图的优化产物与哈希。两个原始输入以及交替 U8 A/Za 与独立 INT64 全值精确一致。各节点预热十轮，之后交错记录一百次调用。

同边界候选实际范围是量化 A/Za 输入到 INT32 输出，适用于评估不带 PL 的 CPU 内核。完整链路还需原图 CPU、替换图同边界 CPU 和 PL 三路，涵盖量化、反量化、状态及录音级吞吐。Windows x64 的样本只用于预检，Navigator ARM32 的 CPU、HP0 和并发均未测。这次 BOARD/PERF 发布门 BLOCKED，USB 串口本机枚举为空。

## 复跑

在隔离 worktree 运行。优化图产物在 build/u0b-cpu-probe，日志及逐次计时在 raw。

~~~powershell
$src='D:/Github_Project/ASR_Accelerator'
& "$src/build/host/m3_pc_venv/Scripts/python.exe" reports/P7-001/20261201-u0b-int8/raw/cpu_projection_probe.py --model "$src/model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/model.int8.onnx" --bundle "$src/build/tests/navigator-16x16-candidate" --out build/u0b-cpu-probe
~~~
