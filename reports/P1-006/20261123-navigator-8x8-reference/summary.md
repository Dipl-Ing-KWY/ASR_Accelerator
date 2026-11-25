# P1-006 8×8 双投影工作表与数据包参考

2026-11-23 · M3.S05–S07 离线参考 · `REFERENCE_READY` · `deployable=false`

使用固定模型、原图首个实录 chunk 和 8×8×64 profile 生成两份工作表、分片/段表、每行 output copy plan、输入/输出 Golden 及同源 C/SV 常量。包和软件验证均使用同一 profile。工作表提供 ROM 所需的逻辑元数据，部署 ROM 编码由后续 M6/M7 联合验证冻结。[候选配置](../../../configs/model_preparation/navigator_dma_8x8_reference.json) · [DMA 配置证据](../../P3-001/20261123-navigator-8x8-dma/summary.md) · [双投影合同](../../P1-005/20261123-dual-projection/summary.md)

## 单 job 容量

| 量 | `/out/MatMul_quant` | `/feed_forward3/out_proj/MatMul_quant` |
|---|---:|---:|
| work 数 | 96 | 96 |
| 每 work K 分片 | 38 | 10 |
| MM2S 包长度 | 38,920 B | 10,248 B |
| 每个 MM2S slot 分配长度 | 38,976 B | 10,304 B |
| 整批 TX slots | 3,741,696 B | 989,184 B |
| RX Tile / 私有完整输出 | 256 B / 24,576 B | 256 B / 24,576 B |
| 数据 staging 合计 | **3,766,528 B** | **1,014,016 B** |
| 距 4 MiB 数据分区余额 | 427,776 B | 3,180,288 B |

4 MiB 是设计分区，按单在途 job 校验。表中的合计包含 64 B slot 对齐的静态开销。provider 描述符、驱动元数据、分配粒度和 ORT/音频并发负载登记在板上内存账本时另计。[归档 manifest](manifest.json)

## 固定包与 copy plan

`PARAM` 的首字节为本次调用的 U8 激活零点 Za，后 7 B 为 0。权重零点恒为 0。其后每个 K 分片依次串接 A 的 `[8,64]` row-major 512 B 和 B 的 `[64,8]` row-major 512 B。无效 A 填 Za、无效 B 填 0，计算消费有效 K 和 M/N mask。每个 work 只在最后一个 beat 发 TLAST。两个真实投影均整除 8×8×64，尾 Tile 行列及 K 填充由 9×65×10 的合成用例验证。

每个有效输出以小端 INT32 排列，输出无 M/N padding。copy plan 对每一局部行给出 `src=r*nv*4`、`dst=((m0+r)*N+n0)*4`、`length=nv*4`。TX slot padding 不进入 DMA 包。所有表的 work ID、K 序列、容量、摘要和文件哈希均在发布前校验。

独立 oracle 对 **192 个真实 work** 的每个输入与输出字节、copy plan 和 INT64 数学参考进行了比较。合成尾 Tile 用例覆盖三种 Za，容量不足及八项篡改均被拒绝。使用生成包独立解码后，8×8 M8 执行 9 个交替 work，576 个 INT32 结果全部匹配。已有 4×4 用例复跑通过。两个独立构建的 manifest hash 一致。[逐项测试](raw/oracle/result.json) · [M8 回放日志](raw/oracle/replay/simulation.log) · [核验后的参考包](../../../model/prepared/20261123-navigator-8x8-reference/manifest.json)

<a id="m7-banked-feed"></a>
## M7 并行供数候选

当前标量参考读器按 16 个元素串行读出一组 A/B。按已定义的单在途和 `R_RAM≥1`，一组 MAC 向量至少相隔 49 拍。8×8 的计算吞吐模型需要一组 16 B/拍，因此集成前需用并行读口实现该候选 profile。

- A 使用 8 个行 bank，每 bank 是 8×64 bit。输入 beat 序号 `w` 写入行 bank `w//8` 的第 `w%8` 个字。计算时并行读取 8 个 bank 的字 `q//8`，各取字节 lane `q%8`，组成 A 向量。
- B 按 K 索引写入和读取 64×64 bit RAM，每次读取直接得到八个 B 字节。A 与 B 各 512 B，另给 M7 输出 Tile 256 B。
- 同一片保持 LOAD 和 FEED 互斥。后续 RTL 应显式计算已发未返回读与已排队向量的 credit，使 `mac.valid && !mac.ready` 时整组数据与 tag/slice/q 保持稳定，并让 cancel 后的旧读排空。RAM 推断、credit 和一拍一组需由 P4-003 RTL 测试证明。

软件地址模型已对两算子全部 192 个 work、共 294,912 组 A/B 向量逐组核对。此证据确认按固定包字节顺序实现分 bank 有可行的地址映射。[M7 地址模型](raw/m7_address_model.json) · [当前读接口](../../../docs/spec/implementation/07_DATAFLOW_BUFFER_IMPL.md#m7-s04)

## 复跑

在项目根使用已有 M3 Python 3.11 环境，Icarus Verilog 和 `vvp` 在 PATH。每次使用新输出目录。

```powershell
$py = 'build/host/m3_pc_venv/Scripts/python.exe'
$source = 'reports/P1-005/20261123-dual-projection'
$pack = 'build/host/navigator_8x8_reference_replay'
& $py scripts/model_preparation/publish_bundle.py --contract "$source/contracts/out.json" --contract "$source/contracts/ffn3.json" --capture "$source/raw/capture_final.npz" --output-dir $pack
if ($LASTEXITCODE) { throw 'Reference build failed' }
& $py scripts/model_preparation/validate_bundle.py $pack
if ($LASTEXITCODE) { throw 'Bundle validation failed' }
& $py scripts/verification/run_p1_006_reference.py --bundle $pack --output "$pack-verification/result.json"
if ($LASTEXITCODE) { throw 'Independent oracle failed' }
```
