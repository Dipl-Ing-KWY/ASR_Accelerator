# U1 板级结果与裁定

同一台 Navigator 同一次启动，T5 R2 bitstream、BTT17 DT、双线程 ORT、同一运行时和固定 PCM。比较 T5 558b845 和 U1 0498de1 模块。两侧各 30 Decode、60 个投影作业，每路物理 IRQ 1,440 次，整个流式转录和样本边界一致。

| 两投影每 Decode | T5 | U1 直接扫描 |
|---|---:|---:|
| 缓冲验证 | 15.508 ms | 54.174 ms |
| 内核 ioctl | 29.776 ms | 66.729 ms |
| 完整 Custom Op | 41.778 ms | 79.208 ms |

U1 直接扫描验证耗时为基线 3.49 倍，性能门失败。隔离主线恢复 T5 scratch 版本，保留 0498de1、独立检查及原始证据用于复现。ARM 端一致 DMA 内存直接比较比先分块读入普通内存慢；本试验未单独拆解 TX 数据与 padding 的周期，缓存属性层面的归因仍需进一步测量。

原始板测与独立校验在 U6 worktree 的 reports/P4-003/20261201-u6-int8/raw/u6-int8-live-01.tgz 与 live-result.json。保留现有完整 guard、长度、三方完成和隔离行为。本轮没有通过正常路径 ≤1.55 ms 的门。
