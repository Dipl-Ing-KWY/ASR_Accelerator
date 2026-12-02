# U3 BTT19 生成表与 100 MHz 综合

冻结契约为 9438d46、SHA-256 73641b4042d0d92febca550663d44b4c79880ac2abfd0938c5276d4d1c40eb8c。综合以 RTL bc0781fcc4b88be0cf6dd9130405a4891effdce2、M3 profile-r3 和 T5 的固定参考常量为准。冻结试验保持 XC7Z020、16×16、INT8 和 100 MHz，deployable=false。

## M3 独立检查

从 U0a 48 行独立账本重算四组及每个叶的总量、shape、工作编号、FILL/HIT、组内和投影内无填充偏移。生成器首版的 M16 work 起点错用坐标 16，已修正为 12。r2 的 FFN3 起始 TX/RX 偏移跨节点累计，独立检查拒绝该版本。9d73a45 重置每个投影的偏移，r3 的四组和 48 行全部通过，OUT 的投影内 TX 起点为 0/505,952 B，FFN3 为 0/133,216 B。

## OOC 综合

| 快照 | WNS | WHS | LUT | FF | RAMB36 / RAMB18 | DSP |
|---|---:|---:|---:|---:|---:|---:|
| 初始 RTL（d620331 同源） | +0.588 ns | +0.179 ns | 12,784 | 7,250 | 18 / 2 | 192 |
| bc0781f，profile-r3 | +0.593 ns | +0.179 ns | 12,807 | 7,250 | 18 / 2 | 192 |

修正快照 TNS/THS=0，无未约束内部端点，综合无 Error 或 Critical Warning。修正使组响应与额外输入在同一个握手沿相遇时优先锁存错误。OOC 使用 10 ns 时钟。工具提示该层次尚无板级时钟源，整机布局布线和硬件门分别待验。

- [独立表检查器](raw/check_m3_group_table.py) · [r2 拒绝记录](raw/m3-r2-offset-rejection.log) · [r3 检查结果](raw/m3-group-table-result.json)。
- [综合命令](raw/synthesis-r2-command.txt) · [输入 SHA](raw/synthesis-r2-inputs.json) · [原始日志](raw/synthesis-r2-vivado.log) · [时序](raw/r2-timing.rpt) · [资源](raw/r2-utilization.rpt)。
- 首次直接调用 Windows 未包装的 Vivado 可执行文件缺少运行库。使用发行版包装命令在同一不可变快照完成综合。
