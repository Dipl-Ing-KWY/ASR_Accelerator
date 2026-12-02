# 16×32 W4A8 三拍流水频率实验

目标器件 `xc7z020clg400-2`，12 行 DSP，W4 双路模式，`MAX_SLICE_K=64`，`MAX_TOTAL_K=4096`，32 位累加，`deployable=false`。先以 6.250 ns 综合，再扫描更紧的时钟约束。[RTL 输入哈希](raw/inputs.json) · [综合脚本](raw/synth_route_pipeline.tcl)

## 数据通路

- 首片合法请求握手后寄存清零。下一拍阵列清空旧值，同时可接收第一个 MAC。非法描述符只在阵列已排空的状态接收，故对应校验从累加器写使能路径移除。取消和坏 MAC 仍抑制同拍旧乘积累加。
- W4 有符号权重的零点固定为零，省去该模式的通用 B 零点减法。配对 DSP 输入由 5 位计算和位拼接构造。130,816 组激活与 W4 权重配对穷举全部通过。
- 160 MHz 试验显式选择 `W4_EXTRA_PIPELINE=1`。校正后的 13 位贡献可独立寄存，合法 MAC 比原先多一拍提交，连续接收仍为每拍一个 K 向量。每个 K 片的最后一项排空多一拍。[W4A8 合同](../../../docs/spec/implementation/M8_W4A8_BROADCAST_CANDIDATE.md)

原两拍配置仍为默认。13 组传统模式行为回归通过。上一版候选的 160 MHz 实现报告为物理比较基线。[原版布局布线](../20261128-m8-clock-validation/summary.md)

## 第一轮综合与验证

Vivado 2025.2 的 160 MHz 综合得到 WNS +0.716 ns、WHS +0.257 ns，使用 26,544 LUT、25,594 FF 和 192 DSP48E1。该配置最慢路径从 `total_k_q_reg[3]` 到 `accepted_count_reg[0]/R`。数据延时 5.036 ns，其中 Vivado 估算的互连延时 3.049 ns。[时序](raw/m8_timing_summary.rpt) · [建立路径](raw/m8_timing_paths.rpt) · [资源](raw/m8_utilization.rpt)

同一综合检查点的内部时序扫频在 175 MHz 得到 +0.180 ns，180 MHz 得到 +0.022 ns，181 MHz 得到 −0.009 ns，185 MHz 得到 −0.129 ns，200 MHz 得到 −0.534 ns。最高通过采样点为 180 MHz，裕量为 22 ps。扫频只更改分析时钟约束。[扫频记录](raw/sweep/sweep.tsv) · [扫频脚本](raw/sweep_pipeline_checkpoint.tcl)

16×32 的四个真实 work 在稳态和周期背压下分别完成 2,048 项整数 Golden 比对。稳态耗时 3,285 / 3,286 / 1,242 / 1,242 拍，总计 9,055 拍，比原两拍方案多 96 拍，与 96 个 K 分片对应。周期背压总计 21,719 拍。独立定向试验通过两种 W4 模式的 D=2、D=3，验证首拍接收、续片保留、DSP 和 LUT 对齐，以及取消或非法 MAC 与旧贡献同拍到期的冲刷。[稳态回放](raw/replay/steady.log) · [背压回放](raw/replay/stressed.log) · [独立验证](raw/independent/summary.md)

## 第二轮 185 MHz

继续对最慢路径拆分控制。接收和提交计数在分片握手时清零，计数器复位无需等待描述符合法性判断。`MAX_SLICE_K=64` 的计数器和本片 K 上限改用 7 位，16 位观察端口保持零扩展。独立计数过程保留取消、非法 MAC、计数累加与提交边沿。[第二轮输入哈希](raw/count185/inputs.json)

185 MHz 重新综合首次得到 WNS −0.850 ns、WHS +0.246 ns。最慢路径从 `accepted_q_reg[0]` 经 `mac_ready` 的大小比较和 `flush_mac` 到 FSM 触发器。数据延时 5.757 ns，其中互连估算 4.175 ns。随后锁存本片最后一个 MAC 索引，由状态退出严格限制接收数量，去除 `mac_ready` 中重复的阈值比较。结束接收和结束提交均用当前索引判断，移出逐拍加一进位。[第一次 185 MHz 时序](raw/count185/m8_timing_summary.rpt) · [最慢路径](raw/count185/m8_timing_paths.rpt) · [末项索引快照](raw/count185r2/inputs.json)

