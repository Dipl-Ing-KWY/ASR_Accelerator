# U8 端到端性能门

状态 BLOCKED。正式 Navigator 配对需候选达到局部净收益、通过 100 MHz 整机时序与恢复、完成多语料交错试验。主比较 CPU_ORIGINAL、CPU_CUSTOM、PL，先核对 logits/state、token、partial/final 与样本边界，再用 trace-off 计算完整 Decode、首条、final、RTF 和样本积压的配对差。Trace-on 只用于归因，INT64 只用于独立正确性。

历史同源码 T5 单录音 30 次 Decode 累计为 27.234301 s，原图 CPU 为 26.094596 s，两节点完整 Custom Op 约 41.780 ms/Decode。此轮 U0b Windows 投影微基准与 U5/U6 RTL 周期不能替代板上端到端测量。尚无新的 BOARD/PERF/QUALITY PASS，当前没有新增发布白名单。已有恢复和完整调用的待办继续通过 #3/#11 管理。
