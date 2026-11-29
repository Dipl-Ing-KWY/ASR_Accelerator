# T2 单因素任务包

计划 991af3d7bc8865ea46f7a1d227a4ef09f8a557be §7，计划 blob d16cc80c7d20c565d41d3bc00698d5eaa04b64f8。基础 RTL f31900ec87253cde0116c096d45abaf54305257a。按计划用独立 A/B worktree 避免与 T1 抢写 M8；初次不叠加 T1 bank 变化。

- 证明不变量是从本 work 首片清零以来的合法 K 前缀。A 中心化 [-255,255]，B [-8,7]。K≤4096，符号 24 位容纳全部前缀。前缀参考采用完整 INT64，与 W4 RTL 无依赖。
- 实现写域仅 W4 array 的累加器宽度和符号扩展；W8、外部 INT32 和默认 W4 32 位可复跑。超界或其他算术配置必须显式走 32 位或拒绝。
- 验证覆盖 K=4096 正负极值、跨片、符号翻转、非零 Za、signed/unsigned、奇数和无效 lane、新 work 与取消。真实 work 以 T0a 向量核验。24/32 位实际资源与反馈/mux 路径分开报告。
- 前缀证明 PASS，实施与 24/32 位物理对照尚未运行。

复跑命令：python <本报告目录>/raw/prefix-proof.py。[证明输出](raw/prefix-proof.log)
