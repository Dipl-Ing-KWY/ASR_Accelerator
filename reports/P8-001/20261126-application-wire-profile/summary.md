# P8-001 协议草案、主机配置与依赖探针

基线 `96562768d8986a09bf61e2df3b9915d419843713`，M9 v0.1。交付 [v1 schema 草案](../../../docs/spec/schemas/application_v1/wire.schema.json)、[有限 mock 配置](../../../configs/application/host_mock_v1.json)和[依赖候选清单](../../../configs/application/dependency_candidates.json)。mock 窗口为 16 kHz、16,000 样本，服务配置为 `deployable=false`。

| 检查 | 结果 |
|---|---|
| 静态协议 | Python jsonschema 4.26.0，独立 8 个方法、29 个固定样例通过。覆盖重复键、无效 UTF-8、整数上界、事件可靠性、停止与取消请求以及订阅/ACK 形状。字节上限与超 1 字节均有构造，传输层执行留待服务测试。 |
| x86-64 C++ 依赖 | Debian 13，GCC 14.2，libwebsockets 4.3.5、nlohmann/json 3.11.3、SQLite 3.46.1。非监听 context、十进制字符串与 SQLite WAL/FULL 事务、回滚、重开均通过。 |
| ARMv7 C++ 依赖 | Debian armhf 头文件和 GCC 14.2，`-mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard` 对象编译通过。ELF32 little-endian、ARMv7、VFP 寄存器参数。目标 PetaLinux 链接、实际库加载和执行未运行。 |

在仓库根目录执行 schema README 的命令可复跑样例。安装同版本候选库头文件和链接库后，用以下命令在主机复跑依赖探针：

```sh
out=$(mktemp -d)
g++ -std=c++17 -Wall -Wextra -Werror \
    tests/ps_only/application/native_dependency_smoke.cc \
    -lwebsockets -lsqlite3 -o "$out/smoke"
"$out/smoke" "$out/smoke.db"
```

架构评审确认序号和游标的 SQLite int64 上界可用。冻结前需补齐逐路由 REST 响应、有限录音停止字段、设备/会话状态快照和 WebSocket 错误消息，并裁定序号穷尽时的 journal 回收低水位。目标 sysroot、GEM/PHY、服务权限和持久卷能力待平台取证。关联 [Issue #7](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/7)。

APP-G0 尚未通过。T-APP-01 获得局部离线证据，服务、ARM32 执行、断线补传、目标持久卷和实板场景仍为 NOT_RUN。