末项索引版在 185 MHz 得到 WNS −0.257 ns、WHS +0.249 ns，建立失败端点从 417 降到 6，全部位于 FSM。稳态及背压回放保持第一轮周期。独立定向测试确认最后一个 MAC 之后撤销 `mac_ready`，其后的非法多余向量不算握手，也不置故障。[末项索引版时序](raw/count185r2/m8_timing_summary.rpt) · [最慢路径](raw/count185r2/m8_timing_paths.rpt)

## 第三轮 190 MHz

针对剩余的 FSM 端点，将 sticky fault、提交有效位与状态更新拆成独立寄存过程。只有合法描述符才能更新上下文。故障边沿继续封闭握手、清计数、清提交管线和禁止旧乘积累加。内部 FSM 无需由组合校验信号同拍复位，已撤销的上下文通过 sticky fault 报告静止。复位恢复 IDLE 并清故障，取消恢复 IDLE 并保留已有故障。[第三轮输入哈希](raw/state190/inputs.json)

拆分后 190 MHz 的最慢建立路径回到描述符校验至结果坐标复位，WNS −0.394 ns。加入 `W4_TILE_PIPELINE=1` 后，描述符的四组校验与 K 终值在正式握手前一拍寄存。该轮 190 MHz WNS 为 −0.008 ns、WHS +0.249 ns。瓶颈转至 B 操作数寄存器经拼接到 DSP48E1 输入。独立验证确认预检、合法和非法请求握手、预检取消/复位，以及续片身份和 K 基址错误。真实工作回放保持 D=3，稳态比上一轮每个分片多等一拍。[状态拆分](raw/state190/m8_timing_summary.rpt) · [描述符预检时序](raw/tile190/m8_timing_summary.rpt) · [最慢路径](raw/tile190/m8_timing_paths.rpt)

## 第四轮配对权重寄存

沿用三拍和描述符预检候选。每对 B 权重只打包一次，与 A 在同一边沿寄存并广播给配对 DSP。移除配对权重寄存器与 DSP 之间的拼接运算。单路、未配对尾列保持原有时序。[第四轮输入哈希](raw/pack200/inputs.json)

200 MHz 独立综合通过，WNS +0.082 ns、WHS +0.249 ns，使用 26,905 LUT、25,380 FF、192 DSP48E1。综合最慢路径为 `tag_q_reg[3]` 经 MAC 身份校验至 `accepted_q_reg[0]/R`，数据延时 4.420 ns。配对 DSP 打包逻辑现在属于操作数输入路径。独立核内部综合时序需与实际供数的输入路径和板级时钟一起复核。[200 MHz 时序](raw/pack200/m8_timing_summary.rpt) · [最慢路径](raw/pack200/m8_timing_paths.rpt) · [资源](raw/pack200/m8_utilization.rpt)

对同一综合网表扫频，160 MHz 为 +1.332 ns，195 MHz 为 +0.210 ns，203 MHz 为 +0.008 ns，204 MHz 为 −0.016 ns，210 MHz 为 −0.156 ns。203 MHz 是独立综合网表通过的最高采样点。[扫频记录](raw/pack200/sweep/sweep.tsv)

四个 16×32 真实工作在稳态和周期背压下均逐项匹配 2,048 个 Golden 结果，周期与描述符预检版相同。稳态为 3,323 / 3,324 / 1,252 / 1,252 拍，总计 9,151 拍。定向验证覆盖每拍变化的权重、奇数尾列、DSP 与 LUT 行对齐、两拍/三拍提交和描述符预检，配对乘法 130,816 项穷举通过。[稳态](raw/pack200/steady.log) · [背压](raw/pack200/stressed.log) · [独立核验](raw/pack200/independent/summary.md) · [配对穷举](raw/pack200/pair.log)

