# P8-003 主机事件编解码与 SQLite journal 核心

基线 `2d23356`，M9 v0.1，主机配置 `deployable=false`。事件编解码校验 UTF-8、重复键、无符号十进制边界及文本和序列化字节上限。partial 无可靠序号。完成事件的 final/ended 使用相邻的可靠序号，两者引用同一轮的模型末样本与终止证据。会话和编解码共用模型输入尾位置的校验。

SQLite 核心启用 WAL/FULL。接受事务同时保存命令、配置快照和 accepted，终态事务同时更新会话、命令结果、final/ended 和可靠高水位。重开核对 journal 身份、schema 和保留序号区间。可靠补传保留原始 JSON；ACK 不超过已发送且已提交的水位；回收限于已 ACK 且无游标保护的连续前缀。序号耗尽时保留最大序号的最后事件。

| 主机验证 | 结果 |
|---|---|
| 事件编解码 | 7 组通过，含错误 UTF-8、重复键、uint64、输入与序列化限制、末样本证据及序号上界。 |
| SQLite journal | 4 组通过，含双活动会话拒绝、终态第二条记录写入失败后的原子回滚、重开后原文补传、命令身份、ACK 边界、缺失记录阻止重开、回收保护和最大序号。 |
| 相关回归 | P8-002 的 10 项主机场景与 12 项静态协议检查通过。 |

使用 P8-001 的 SQLite 3.46.1 与 nlohmann/json 3.11.3 候选库。安装同版本头文件和库后在仓库根执行：

```sh
python3 scripts/verification/run_p8_003_journal.py \
  --output-dir build/tests/p8-003-host
```

本次覆盖 T-APP-01/03/06/09 的部分主机用例。生产异步 writer 与会话所有者接线、重启时的活动会话恢复、磁盘容量预留、真实进程强退和持久介质断电仍待验证。ACK 连接身份与订阅替换由 P8-004 校验。目标平台继续按 [Issue #7](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/7) 跟踪。
