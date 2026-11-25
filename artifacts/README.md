# 经核验的交付产物

[项目结构](../docs/PROJECT_STRUCTURE.md) · [M3 发布合同](../docs/spec/implementation/03_MODEL_PREPARATION_IMPL.md)

`bitstreams/<build_id>/` 预留给已标明器件/工具/profile 的 bitstream 及相应导出文件；`deploy/<bundle_id>/` 预留给模型、库、驱动、配置和 FPGA 身份匹配的完整交付包。只有实际产物经过相应检查后才能放入并标记状态。

`offline/<bundle_id>/` 保存已通过接受检查的纯软件包，manifest 标记 `deployable=false`。[Windows P5-002 离线启动](../reports/P5-002/20261125-offline-startup/summary.md)

每包必须绑定源版本、完整 hash、来源构建与报告路径、适用设备和可部署状态；包含 TBD 或合成 profile 的原型明确不可生产部署。已发布版本不可原位覆盖；包名本身不能代替 manifest 校验。

这里的二进制默认忽略版本控制；持久副本及其 hash 在报告中登记。目录存在不表示已经生成、验证、烧写或部署任何文件。
