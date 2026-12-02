# T4 紧凑 W4 传输任务包

计划 v1.0 `991af3d7bc8865ea46f7a1d227a4ef09f8a557be` §9，blob `d16cc80c7d20c565d41d3bc00698d5eaa04b64f8`。整合基线为 T3 `7bb6136512ad5eab55f2d5e1f4cc0ed5b0467b57`。只建立独立向量和配置评审输入，profile 为 `deployable=false`。

- 16×32/K64 候选的每个满片为 A 128 beat、B 128 beat。B 为 K 优先，字节低半对应偶数列，高半对应紧随的一列。M8 仍消费按 lane 符号扩展的字节。现有 W8 布局保持独立。
- 本原型 oracle 假设尾 K 按完整物理 slice 传输，短尾 A 用 Za、B 和未用列用零填充。封包方式、是否需要在 M7 验证屏蔽 lane 内容、边界错误时故障时序、M3/M6 布局版本及 W4 参数贯穿待架构角色冻结。
- M3 的生成器与由 M7 单一 owner 修改的 parser/RAM/reader 需要分工。T5 可并行准备 oracle；T4/T5 共享 RTL 按批准合同顺序合并。集成维护固定 work 表、生成型布局常量、M6 identity、M7/M8 参数、M5 长度和 profile 绑定。
- 完整 24 work 的紧凑 TX 1,179,840 B，RX 49,152 B。验收逐 work 独立 INT64、包与 keep/last 错误、取消后重启。质量门仍 BLOCKED，原因是语料与可接受 CER 退化未冻结。
- HOST 仅完成模型参考。RTL、综合、布线、板测待合同和实现，不能以 host 自洽代表 RTL 验收。

[命令](raw/command.json) · [独立布局判据](raw/t4_compact_oracle.py) · [周期和字节入口](raw/ledger.json)
