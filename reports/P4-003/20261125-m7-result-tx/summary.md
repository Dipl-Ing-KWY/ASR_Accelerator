# P4-003 8×8 结果写入与 AXIS 输出验收

2026-11-25 · `deployable=false` · 代表性离线 RTL 仿真通过

`result_store` 检查 row-major 结果身份和顺序，将接收、写提交分别计数。`axis_tx_packer` 产生 64 位 AXIS 输出，维护末拍和实际传输字节。`m7_projection_work` 在末片请求握手时启动收集，等全部结果提交后消费最终 M8 响应，等输出末拍实际握手后发布 work 成功响应。[结果交付规格](../../../docs/spec/implementation/M7_8X8_RESULT_TX.md)

| 检查 | 结果 | 证据 |
|---|---|---|
| M7.S05/S06 独立判据 | 188 项检查通过。覆盖 1×1、8×8、奇偶尾字、非法 tag/坐标/last、接收和提交并行、背压、读写在途取消与输出排空 | [叶子验收](leaf-synth-compatible/summary.md) |
| M7 + M8 工作回放 | `/out` 和 `/ffn3` 各一条真实工作，输出 256 B 均逐字匹配 P1-006 Golden。五种独立构造的 K 边界按对应有效形状通过。另覆盖连续工作、错 TLAST、背压下取消及复位后复跑 | [仿真日志](slice-work/simulation.log) · [命令和版本](slice-work/manifest.json) |
| 分片时序复验 | 修改末片标志的寄存位置后，每片的 `k0`、`k_valid`、`last_k`、握手时序和错误行为通过原供数回归 | [供数复验](slice-feed/simulation.log) |

复跑 `python scripts/verification/run_m7_projection_feed.py --work-output --output-dir <新目录>`。工作区缺少 Git 元数据，运行清单以 SHA-256 绑定规格、源文件、参考数据及运行产物。叶子输出与联合回放覆盖代表性用例。K=4096 的合成工作包为 65,544 B，仅用于本地边界验证，超过当前 DMA 配置的 65,535 B BTT 上限。

两条真实工作进入 RTL 回放，P1-006 的全部 192 条工作已有主机参考包检查。[M6/M7/M8 联合验收](../../P4-004/20261125-navigator-projection-core/summary.md)继续记录控制面、DMA 和板级状态。
