# 串口上位机原型规格与优先级调整

日期：2026-11-27（Europe/Berlin）  
任务：P8-S01 的规格与交接准备子项  
状态：文档子项 DONE；P8-S01 接收程序及 P8-S02～S04 实现均 NOT_STARTED / 运行验收 NOT_RUN。  
基线：`053e43091b0da58365571ff958af835135424715`。

## 交付与原因

用户认为网口应用对当前原型过重，要求先基于串口做上位应用。新增 [M9 串口规格](../../../docs/spec/09A_PS_SERIAL_PROTOTYPE.md)，v0.1 Proposed；8 条 M09S 要求、4 项 P8-S 任务、6 项 T-SER 验收。首步复用已验证的控制台和现有 JSONL 被动接收/人工总结，随后在 UART 真正独占时加入三命令和简单 UI。HTTP/WS、SQLite、ACK/补传和多客户端不作为首版依赖。

旧 M9 网口规格增加阶段适用范围，文档版本 v0.2，正文网络协议 v0.1 保留。11 份已有导航/设计/规格/计划/追踪文档同步串口优先，新增 ADR-034～036；原 P8-001～008 延期保留，原项目 Gate、历史报告和代码不变。本任务没有修改板卡控制台、设备树、启动镜像、模型、RTL、驱动或应用实现。

## 证据与审查

现有串口 [COM3/ttyPS0 记录](../../P1-003/20261124-navigator-serial-autologin/summary.md)证实 115200 baud 和 root 自动登录；不能把它当作已经独占的应用口。现有 [M4 JSONL](../../../docs/spec/implementation/M4_STDIN_STREAMING.md) 的 stdin 是音频，不是新增控制输入。Issue [#2](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/2)仍开放，真实 MIC 只承诺已选定有限窗口自然完成。

主规格 SHA-256：`cc2166812fd70c8eeabb92d5b64ac2f0713fdf19c018c90f6addba7f607e30e5`。

| 检查 | 结果 | 范围 |
|---|---|---|
| 独立架构评审 | PASS（仅文档） | asr_architecture 按仓库角色配置；对最终 spec hash 复核 |
| 需求追踪 | PASS | 8 个唯一要求/锚点，8/8 对应任务、测试和 NOT_RUN |
| 任务/测试定义 | PASS | 4 个 P8-S 任务、6 个 T-SER 测试；范围缩写不重复计数 |
| JSONL 示例 | PASS | 6 行逐条解析，消息角色/必填字段一致 |
| 增量导航引用 | PASS | 独立检查 18 条新增本地引用，按完整远端 tree 和本地新增文件解析 |
| 基线内容 | PASS | 11 份原文 Git blob SHA 与远端一致；以限定文件快照修改，未在临时目录初始化 Git |
| 应用/协议运行、ARM32、USB/UART、实麦、性能 | NOT_RUN | 本轮仅规格与文档；无实机/端口操作 |

架构审查后已修正：hello 示例补 `session:null`；start 回复给出同一采样域的窗口与采样率；终态删除未发 partial、完整 final 先于 COMPLETED，PC 忽略定稿后迟到的 partial。示例 10 秒 profile 明确为合成说明，不是实麦能力承诺。

文档验证复核了 README、PS 入口、计划、总体设计、公共合同、ADR、追踪、测试、目录和子模块索引的当前优先级。检查对象为本轮增量；既有未修改的历史测试引用不扩展为本轮修复任务。用量信息未采集。

## 下一步

从 P8-S01 实际接收工具开始：固定 JSONL 先验证显示/保存/summary stub，再接现有串口做一次人工启动的演示。阶段 B 在 P8-S04 取得 getty/shell/kernel console 隔离及恢复证据前不启用自动控制。UI 和模型任务与串口收发分开。既有 Issue #1～4 状态未改变，未知板级参数仍需实测。

交付文件 hash 见同目录 manifest.json；文档通过不代表任何 T-SER 测试已执行。
