# U1 独立验收 — 0498de13

## 快照与判据

- 正式候选：`0498de13dcd61bdc4745e3cbbb67f8b23a7f0006`；计划规格：`55d0b34d2f488c1f41025359708531b45d8c530e`（吞吐优化计划 §5）。候选源码和规格 SHA-256、Git blob 与执行命令见 `raw/snapshot.txt`、`raw/commands.txt`。
- 先按计划 §5 与 M5 v0.4 M05-IF-001 / M05-TM-001 / M05-TM-002 建立判据：保留 TX 前 guard、完整 TX payload、TX 尾 guard、RX 前/尾 guard；DMA completion 后 `dma_rmb()`；合法 DMA CPU mapping；TX/RX/M6 三方成功及 status/实际长度核验；故障不得发布部分输出、过早回收或绕过 stop/quarantine。
- U0a 预期输入/输出和账本引用 `reports/P7-001/20261201-u0a-int8/summary.md`，其文件 hash 已由候选报告 `raw/source-hashes.sha256` 绑定。U1 优化只针对扫描的 scratch 双向搬运成本；任何时间收益须另行板测。

## 结果

| 验收项 | 状态 | 证据 |
|---|---|---|
| 候选差异范围 | PASS | 源码仅移除 512 B scratch chunk memcpy 并改用全跨度 `memcmp` / `memchr_inv`；五个调用区间、边界检查和调用点未变。`raw/commands.txt` 与 `raw/snapshot.txt` |
| Guard/TX 故障判据 | PASS | 独立 host harness 覆盖四个 guard 的边缘突变、TX 首/末及 511/512/513 字节位置损坏、TX/RX 边界不足。编译与执行日志 `raw/host-build.log`、`raw/host-run.log` |
| DMA/coherent/屏障 | PASS（代码审查） | `p.txbuf` / `p.rxbuf` 源自相同 `p.dma_dev` 上 `dma_alloc_coherent()`；成功条件检查后执行 `dma_rmb()`，随后核验。CPU 直接读取 coherent allocation 合法。候选未改分配、屏障或所有权路径。 |
| 完成与长度 | PASS（未改路径） | TX DMA callback、RX DMA callback、M6 IRQ 均须完成；status/tag/error、M6 in/out count、DMA idle/error、RX actual length 均在发布前核对。 |
| 失败恢复 / 隔离 | PASS（未改路径） | 候选 diff 不触及错误路径；stop 失败仍 quarantine，成功停止后 reset/清理。 |
| ARM32 Kbuild | PASS（既有证据，输入身份匹配） | 候选源 SHA 与历史构建 `source-hashes.sha256` 匹配，环境为 ARM32 Linux 6.12.40+git+v2025.2 / GCC 13.4.0 / `W=1 modules`；既有模块 SHA-256 `4a4654e1e7ebf6fd0929759c1ad2e929c2cc3ed2b26996efd51a5d46cc75750d`。原始环境与构建日志在 `reports/P7-002/20261201-u1-int8-host/raw/`。构建目录未随快照提供，故模块二进制未在本轮重算。 |
| PERF / BOARD | NOT_RUN | 无板；主机功能测试不推导计时收益。候选继续 `deployable=false`。 |

## 结论

就本次固定候选，U1 代码差异满足 §5 的安全边界，未发现阻断性回归；可进入架构评审。该结论不关闭实板 guard fault-injection / 停机恢复回归，也不证明 ≤1.55 ms/Decode 目标或部署资格。
