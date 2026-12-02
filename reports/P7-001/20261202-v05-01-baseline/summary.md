# V05-01 合并基线、FCLK0 与全模型时间预算

V05-01 已领取。通过主机检查的部署候选和全模型 profile 初版已建立，板级基线冻结仍为 BLOCKED。起点为 GitHub `develop` 的 `a8032cfbe080ceba8645d3e12966170f2e3483f0`，计划 Git blob 为 `ccb5153b2663b3730bb3c77425b5a014303c7b5f`。PR #21 的合并提交至该起点仅有文档差异。仅使用 INT8、16×16、名义 100 MHz。候选 `deployable=false`。[计划](../../../docs/DEVELOPMENT_PLAN_V0.5.md) · [身份与测试清单](manifest.json)

## 合并后的启用矩阵

| 项 | V05-01 所见实际选择 |
|---|---|
| T1/T2/T4 历史路径 | T1 的 W4 控制分 bank、T2 的 `W4_NARROW_ACC` 和 T4 的 `W4_COMPACT` 都未进入 W8 T5。T5 透传的 `W4_COMPACT=0`，M8 的 `WEIGHT_MODE=0`、`W4_NARROW_ACC=0`。 |
| T3 | `build_navigator_m6_joint_probe.tcl` 的独立 `overlap_load` 仅接受 W8 fixture `0xf6001000`。T5 选自己的 M7 panel cache 路径。 |
| T5 | `generate_navigator_m6_joint_config.py --projection-t5-panel` 生成 fixture `0xf6051000`、BTT17、IRQ SPI 29/30/31、FCLK0 index 15。BD 校验 M6 BUILD `0xf6050001`、CONFIG `0xf6050301` 和 M3 的 16×16/K64/AXIS 8 B；profile 选择 `T5_PANEL_CACHE=1`。HIT/FILL 由 M3 cache ROM 和 PS 表绑定。HAL 的固定投影进入 RUN 0x20，再由 M5 逐 work 执行。 |
| U1 | 精确槽需构建定义 `ASR_U1_EXACT_TX_SLOTS` 和匹配的 T5 表。直接扫描已撤回，基线先保持精确槽关闭。 |
| U2 | 当前 Custom Op 默认走持久 pack；显式 `ASR_PROJECTION_LEGACY_PACK=1` 才走旧 pack。做旧 T5 对照必须记录该变量。 |
| U3/U4 | BTT17/BTT19 的 trial 与 r3 组生成器可复用；当前 M5/HAL/BD 未接生产 BTT19。U4 仍为独立软件账本与存储叶。 |
| U5 | M7 和 `navigator_projection_core` 的 `CONTINUOUS_K=0`，T5 BD 未覆盖该默认值。 |
| U6 | 当前 `axis_tx_packer.sv` 已默认使用两级 credit 和同步 RAM 预取，T5 接口处没有 U6 开关。当前默认 T5/U2/U6 组合与 53c3208 原 T5 板包身份不同。V05-05 单因素对照需显式绑定两种 packer 身份。 |

[BD 入口](../../../scripts/build/build_navigator_m6_joint_probe.tcl) · [M3 T5 生成器](../../../scripts/model_preparation/prepare_navigator_t5_panel.py) · [M5 dispatch](../../../ps/driver/asr_m6_joint_probe.c) · [HAL](../../../ps/pl_hal/linux_projection_backend.cc) · [U2 开关](../../../ps/ort_custom_op/fixed_projection_op.cc) · [U6 信用计数](../../../pl/rtl/dataflow/axis_tx_packer.sv)

## 本轮部署与运行时检查