同一网表按 160 MHz 重新布局布线，WNS −0.578 ns，WHS +0.098 ns，40,510 个可布线网络均完成。与原先的 −2.012 ns 相比改善 1.434 ns。最慢路径从 `accepted_q_reg[3]` 经两个 `CARRY4` 和冲刷逻辑到阵列累加器使能，数据路径 6.618 ns，其中布线 5.062 ns。[布线时序](raw/pack200/routed160/routed_timing.rpt) · [布线状态](raw/pack200/routed160/route_status.rpt) · [最慢路径](raw/pack200/routed160/routed_paths.rpt)

Vivado 在该检查点的布线后 `AggressiveExplore` 物理优化过程中访问异常退出。优化前检查点与报告已完整保存。[物理优化日志](raw/pack200/physopt160-console.log)

## 第五轮 MAC 序号比较

仅在三拍 W4 数据通路，将 16 位序号相等检查拆为 6 组独立归约，每组比较至多 3 位对，适合单个 LUT6。检查完整 16 位，非法序号仍触发同拍冲刷，连续输入的 MAC 速率和流水提交偏移不变。[第五轮输入哈希](raw/lut205/inputs.json)

205 MHz 综合 WNS −0.040 ns、WHS +0.249 ns，资源为 26,901 LUT、25,375 FF 和 192 DSP48E1。综合最慢路径仍是标签至计数器复位。独立测试确认仅高位不同的序号 `0x0100` 在合法握手时触发故障并抑制输出，复位后仍能正确提交。[205 MHz 综合](raw/lut205/m8_timing_summary.rpt) · [资源](raw/lut205/m8_utilization.rpt) · [独立核验](raw/lut205/independent/summary.md)

160 MHz 布线 WNS −0.310 ns、WHS +0.098 ns，全部 40,534 个可布线网络已完成。违例端点从预打包版 3,816 降至 288。最慢路径已从序号转至 `tag_q_reg[3]`，通过三个 `CARRY4` 到阵列累加器使能。对布线后检查点仅更改内部时钟约束，152 MHz 的 WNS 为 +0.019 ns，153 MHz 为 −0.024 ns。这个区间是该检查点的内部时序边界。[布线报告](raw/lut205/routed160/routed_timing.rpt) · [最慢路径](raw/lut205/routed160/routed_paths.rpt) · [布线后扫频](raw/lut205/routed_sweep/sweep.tsv)

## 第六轮 MAC 身份比较

把标签、分片号和序号的完整 64 位扩展到同一组并行 LUT 比较结构，不改接收或提交周期。三个字段分别注入错误，均在握手边沿触发故障和冲刷，复位后可从新首片继续。以 210 MHz 综合，并在同一网表通过 160 MHz 综合检查后进行同约束的实际布局布线。[第六轮输入](raw/identity210/inputs.json) · [构建入口](raw/synth_identity_pipeline.tcl)

210 MHz 综合 WNS −0.622 ns。160 MHz 综合筛选 WNS +0.866 ns，布线后为 −0.332 ns，失败端点 776 个。最慢路径转为分片号寄存器至累加器使能，布线占数据路径 85.7%。四个真实工作与独立故障试验均通过。工作树选回第五轮仅拆分序号的 RTL，已核对其哈希与第五轮综合、布线和真实工作回放一致。[210 MHz 综合](raw/identity210/m8_timing_summary.rpt) · [160 MHz 布线](raw/identity210/routed160/routed_timing.rpt) · [路径](raw/identity210/routed160/routed_paths.rpt) · [独立核验](raw/identity210/independent/summary.md)

## 当前候选及板级状态

当前三拍、预检和预打包候选按每拍一个 K 向量运行。4 个冻结 work 稳态 9,151 拍，相对原始两拍版的 8,959 拍多 192 拍，对应两项流水设置各增加每片一拍的等待。高频 VIO 工程支持 160–200 MHz 的多个 MMCM 频点和两个显式流水选项。板级 bitstream、板上最高可用频率、稳定运行和端到端吞吐仍待验证。[板测入口](../../../docs/verification/PL_BOARD_SMOKE.md) · [时序追踪 #17](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/17)

最佳 160 MHz 布线 WNS 从原版 −2.012 ns 改善至 −0.310 ns，仍有 288 个建立违例端点。对该检查点执行布线后 `AggressiveExplore`，Vivado 在优化关键网络时访问异常退出，未产生新的检查点。原布线报告与物理扫频仍有效，160 MHz 板级验收未启动。[布线后优化日志](raw/lut205/physopt160-console.log)
