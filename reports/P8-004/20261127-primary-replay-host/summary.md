# P8-004 主接收端补传与 ACK 主机验证

基线 `d6d017b`，M9 v0.1，主机 profile `deployable=false`。交付主接收端订阅、可靠事件补传、发送回执与持久 ACK 核心。使用已有 SQLite journal 的同一个游标从历史跟到实时尾部。每个主连接最多一个待确认发送，完整写入回执推进已发送水位。ACK 还需匹配当前连接、订阅及 journal，提交后才返回确认。

| 主机验证 | 结果 |
|---|---|
| T-APP-07 主机核心 | SQLite 确认至 4、接收端保存至 7 且日志最高序号为 7 时，按原字节补发 5–7。没有第 8 条时仍能确认 7，重新打开数据库可读到该水位。重放期间追加事件按顺序进入实时段，历史回收尊重有效游标。 |
| T-APP-08 主机核心 | 替换订阅后旧连接的 ACK、发送回执和断开通知均不能改变新连接。未确认发送的记录不可 ACK。非法 ACK 导致关闭时立即撤销旧订阅。 |
| T-APP-01/14 主机核心 | 验证消息边界、角色及身份绑定。过期、高于上界和错误 journal 的游标返回明确结果。 |
| 相关回归 | P8-002 会话 10 项、P8-003 事件编码 7 组和 journal 4 组、协议静态检查 12 项均通过。 |

主接收端核心共 4 组独立测试。安装 P8-001 候选依赖 SQLite 3.46.1 与 nlohmann/json 3.11.3 后，在仓库根目录复跑：

```sh
python3 scripts/verification/run_p8_004_ws_hub.py --output-dir build/tests/p8-004-primary-replay
```

HTTP 路由、WebSocket 监听与鉴权、observer 慢连接队列、进程级断网测试及目标板部署属于后续集成。目标依赖和 PetaLinux 证据由 [Issue #7](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/7) 跟踪。

[验证日志](ws_hub_run.log) · [校验清单](manifest.json)
