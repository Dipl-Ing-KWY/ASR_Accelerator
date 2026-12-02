# M9 v1 协议 schema 草案

`wire.schema.json` 使用 JSON Schema Draft 2020-12。调用方按路由选择下表的 `$defs`，按 WebSocket 方向选用 `client_message` 或 `server_message`。`event` 用于可靠记录和实时快照。`response` 是各路由复用的内部信封定义。

| `/api/v1` 路由 | 请求 body | 响应 |
|---|---|---|
| `GET /status` | 无 | `status_response` |
| `POST /sessions` | `start` | 首次接受为 `202 start_response`，已知同键同参重试为 `200 request_response` |
| `GET /sessions/{id}` | 无 | `session_response` |
| `GET /sessions` | 无 | `session_list_response` |
| `POST /sessions/{id}/stop` | `stop` | `stop_response` |
| `POST /sessions/{id}/abort` | `abort` | `abort_response` |
| `GET /requests/{id}` | 无 | `request_response` |

`capture_stop.stop_observed_sample` 使用采集侧样本域。等待自然收尾时 `stop_pending=true` 且实际停止位置为 null。模型域位置沿用转录的 `last_sample_index`。`GET /status` 的 `capabilities.sources` 为每个源提供 `source_id`、`source_kind` 和布尔 `test` 标记。

解析层先检查严格 UTF-8、重复键、非有限数和消息字节上限。WebSocket 消息要在库完成重组后检查总长度。JSON Schema 校验解析后的类型及形状。会话、角色、事务状态和 ACK 连续性由各自的运行层校验。序号和游标采用 SQLite 有符号 64 位上限。样本索引、运行时身份和单调时钟按无符号 64 位十进制字符串处理。

序号耗尽时，journal 持久记录 `exhausted` 并保留序号等于 `INT64_MAX` 的末条事件，即使它已被确认。回收后低水位至多等于该最大序号。客户端游标等于高水位时直接发送 `replay_complete`。仅当游标小于高水位时才递增，历史过期检查使用 `cursor < low_seq - 1`。P8-003 验证事务恢复、ACK 后回收和序号边界。

在仓库根目录用 Python `jsonschema` 4.26.0 运行独立样例：

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -v \
  -s tests/ps_only/application -p test_wire_contract.py
```

独立样例覆盖边界输入和消息形状。真实 HTTP/WebSocket、持久化重放和 ARM32 服务验收按 [T-APP 测试计划](../../../verification/TEST_PLAN.md)执行。
