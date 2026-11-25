# P3-005 独立 Audio SG 合成 PCM 板测通过

领航者 XC7Z020 和 Linux `6.12.40-xilinx-g31626ef92ff1`，测试配置 `m5-audio-sg-board-synthetic-v1`，`deployable=false`。修正 S2MM 状态流配置后，`AUDSG20261124C2` 和干净启动后的 `AUDSG20261124FINAL` 均通过独立用户态验收。两轮均执行三批、六条 SG 描述符，实际收到 384 个 PCM 样本，共 1,536 字节，逐字节匹配预期。每轮 Linux IRQ 44（GIC 64）从 0 增至 3。[复跑原始日志](raw/final-target.log) · [构建和证据清单](manifest.json)

| 测试行为 | 实板观察 |
|---|---|
| 第一批两条描述符后的有限背压 | 源停在 132 个已握手数据拍、2 个完整包。C2 和 FINAL 的两次稳定状态读回分别间隔约 2.24 ms 和 4.96 ms。 |
| 再挂两条描述符 | 续用同一 GO。epoch 1 正常结束于 256 拍、4 包，无第二次 GO。 |
| 跨 epoch 租约 | slot 0 重挂被拒。该 slot 的旧 lease 贯穿第二批、停止与复位、新 epoch 数据，三次实际 payload 均逐字节相同。 |
| 新 epoch 首包 | 重新申请同一 DMA provider，两个 period 从 sequence 0 起交付，使用新 seed，源正常结束于 128 拍、2 包。 |
| 停止与释放 | 两轮均有源停发、S2MM HALTED、实际 IRQ 和回调同步、源局部复位证据。最终所有 DMA/lease 引用和缓冲区账本归零，模块正常卸载。 |

`hw3` 的 AXI DMA 只启用 S2MM SG，显式关闭 Status Stream 和 RxLength 状态输入。生成后的 VHDL 读回与设备树匹配。描述符与 PCM 经过独立 HP1，控制使用 GP0。XC7Z020 的 100 MHz 测试时钟实现结果为 setup WNS `+0.389 ns`、hold WHS `+0.042 ns`，无布线错误。Vivado 在 bitstream 写入完成并打印成功标记后退出时返回 Windows `-1073741819`。验收保留了实现报告、生成标记、bit/bin 哈希和实际板测。[首轮配置问题](../20261124-audio-sg-status-stream-diagnosis/summary.md) · [时序报告](raw/implemented_timing.rpt) · [板级测试包](../../../artifacts/board/20261124-p3-005-navigator-audio-sg/p3-005-audio-sg.tgz)

本次完成 T-DMA-03/04 的独立合成 SG、所有权、背压和停止子项。真实 MIC 录音、短 TLAST 的非零 residue、持续补链及与加速器并发的联合覆盖仍待验证。48 kHz 是合成 metadata 标签，时钟、period 和池容量按实验配置记录。[真实 MIC 有限录音合同](../../../docs/spec/implementation/M1_M5_P2_004_MIC_BOARD.md)
