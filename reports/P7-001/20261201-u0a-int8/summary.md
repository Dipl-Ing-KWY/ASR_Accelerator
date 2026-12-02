# U0a INT8 主机基线与交接

计划 main 提交 55d0b34d2f488c1f41025359708531b45d8c530e，文档 blob d15d1529ce9067fba5e7e573ad63723e09020a06，版本 2.0。实现冻结于 53c3208664c4cd798eaae8079f2c6589ed9feb2d，与远端 T5 分支尖端一致。固定 Navigator XC7Z020、16×16、100 MHz、Simple DMA BTT17、ORT 双线程、T5 HYBRID。历史板测的物料身份、输入 PCM、模型与驱动见[原始件](../../P7-001/20261129-t5-streaming-profile/raw/board-kit-t5-stream-profile-02.sha256)、[快照](../../P7-001/20261129-t5-streaming-profile/raw/verification-snapshot.json)和[板测报告](../../P7-001/20261129-t5-streaming-profile/summary.md)。

## 主机通过

从 T0a 冻结原图输入与输出复跑 T5 独立判据。使用 INT64 计算 (U8 A − 动态 Za) × S8 B，按 tile 行优先逐项精确检查 INT32。缓存身份与退休检查覆盖 13 种负例。M3 生成包逐字节匹配独立 TX 与 RX，经重排核对两个 32×192 行优先结果。48 个 work，4 FILL、44 HIT，TX 1,278,336 B，RX 49,152 B，73,728 有效 K 向量，18,874,368 MAC，最低 TX 159,792 个 64 位 beat。固定计划中 T5 的 195,696/244,703 拍是已有稳态/背压 M6 联合仿真窗口。流式证据接受和拒绝回归 5 项通过。原始命令、输入哈希、算术及账本均见 [raw](raw)。

## 测量边界和后续门

- 固定各层父子窗口。PS 从 Custom Op 进入到输出发布，记录 lookup/init/weight/dynamic/pack/HAL 与 ioctl。内核分别记录用户快照、staging/verify、prepare/submit/issue、IRQ/回调、readback、ACK、重排。统计 doorbell、BD 与物理 IRQ 各自计数。
- M6 work 从 START 接收到末笔结果握手，分别记录 group/job 边界及间隙。正交统计输入和输出 fire/blocked/idle、参数/A/B 字节与实际 MAC fire/有效 lane。互斥归因为不活动、仅装载、仅计算、装载计算重叠、排空、结果收集或回传。流水重叠计数单列。新增计数接口需冻结 ABI，采用 64 位一致快照，区间差按模 2^64，复位/清零存在 epoch 边界。
- 本轮 Windows 能运行 Python 与 Vivado 2025.2 仿真工具。串口枚举为空，未运行当前板测、物理 IRQ、HP0 双向/真实 feeder/并发带宽。U0b 同边界 CPU_CUSTOM、优化图核对与多语料 trace-off/归因等待独立执行。历史板测 T5 Decode 27.234301 s、原图 CPU 26.094596 s，保留其单录音适用范围。
- U1 对应基线 15.497 ms/Decode，目标 ≤1.55 ms。同等保护、停写和恢复为硬门。U2 对应基线 10.483 ms/Decode，目标 ≤2.10 ms。逐字节 T5 FILL/HIT 以及交替动态 A/Za 必须保持。新候选 deployable=false。