- 使用 T5 的 `--t5-fclk100` 生成 Linux 时钟框架配置。DTBO 经 Vivado `dtc -@` 编译和反编译，仍为 BTT17，`clkc` fixup 绑定 FCLK0 index 15，速率 100,000,000 Hz。默认 T5 输出与改动前逐字节一致，评审也核对其余四种旧生成模式。错用新标志退出 2。反编译未合入基树的 overlay 时报告外部 phandle 解析告警。
- 新脚本在 provider 绑定后检查 live DT 的 FCLK0 指派、BTT17、父 PLL、分频和门控。在 `ASR_FULL_REPLAY_ARRAY_SIDE=16 ASR_FULL_REPLAY_T5_FCLK100=1` 的真实固定投影回放入口中，检查位于 insmod/DMA 前，正常卸载后再次检查。主机模拟接受 99,999,999 Hz，拒绝 50 MHz、未锁、旁路、复位、门控、非法读回、错误时钟索引以及缺 provider 或指派。历史检查脚本的旁路和未锁误放行已在主机复现。[模拟夹具](raw/clock-cases.sh) · [输出](raw/clock-cases.log)
- `ASR_CPU_BENCH_THREADS` 在初始化时独立于 `ASR_PROFILE_STREAM` 解析。未设置时为 1，显式 1/2 都记录线程配置，非法配置拒绝创建。Windows x64 用同一原图和语音文件执行 trace 开/关，三种有效配置的每对 stdout 哈希相同，非法 3 在两侧均退出 1。受影响 adapter 已用 Cortex-A9 hard-float 交叉编译，`readelf` 确认 ARM EABI5、ARMv7-A、NEON 和 VFP 参数。完整 ARM32 链接、板端运行与 CPU_CUSTOM 内外线程池确认待完成。[主机输出](raw/host-test.log) · [ARM32 编译输出](raw/arm-test.log)
- 独立验证复用 U0a 冻结 INT64 Oracle 和已生成的 M3 T5 表，并逐文件确认所编译的 RTL/TB 与 `a8032cf` 一致。Vivado XSim 2025.2 的稳态联合回放通过全部 48 work 和 12,288 个 INT32，TX/RX 为 1,278,336/49,152 B，M6 共 183,504 仿真周期。最小文件表仅纳入 T5 直接依赖。此轮证明合并后的稳态 T5 数值、包与退休路径。[独立运行清单](raw/t5-xsim-manifest.json) · [XSim 原始结果](raw/t5-xsim.log)

