# P8-001 逐路由响应和停止证据

在 `72f90ec` 的协议草案上补齐七个 HTTP 路由响应，新增采集域的停止位置、当前状态及测试源和依赖身份。WebSocket 增加格式错误响应。根 schema 对成功响应使用逐路由定义，拒绝空 `data`。同键同参 start 重试返回原命令的当前结果。规则见 [v1 schema 入口](../../../docs/spec/schemas/application_v1/README.md)。

架构复核同意在 journal 耗尽时保留已 ACK 的最大序号事件，将耗尽状态持久化。回放在游标已达高水位时直接完成，避免最大序号加一。该约定将在 P8-003 的事务和回收用例中执行。

终版 12 个主机静态测试通过，含 29 个固定样例及逐路由变异，覆盖停止声明、状态与依赖标识、429 重试和 WebSocket 错误结构。服务、ARM32 目标链接与执行仍为 NOT_RUN。PetaLinux sysroot 和领航者平台证据待取，APP-G0 尚未通过。[Issue #7](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/7)
