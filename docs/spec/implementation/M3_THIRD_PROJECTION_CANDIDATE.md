# 第三个 8×8 固定投影候选

候选原图节点为 `/feed_forward3/out_proj_1/MatMul_quant`。它的 A、B、Y 形状为 `[32,1,640]`、`[640,192]`、`[32,1,192]`，与原 `ffn3` 相同，原图的 A、动态 Za 和 B 权重均按该节点的边绑定。数学边界继承固定投影，A 为 U8、B 为 S8、Za 为动态 U8 标量、Zb 为 S8 标量 0，完整 K 归约返回 INT32。

候选图仅替换 OUT、FFN3 和新增节点的 `MatMulInteger`，保留所有其余图节点及张量连接。新增节点使用 `asr.test.hal::FixedMatMulIntegerFfn3Next` v1。显式启用该测试注册才允许加载候选图。算子以该类型选择 host HAL 的 `Projection::ffn3_next`，然后验证 FFN3 形状。模板和 PreparedJob 保持同一逻辑投影身份，B 来自本次算子的输入。两个旧节点继续使用既有算子。

使用现有 8×8×64 profile，96 work，每 work 10,248 B 输入和 256 B 输出。M3 生成的候选几何工作表与原 FFN3 逐字节一致，所以 host HAL 共用原生成表和解码器。候选 M6 ROM 使用 `block_id=3, shape_id=1`，work ID 仍为 0–95，旧 FFN3 保留 `block_id=2`。M6 选择工作描述符，包中 B 字节由投影自己的权重生成。

此 profile 为 `deployable=false`。现有 Linux 提交拒绝新逻辑 ID，本轮板测为 `NOT_RUN`。验收以原图真实数据、独立 INT64 Golden、同形状错权重负例、候选图 ORT 输出和真实 M6/M7/M8 路径回放为证据。[原固定投影](M4_P5_001_FIXED_PROJECTION_BACKEND.md) · [映射审计](../../../reports/P7-002/20261126-gemm-mapping-audit/summary.md)
