# V05-04 U4 单 B bank 离线交付

基线为 `develop` `4f3025799544900022f6c38c9523c648c648a224`。继承 U4 数学 oracle、两 A panel 和单 B 存储叶。新 U4 v1 使用独立 selector、32 B `ASR4` 组头和可信 generation。每个投影 2 组，每组按 N→M→K 处理 12 个 tile。M7 只有收到第一组的可信 ACK 后才允许同一投影和 generation 复用 A，第二组结束后使之失效。单 B bank 由同一 N 的两个 M tile 使用，完整退休后覆盖。[接口及资源选型](../../../docs/spec/implementation/M7_U4_AB_GROUP_V1.md) · [历史 U4](../20261201-u4-int8/summary.md)

| 投影 | 组 0 TX（B） | 组 1 TX（B） | 每组 RX（B） |
|---|---:|---:|---:|
| OUT | 311,328 | 233,504 | 12,288 |
| FFN3 | 81,952 | 61,472 | 12,288 |

有效 A+B 为 688,128 B，组头 128 B，无 padding。四组 TX 688,256 B，比旧 BTT19 的 1,278,336 B 少 46.16%。总 RX 49,152 B。独立主机核验从真实 A/Za、模型权重和冻结 Golden 比对最终 packet 字节、N-major 的 48 tile 和两张重排后的完整矩阵。历史 oracle 仅用作独立参考。

技术审查按 M00-TM-007 补上 STOP 排空。组内背压保留 pending 操作数，故障或取消后接受在途输入并直接丢弃。ACK 和新请求保持关闭，首错保留至可信所有者完成停机隔离后复位。定向仿真检查错误 KEEP、过期组头 generation、未获授权和重复第二组、故障或取消时的待传 beat、无 RAM 写及协调复位。[公共接口 §9.3](../../../docs/spec/00_INTERFACE_CONTRACT.md#93-事件优先级与取消边界)

两次 XSim 均逐字匹配真实 M8 的 48 tile、12,288 个 INT32，`xvlog`、`xelab`、`xsim` 退出码均为 0。带人工背压的回放观察到 39,823 个操作数停顿拍和 1,021 个结果停顿拍。无人工背压时四组共 209,032 拍，按 100 MHz 为 2.09032 ms，有效 K 拍比为 35.27%。计时包含 K64 分片、结果握手和测试 ACK，范围为 M7 到 M8 的离线接缝。串行下界为 1.59760 ms，单 B 候选用作对照。[带背压原始日志](raw/xsim-stalled-simulation.log) · [无人工背压日志](raw/xsim-unstalled.log)

XC7Z020 的 M7 叶 OOC 推断 46 RAMB36、2 RAMB18、746 LUT、633 FF、0 DSP。10 ns 约束下内部路径 WNS +2.588 ns、WHS +0.258 ns，TNS、THS 均为 0。OOC 未绑定整机时钟树和 I/O 约束。[综合资源](raw/ooc-utilization.rpt.gz) · [内部路径报告](raw/ooc-timing.rpt.gz) · [证据清单](manifest.json)

复跑使用 Vivado 2025.2，输出目录须为新目录。独立主机步骤和日志绑定见清单。

```powershell
python scripts/model_preparation/generate_u4_ab_group_profile.py --out-dir build/u4-profile
python scripts/verification/prepare_u4_ab_group_vectors.py --oracle-dir reports/P7-001/20261201-u2-t5-byte-02/oracle --out-dir build/u4-fixture
python scripts/verification/run_u4_ab_group_xsim.py --profile-dir build/u4-profile --fixture-dir build/u4-fixture --out-dir build/u4-replay
python reports/P4-003/20261202-v05-04-u4/raw/check_u4_packets.py --fixture-dir reports/P7-001/20261201-u2-t5-byte-02 --oracle-dir reports/P7-001/20261201-u2-t5-byte-02/oracle --packet-dir build/u4-fixture --rx-dir build/u4-fixture --out build/u4-reference.json
```

叶综合从新的 build 目录调用 `vivado -mode batch -source <repo>/scripts/build/synth_m7_u4_ab_group_feed.tcl -tclargs <repo>/build/u4-profile/m7_u4_ab_group_pkg.sv`。M6/M5 绑定、真实 S2MM 输出帧、私有结果到 HAL 发布、整机 route、实际 HP0/物理 IRQ 和 CPU 端到端配对均待后续，候选 `deployable=false`。单 B 串行用于评估存储和接口。双 B 或 K-slice 重叠待 V05-06a 和整机资源证据决定。[剩余风险 #23](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/23)
