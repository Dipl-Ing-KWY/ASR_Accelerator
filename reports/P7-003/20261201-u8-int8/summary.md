# U8 端到端性能门

Navigator 单录音板测通过功能对照，净加速门未通过。相同 19.114667 s 输入、ARM32 ORT 两线程、关闭 trace，实际 FCLK0 为 50 MHz，原图纯 CPU 开始至 final 为 28.093 s，T5 为 29.165 s，U6 为 29.171 s。U6 比原图 CPU 多用 1.078 s。各组 31 条 partial/final、30 次 Decode、305,835 样本边界逐条相同。证据在隔离 U6 worktree 的 reports/P4-003/20261201-u6-int8/board-result.md 和 raw/u6-int8-live-01.tgz，归档 SHA-256 为 0d75a3a97824223a5ea6f561194c5ab1ee5f877ca17751369251208f985cfb34。

后续三段录音双序对照见 [实板配对](multi-board-result.md)。U1 精确槽加 U2 的六个配对都慢于原图纯 CPU。U0b 已完成同改图 CPU_CUSTOM 流式单录音对照。[实读 100 MHz 双序复测](../20261201-u8-int8-100mhz/summary.md)与 U6 精确 INT32 回放均完成，最快 PL 配置仍比原图纯 CPU 多用 0.401 s。U8 仍需完成组合组调度、恢复及 logits/state 与 token 一致性。三条路径按同一输入和 CPU 条件核对后，再比较 trace-off 的 Decode、首条、final、RTF 和样本积压。当前没有新增发布白名单。已有恢复和完整调用的待办继续通过 #3/#11 管理。