当前 Windows 未枚举到 Navigator 串口，也未发现连接的 JTAG USB 设备。未取得匹配的新整机路由/硬件部署身份，未更改板状态。当前 overlay、实际 FCLK0、三路物理 IRQ、正常停机和恢复，与同一 19.114667 s 录音的 CPU_ONLY、CPU_CUSTOM、T5 HYBRID 配对均保留 BLOCKED。旧回放的 28.193 s CPU、28.945 s T5 和最快候选 28.594 s 仍是历史筛选值。[历史实际 100 MHz 配对](../../P7-003/20261201-u8-int8-100mhz/summary.md) · [#20](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/20)

## 原图全模型 profile 初版与候选预算

对归档的 Navigator ARM32 原图 ORT 双线程 trace 重算同一时钟的 `model_run` 区间，输入为 P1-004 的 5.6115 s 录音。9 次 graph run 累计 12.754159 s，3,786 个优化后节点产生 34,074 条 kernel 事件。在该 trace 中，kernel 区间合并为 10.657438 s，无外层节点区间重叠，图内未被 kernel 区间覆盖的时间为 2.096721 s。内层 worker 活动出现在 34,073 条事件中。账本逐节点列调用次数、kernel 时间、名称、op、输入输出类型/shape 和 ORT 激活/参数/输出字节元数据。融合后不可见的静态权重尺寸、DDR 流量、尾 tile 和边界成本需以原始图映射与实际候选 M3 表补齐。[历史 profiler 环境](../../P1-004/20261122-navigator-b1/summary.md) · [逐节点账本](raw/ort-cpu-wall.json.gz)

| 原图优化边界 | 排他图时间 | 图内占比 | 图内 10× Amdahl | 图内理想上限 |
|---|---:|---:|---:|---:|
| OUT 和 FFN3 / 两个融合整数核 | 0.141000 s | 1.106% | 1.010× | 1.011× |
| 全部 218 个整数 MatMul 相关优化核，含双投影 | 2.392474 s | 18.758% | 1.203× | 1.231× |
| 全部卷积核 | 1.984869 s | 15.563% | 1.163× | 1.184× |
| 整数 MatMul 与卷积合计 | 4.377343 s | 34.321% | 1.447× | 1.523× |

预算按 `1/(1-p+p/s)` 计算，以上 p 的分母是该历史 trace 图墙钟。19.114667 s 工作负载的端到端非重叠临界路径占比仍为 TBD，需要同边界配对或受控消融。2× 若局部加速 10×，至少需覆盖 55.56% 的临界路径；历史数据提示双投影主要用于打通组执行与 PS 热路径，1.05× 的系统筛选还需要更高的可获利覆盖。以历史 28.193 s 分母估算，1.05× 需总时间不超过 26.850 s，较历史最快 PL 结果再减少约 1.744 s。

1. **先收口 OUT/FFN3 路径。** 这是已有独立 Golden、固定表和 BTT19 草案覆盖的双投影。用 V05-02/03 测构包、调度、DMA、结果回收与完整调用的净收益。CPU_CUSTOM 小图的量化 A/Za→INT32 和完整调用分别归因，内外会话各记线程池。
2. **优先筛同构 FFN。** `/feed_forward3/out_proj_1/MatMul_quant` 的观察 shape 与 FFN3 同为 M32/K640/N192，9 次累计 37.820 ms。随后筛 `out_proj_3`、`out_proj_10` 的 M16/K960/N256，各为 34.800/34.705 ms。现有接口仅白名单固定节点，其他节点的复用、边界字节、尾 tile、状态依赖、完整 CPU/PL 成本均待逐项确认。
3. **并行判断剩余 CPU 热点。** 四个最大单节点为卷积，`/pointwise_conv1/Conv` 0.429206 s、`/pointwise_conv2/Conv` 0.409292 s、`/Conv` 0.362468 s、`/conv/conv.7/Conv` 0.339020 s。Pointwise Conv1 先依据 #11 的既有回退和全调用成本评估，剩余卷积及 Log/Exp 优先归因 CPU 融合与线程开销。此轮提供排序，节点放行依赖 V05-02/03 同边界实测。[#11](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/11)

## 复跑与交接

在仓库根执行下列主机检查，输出置于一个新目录。主机档案记录了 Windows 编译、链接和执行的原始退出结果。

```powershell
python scripts/model_preparation/generate_navigator_m6_joint_config.py --projection-t5-panel --t5-fclk100 --output-dir build/v05-t5-clock
dtc -@ -I dts -O dtb -o build/v05-t5-clock/panel16-fclk100.dtbo build/v05-t5-clock/navigator-projection-replay.dtso
python scripts/verification/profile_ort_cpu_wall.py reports/P1-004/20261122-navigator-b1/profile/ort-intra2_2018-03-09_13-29-59.json --out build/v05-t5-clock/ort-cpu-wall.json
dash reports/P7-001/20261202-v05-01-baseline/raw/clock-cases.sh tests/dma/board/check_navigator_t5_fclk100.sh
```

取得板卡和匹配包后，由单一 owner 先核对 route、bitstream、模块、provider、模型和 overlay/hash，再安装已验证的 overlay。板包需带入时钟检查脚本和上述带门控的回放入口，运行日志记录 insmod 前与正常卸载后的实读。HYBRID runner 在启用 M5 前同样须将时钟检查接入部署链。T5 当前集成基线冻结后方可释放 V05-02 实施、V05-03 pack 和 V05-06a。冷启动/重启/反复重载、#10 overlay 专项及正式 BENCH 留在 deferred_tests。[BTT19 审查](../../P7-002/20261202-v05-02-contract/summary.md)
