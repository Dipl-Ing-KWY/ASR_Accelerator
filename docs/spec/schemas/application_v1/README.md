# M9 v1 协议 schema 草案

`wire.schema.json` 使用 JSON Schema Draft 2020-12。调用方按路由选用 `start`、`stop`、`abort` 或 `response`，按 WebSocket 方向选用 `client_message` 或 `server_message`。`event` 用于可靠记录和实时快照。`response` 校验成功和失败信封。各路由的响应 `data` 合同仍待冻结。

解析层先检查严格 UTF-8、重复键、非有限数和消息字节上限。WebSocket 消息要在库完成重组后检查总长度。JSON Schema 校验解析后的类型及形状。会话、角色、事务状态和 ACK 连续性由各自的运行层校验。序号和游标采用 SQLite 有符号 64 位上限。样本索引、运行时身份和单调时钟按无符号 64 位十进制字符串处理。

在仓库根目录用 Python `jsonschema` 4.26.0 运行独立样例：

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -v \
  -s tests/ps_only/application -p test_wire_contract.py
```

独立样例覆盖边界输入和消息形状。真实 HTTP/WebSocket、持久化重放和 ARM32 服务验收按 [T-APP 测试计划](../../../verification/TEST_PLAN.md)执行。
