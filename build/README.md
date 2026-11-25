# 可再生成的构建工作区

[项目结构](../docs/PROJECT_STRUCTURE.md) · [构建入口职责](../scripts/README.md)

`host/` 用于 PC 工具和用户态构建；`arm/` 用于 ARM32 应用/库/驱动的独立配置；`pl/` 用于 Vivado、IP 产物与实现；`tests/` 用于测试编译和仿真工作库。每个区内按配置/工具版本/build ID 隔离，不混用 host 与 ARM 产物。

除 README 和目录占位外默认忽略。构建描述和重建脚本必须位于源目录或 `scripts/build/`，不能只存在工具数据库中。稳定交付复制到 `artifacts/` 并绑定 manifest，执行证据归档到 `reports/`。清理本目录前仍须核对目标路径及是否有尚未归档的证据；本次没有构建或清理任何文件。
