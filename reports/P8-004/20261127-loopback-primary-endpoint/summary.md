# P8-004 主接收端 WebSocket 回环验收

以 `99d3df4` 为基线，使用 libwebsockets 4.3.5、SQLite 3.46.1、nlohmann/json 3.11.3 和 Python websockets 16.0，在 Linux 回环地址验证 `/api/v1/events`。主机入口为 `asr_ws_host`，使用已存在的试验 journal，仅接受配置的主接收端 Bearer token 和 `asr.events.v1` 子协议。

| 验证 | 结果 |
|---|---|
| T-APP-07 | 确认至 4、接收端保存至 7 时，断线重连收到原字节 5–7，收到重放完成后可持久确认 7。再次重连读到已持久确认的游标。 |
| T-APP-08 | 替换主连接会关闭旧连接。旧 ACK 未推进水位，新连接继续补传和确认。 |
| T-APP-01 | 分片组成的完整 16 KiB 消息可受理，超过 1 byte 返回 WebSocket 1009。 |
| T-APP-14 主机子项 | 缺少或无效凭证、错误路径和错误子协议分别返回 HTTP/1.1 401、404 或 400。 |
| T-APP-11 主机子项 | 同一路径的 journal 已被监听实例持有时，第二个进程启动失败。首个实例仍能完成订阅和重放。 |

网络线程只负责连接、分片和写入，SQLite 操作进入独立 worker 的有界队列。发送完成和收到 ACK 都按实际回调顺序入队。连接释放前保留清理容量，等待发送的旧连接有关闭期限。

5 项端到端测试全部通过。Makefile 构建的程序重复运行同一组测试三次，15 次均通过。

安装上述 C++ 依赖后，在仓库根目录构建：

```sh
make -C ps/app/service
```

手工启动需要指定试验 journal、身份和凭证文件：

```sh
build/host/asr-ws-host/asr_ws_host JOURNAL_PATH DEVICE_ID JOURNAL_ID PRIMARY_CONSUMER TOKEN_FILE PORT
```

凭证文件为仅当前用户可访问的普通文件，包含一行 Bearer token 值。传入端口 0 时由系统选择，启动后输出 `LISTEN <port>`。使用本地空闲的测试 journal；进程会持久写入已确认的 ACK。

复跑时先执行 `run_p8_004_ws_hub.py` 生成 `sqlite-fixtures/fence.sqlite`，再把该路径作为 `run_p8_004_ws_host.py --seed` 传入，并指定新的 `--output-dir`。测试为每组复制数据库，核对 fixture 的原始序列和确认水位。

本次交付仅限主接收端回环服务。HTTP 状态与控制路由、observer、真实采集与目标部署尚待集成。主机配置为 `deployable=false`。目标依赖由 [Issue #7](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/7) 跟踪。

[端到端日志](ws_host_run.log) · [校验清单](manifest.json)
