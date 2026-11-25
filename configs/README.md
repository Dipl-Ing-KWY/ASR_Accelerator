# 受控配置输入

[目录与参数来源](../docs/PROJECT_STRUCTURE.md) · [联合 profile 合同](../docs/spec/implementation/00_IMPLEMENTATION_INDEX.md)

| 目录 | 保存内容 | 不重复维护的内容 |
|---|---|---|
| `board/` | 已核对的板卡 revision、BSP/IP 组合身份和配置引用 | 引脚/时钟约束放 `pl/constraints/`；设备树放 `ps/driver/dts/` |
| `model_preparation/` | [原模型来源锁](model_preparation/fixed_source.json)及文件哈希 | 实际验证的源文件 manifest 由 M3 生成 |
| `runtime/` | CPU_ONLY/CUSTOM_REF/HYBRID 运行选择、输入/日志配置 | 模型数值、工作表和 ABI 来自对应 bundle/profile |
| `toolchains/` | host、ARM32、内核、Vivado/仿真器的版本及可移植配置 | 宿主私有安装路径和凭据不进入共享默认值 |
| `verification/` | 测试输入/场景、seed、明确合成 profile 的配置和测量口径引用 | 真模型参数与已冻结阈值从受控元数据/验证合同引用 |

这里是人工评审的配置源，不是第二套 `implementation_profile.json`。最终联合 profile 仍在 `model/metadata/` 由 M3 校验并绑定 hash。私有覆盖使用 `*.local.*`，已设置忽略；共享配置应能在干净环境解析，并明确哪些本地字段必须提供。

没有证据的工具版本、寄存器值、采样率、时钟、Tile 和内存容量暂不生成配置文件。来源不完整时保留 TBD，通过相关任务补齐，不设置看似可用的猜测默认值。

[P1 PC 基线配置](verification/p1_pc_baseline.json)绑定主机原模型的特征与尾处理配置、FLEURS 样本和容差，适用范围为 Windows x64 host 验证。
