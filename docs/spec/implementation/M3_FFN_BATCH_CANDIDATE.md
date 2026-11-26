# FFN 输出投影批量接入候选

本候选在固定源模型中接入 OUT 和全部 36 个 FFN1/2/3 `out_proj` 整数矩阵乘，共 37 个节点。算术继续采用 `(U8 A − U8 Za) × S8 B` 和 INT32 累加。量化、缩放、bias、激活和流状态沿用源图。沿用 8×8×64、现有 packet 字节布局和单 job 提交约束。

节点 ID 1、2、3 分别为现有 OUT、FFN3 和 FFN3 `_1`；其余按原图节点名排序分配 4–37。候选图的 `FixedMatMulIntegerBatch` v1 以 `projection_id` 的整数属性绑定固定节点。ORT 在 kernel 创建时拒绝缺失或越界的 ID，运行时验证该 ID 的完整形状。HAL、模板和 M6 选择按同一 ID，禁止通过 shape 选择权重。使用生成 profile 和 codec，运行期权重输入来自本节点的原始 initializer 边。M6 映射 `block_id=projection_id, shape_id=1`，每个节点有独立的 work 命名空间。

只在显式启用的主机候选构建中注册批量算子。现有双节点、三节点入口及 Linux 提交沿用各自合同。本候选为 `deployable=false`，综合、板级 DMA 和端到端性能待另行验证。所有节点做整数 Golden、完整包布局和实际 ORT 图对照。RTL 逐 shape 覆盖实际控制与数据通路，另覆盖同形状不同 ID、短行 tile 和无效 ID。[容量审计](../../../reports/P7-002/20261126-gemm-mapping-audit/summary.md) · [第三节点基线](M3_THIRD_PROJECTION_CANDIDATE.md)

## 161 节点扩展

显式使用 `--expanded` 将容量内的 12 个 FFN `in_proj`、52 个顶层 `/in_proj*` 和 60 个顶层 `/out_proj*` 纳入同一个候选。新增节点按原图完整名称排序并分配 ID 38–161。原 ID 1–37 的节点、权重和工作表绑定保留。各节点仍使用自己的动态 Za、原始 B initializer 和 INT32 输出边界。映射集以固定模型和容量审计为依据，独立检查器从原图及实际 profile 形状复核筛选，保留 96 work、4 MiB staging、16 位 BTT 的现有上限。

扩展配置 `deployable=false`，M6 选择键为 `(projection_id, 1, work_id)`，构建标识 `0xF6000009`，配置标识 `0xF6000309`。验证包括完整 161 节点数据及工作表、38 种形状的联合 RTL、K 尾片 padding 和同形状错 ID 负例。Linux DMA 提交和整机实现留待后续。

## 173 节点位置投影追加

`--linear-pos` 包含 161 节点扩展，并追加全部 12 个通过现有 8×8 容量检查的 `/linear_pos*`。保留原 ID 1–161，新增节点按原图完整名称排序，编号 162–173。继续替换原始 `MatMulInteger` 边界，保留共享量化输入、缩放和位置相关状态。位置投影采用 `[1,M,48]` 的 U8 A 和 `[48,N]` 的 S8 B，输出 `[1,M,N]` 的 INT32 Y。四种 M/K/N 为 319/48/16、159/48/16、79/48/16、39/48/32。尾行按七个有效行提交，K=48 片保持原填充合同。

同一批次包含 8,696 个 work，沿用 16 位 BTT、96 work 单 job 上限和既有 8×8×64 包布局。构建标识 `0xF600000A`、配置标识 `0xF600030A`。独立检查全部节点的原始边与权重、投影 ID、包与 Golden。RTL 至少分别验证四种新增形状的末 tile、同形状不同新增 ID 和旧节点兼容性。整机实现和板测为后续范围。
