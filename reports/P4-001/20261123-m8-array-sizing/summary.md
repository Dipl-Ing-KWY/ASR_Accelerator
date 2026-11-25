# XC7Z020 M8 阵列尺寸评估

2026-11-23 · P4-001 预研 · M7/M8 · `deployable=false`

**首轮集成建议采用 8×8 DSP 映射。** 它把每方向 DMA 包数降到 4×4 的四分之一，把有效 A/B 搬运量减半。16×8 作为后续吞吐候选，DSP 占用和每拍供数要求更高。

以 P1-005 已验证的两个整数投影各调用一次为比较单位。矩阵均为 `M=32, N=192`，K 分别为 2432 和 640。继续使用输出驻留、每个 work 做完 K 归约、每片最多 64 个 K 项，以及 INT32 输出。实验尺寸覆盖 4×4、8×4、8×8、16×4、16×8。[双投影结果](../../P1-005/20261123-dual-projection/summary.md) · [M8 原型接口](../../../docs/spec/implementation/M8_SYSTOLIC_PROTOTYPE.md)

## 搬运模型

公共接口 M00-IF-009 规定一个 work 对应一个 MM2S 包和一个 S2MM 包。K 分片依次装入这个 MM2S 包。M5 在同一逻辑 job 中顺序执行所有 work，AXI burst 数、DMA 描述符数以及用户态 submit 数各有自己的计数口径。当前 V1 在不同 work 中重复装载 A/B，且各候选尺寸均整除 M 和 N。[公共接口](../../../docs/spec/00_INTERFACE_CONTRACT.md#m00-if-009) · [M5 执行流程](../../../docs/spec/implementation/05_SHARED_MEMORY_DMA_IMPL.md#m5-s05)

| M8 行×列 | 两算子 work | 双向包数 | 两算子 MM2S 有效 A/B 数据 | 最大输入包载荷 | 理想 M8 周期 |
|---|---:|---:|---:|---:|---:|
| 4×4 | 768 | 1,536 | 9.000 MiB | 19 KiB | 1,339,392 |
| 8×4 | 384 | 768 | 6.750 MiB | 28.5 KiB | 712,704 |
| 8×8 | 192 | 384 | 4.500 MiB | 38 KiB | 380,928 |
| 16×4 | 192 | 384 | 5.625 MiB | 47.5 KiB | 399,360 |
| 16×8 | 96 | 192 | 3.375 MiB | 57 KiB | 215,040 |

每算子 `works=(M/R)×(N/C)`，每包 A/B 载荷为 `K×(R+C)` 字节。两算子共返回 48 KiB INT32 输出。包长模型省略参数、对齐、描述符、驱动复制和 DDR 侧开销，实际单包容量需与 P3-001 查询结果核对。[逐算子计算结果](analytical_model.json)

理想 M8 周期以本地存储可每拍提交一个 A/B 向量、结果无背压为前提。单 work 包含 `K + ceil(K/64)×(R+C) + R×C` 个周期。每片的 `R+C` 包含错拍排空 `R+C−2` 和两个握手，尾部结果按一拍一个输出。该模型省略 M7 加载、DMA 及 PS 开销。8×8、16×4、16×8 分别需要 M7 每拍为 M8 提供 16、20、24 个原始 A/B 字节。

在相同 64 个 PE 下，8×8 与 16×4 的 work 数相同。8×8 减少 20% 的 A/B 总载荷，单包更短，错拍排空也少 4 拍。16×8 再将 8×8 的 work 减半，并额外减少 25% 的 A/B 原始字节，相应增大本地供数宽度、每包长度和阵列资源。

按 100 MHz、计算与传输串行的探索模型，8×8 的理想 M8 时间为 3.81 ms，16×8 为 2.15 ms。P1-004 板上两个对应的融合 CPU kernel 合计平均 15.67 ms/次。在传输整批上述原始载荷、且忽略提交、打包和其他 CPU 时间的条件下，要落入此时间预算，8×8 和 16×8 需要的有效传输速率分别约为 402 MB/s 和 265 MB/s。该估算用于判断应优先验证搬运开销，实际净收益以相同输入下 CPU_ONLY 与 PL 路径的配对测量为准。[板上参考](../../P1-004/20261122-navigator-b1/summary.md)

## 仿真验证

- Icarus 12.0 用现有 `tb_systolic` 对五种尺寸各跑三个固定种子，**15/15** 通过，含 mixed signedness、动态零点、尾 Tile、分片、背压和取消。读取实录第一 chunk 的原图激活、动态零点和权重后，对 8×4、8×8、16×4、16×8 各验证 9 个交替 work，均逐元素匹配独立 INT64 参考。覆盖两个投影的实际 K=2432 和 K=640。
- 8×8 连续供数、响应无背压时，从首片请求到末片响应的实测仿真周期分别为 **3,104** 和 **864**，与模型逐项一致。该项仍用真实输入，检查整块输出。
- 8×8 DSP 实验的综合功能网表用 XSIM 2025.2 重跑同一组真实激励，9 个交替 work、576 个输出元素全部匹配。

测试夹具按阵列行列数扩展 A/B 激励向量宽度。功能验证范围包括抽样实录回放和合成回归。完整 DMA、系统实现后时序和实板性能留在后续阶段。[原始证据索引](manifest.json)

## Vivado 综合

Vivado 2025.2 对 `xc7z020clg400-2` 做 10 ns OOC 综合。默认映射用于 4×4、8×4、8×8 的对照。DSP 映射在独立副本的乘积信号加 `use_dsp="yes"`，同样的 RTL 算术和端口用于 8×8、16×4、16×8。XC7Z020 资源分母由 Vivado 报告给出，共 53,200 LUT、106,400 FF 和 220 个 DSP48E1。[Vivado 乘法映射说明](https://docs.amd.com/r/2024.1-English/ug901-vivado-synthesis/Multipliers-Implementation?contentId=5cbdtCH2CquqV5bB_n56Rg)

| 尺寸 | 映射 | LUT | FF | DSP48E1 | 综合 WNS |
|---|---|---:|---:|---:|---:|
| 4×4 | 默认 | 2,490 | 1,221 | 0 | +2.406 ns |
| 8×4 | 默认 | 4,625 | 2,109 | 0 | +2.482 ns |
| 8×8 | 默认 | 9,050 | 3,823 | 0 | +2.397 ns |
| 8×8 | DSP | 1,464 | 1,206 | 64 | +2.714 ns |
| 16×4 | DSP | 1,610 | 1,199 | 64 | +2.713 ns |
| 16×8 | DSP | 2,562 | 2,040 | 128 | +2.032 ns |

原型 M8 本身的 BRAM 用量均为 0，M7 的分片存储和读带宽需要另行核算。OOC 未绑定系统时钟源、计算路径的外部接口时序和实际布线。16×8 初次日志出现一次目录创建报错，随后生成完整报告与 DCP。独立重开 DCP 复核了 DSP 数和内部时序。[8×8 DSP 报告](raw/dsp_8x8/m8_utilization.rpt) · [16×8 重检](raw/dsp_16x8/checkpoint_recheck.log)

8×8 每 K 向量从 M7 取 8 B 激活和 8 B 权重。每片 K=64 的原始 A/B 工作集为 1 KiB，每个 INT32 输出 Tile 为 256 B。进入 P1-006 前优先核对 P3-001 的可用 DMA 单包长度是否覆盖 38 KiB 加参数和对齐，并验证 M7 能提供每拍 16 B 的本地读带宽。16×8 需要每拍 24 B、57 KiB 原始单包及 128 个 DSP，适合等这一链路的实测吞吐确定后再选择。

## 复跑入口

默认映射在任一新建输出目录使用下列命令，把 `8 8` 替换为所需行列。DSP 版本使用相同脚本，把根目录设为独立副本，并在副本的 `systolic_array.sv` 两处 `product` 声明前加 `(* use_dsp = "yes" *)`。归档包含该实验源、表和激励的 hash。[综合入口](../../../scripts/build/synth_m8_systolic.tcl) · [证据清单](manifest.json)

```powershell
$src = (Resolve-Path scripts/build/synth_m8_systolic.tcl).Path
$run = 'build/pl/m8_array_8x8_default_replay'
New-Item -ItemType Directory -Path $run -ErrorAction Stop | Out-Null
Push-Location $run
try {
    & vivado -mode batch -source $src -tclargs xc7z020clg400-2 8 8 64 4096 32 10
    if ($LASTEXITCODE) { throw 'M8 OOC synthesis failed' }
} finally {
    Pop-Location
}
```

实际投影片段可直接复跑归档的 `vectors.txt`。下面为 8×8 RTL，不需要重新执行 ONNX Runtime。

```powershell
$report = 'reports/P4-001/20261123-m8-array-sizing'
$run = 'build/pl/m8_array_8x8_rtl_replay'
New-Item -ItemType Directory -Path $run -ErrorAction Stop | Out-Null
& iverilog -g2012 -s tb_projection_replay '-Ptb_projection_replay.M_ROWS=8' '-Ptb_projection_replay.N_COLS=8' -o "$run/test.vvp" pl/rtl/compute/compute_engine_top.sv pl/rtl/compute/systolic_array.sv "$report/raw/tb_projection_replay_wide.sv"
if ($LASTEXITCODE) { throw 'M8 replay compile failed' }
& vvp "$run/test.vvp" "+STIM=$report/raw/real_8x8/vectors.txt"
```
