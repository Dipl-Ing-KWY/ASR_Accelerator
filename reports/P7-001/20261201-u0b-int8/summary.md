# U0b 同边界 CPU 主机预检

U0a eca2d54 固定的原始 ONNX 与两节点激活输入。用原图 MatMulInteger 节点、原始 S8 权重和 Zb 初始化值构造精确相同输入输出边界的 ORT CPU EP 小图。双线程、图优化全部开启，保存原图与投影小图的优化产物与哈希。两个原始输入以及交替 U8 A/Za 与独立 INT64 全值精确一致。各节点预热十轮，之后交错记录一百次调用。

同边界候选实际范围是量化 A/Za 输入到 INT32 输出，适用于评估不带 PL 的 CPU 内核。完整链路还需原图 CPU、替换图同边界 CPU 和 PL 三路，涵盖量化、反量化、状态及录音级吞吐。Windows x64 的初始样本用于预检。Navigator 板测复查见下节。

## 复跑

在隔离 worktree 运行。优化图产物在 build/u0b-cpu-probe，日志及逐次计时在 raw。

~~~powershell
$src='D:/Github_Project/ASR_Accelerator'
& "$src/build/host/m3_pc_venv/Scripts/python.exe" reports/P7-001/20261201-u0b-int8/raw/cpu_projection_probe.py --model "$src/model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/model.int8.onnx" --bundle "$src/build/tests/navigator-16x16-candidate" --out build/u0b-cpu-probe
~~~

## 100 MHz T5 联合仿真周期账本

Vivado 2025.2 联合 RTL steady/stress 各 48 work，通过独立数据文件的逐 beat 对照。bind 监控不改 RTL 和原 UAPI，按 START 后首拍至 DONE（含）采样。每 work 互斥相位闭合，复算为 195,696/244,703 拍，与 M6 报数逐项独立核对。现有工作窗之间另有 2,419 拍模拟寄存器操作间隔。每组/每作业的物理硬件测量仍待新候选和实板。

| 排他相位 | steady | stress |
|---|---:|---:|
| 仅装载 | 56,064 | 80,660 |
| 装载和 MAC 共同握手 | 70,656 | 61,156 |
| 仅 MAC 握手 | 3,072 | 12,572 |
| 排空 | 34,560 | 34,560 |
| 结果收集 | 12,288 | 12,288 |
| 回传（其余有 TX ready 或 valid） | 18,720 | 42,892 |
| 其余控制周期 | 336 | 575 |

两个窗口均 73,728 MAC vector fire 和 commit、18,874,368 有效 lane MAC。独立通道计数含 TX/RX/MAC 的 fire、背压与等待，具体见 raw/cycles.json。装载和排空可能同时发生，该表优先把这类周期归入排空。联合仿真初次检查时，USB 串口为空且 Vivado 报 JTAG 目标 0。

复跑沿用 T5 的 prepare_t5_xsim.py，build/u0a-int8-oracle 与原 T5 生成包，额外编译 raw/u0_t5_monitor.sv。用 raw/joint-fixture.json 的源清单执行 xvlog -sv、xelab tb_t5_projection_m6 -s u0b_t5 -timescale 1ns/1ps，然后 xsim --runall 传入生成的 packet=packet.hex、gold=golden.hex、schedule=schedule.txt，背压重复时追加 STRESS。连接 XSim 的首次监控尝试在 TX 字节采样断言失败，最终采用 T5 固定帧逐 beat 的 0xff 检查和 8 B 累计，并在全新仿真目录消除 bind 缓存。复算执行 python raw/check_t5_cycles.py ../20261201-u0a-int8/raw/ledger.json raw/steady.log raw/stress.log。


## Navigator 实板复查

用户确认上电后，JTAG 读到 XC7Z020 与 ARM DAP，COM6 返回 ARMv7l Linux 6.12.40。此前空串口及零目标保留为历史记录。T5 板端诊断的双投影完整 M6 共 310,082 拍，流式 30 次 Decode 累计 6,410,969 拍，48 work/Decode 对应三路物理 IRQ 各 1,440 次。相同输入和两线程条件下，原图 CPU 无 trace 开始至 final 为 28.093 s，T5 为 29.165 s。

ARM32 优化 ORT 单节点真实测试每点 100 个稳态样本。OUT p50/p95 为 5.808/5.921 ms，FFN3 为 1.542/1.591 ms，INT32 与冻结 Golden 逐项一致。优化图、原始纳秒值、IRQ 和流式结果保存在隔离 U6 worktree 的 reports/P4-003/20261201-u6-int8/raw/u6-int8-live-01.tgz，归档 SHA-256 0d75a3a97824223a5ea6f561194c5ab1ee5f877ca17751369251208f985cfb34。本报告 raw 保存测量程序、构建命令、串口和 JTAG 复查。

真实 HP0 MM2S/S2MM、不同 BTT、实麦及 CPU 并发矩阵仍待测。[CPU_CUSTOM 流式对照](cpu-custom-board-result.md)与初始多录音复跑已记录。

实板相同 30 Decode、38,350,080 B TX 和 1,474,560 B RX，按同启动实读 50 MHz M6 窗口归一化的聚合 payload 速率为 T5 0.311 GB/s、U6 0.329 GB/s。该区间包含计算与等待，只有成对全窗口数据。两方向分测、突发与有效 beat、音频/CPU 争用仍待测。账本见 [配对 payload 速率](raw/paired-m6-payload-rate.json)。

实读 100 MHz 的独立回放记录 T5 422,361 拍、U6 402,294 拍，同为 TX 1,278,336 B 和 RX 49,152 B，按整个 M6 窗口归一化的聚合 payload 速率分别为 0.314 和 0.330 GB/s。此窗口包含 PS 启动后等待输入、计算和排空。HP0 带宽结论仍以单向/双向实际有效 beat 和有压力场景为准。详见 [100 MHz 独立回放](../../P7-003/20261201-u8-int8-100mhz/summary.md)。
